#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Created on Thu Apr 25 2024 14:50:05 by codeskyblue
"""

import atexit
import datetime
import json
import logging
import os
import re
import socket
import stat
import threading
import time
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import Any, ClassVar, Dict, Optional, Tuple, Union

import adbutils

from uiautomator2.abstract import AbstractUiautomatorServer
from uiautomator2.exceptions import AccessibilityServiceAlreadyRegisteredError, ConnectError, HTTPError, \
    HTTPTimeoutError, LaunchUiAutomationError, RPCInvalidError, RPCStackOverflowError, RPCUnknownError, \
    UiAutomationNotConnectedError, UiObjectNotFoundError
from uiautomator2.utils import with_package_resource

logger = logging.getLogger(__name__)

DEFAULT_SERVER_PORT = 9008
DEFAULT_APK_PATH = "/data/local/tmp/u2.apk"
# Used when the default path cannot be written (stale file owned by another
# user, risk-control software blocking the path, ...). A subdirectory created
# by the shell user is usually writable when /data/local/tmp itself is not.
FALLBACK_APK_PATH = "/data/local/tmp/u2dir/u2.apk"


def _is_push_failure(error: Exception) -> bool:
    message = str(error).strip()
    # adbutils discards the device-side error text and only raises the 4 byte
    # sync status, so a refused SEND arrives as a bare "FAIL".
    return message == "FAIL" or message.startswith("Push not complete")


def get_apk_path() -> str:
    """Path of u2.apk on the device, override with U2_APK_PATH.

    Some devices ship risk-control software that scans /data/local/tmp, so the
    package can be moved elsewhere.
    """
    return os.environ.get("U2_APK_PATH") or DEFAULT_APK_PATH


def check_port(port: int) -> None:
    if not 1 <= port <= 65535:
        raise ValueError(f"port must be 1-65535, got {port}")


_RE_REMOTE_SERIAL = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d+$")


class _TimeoutMixin:
    """Cap adb socket timeouts on a private copy of an AdbDevice."""

    _timeout_limit = 0.0

    def _bound_timeout(self, timeout: Optional[float]) -> float:
        if timeout is None or timeout > self._timeout_limit:
            return self._timeout_limit
        return timeout

    def open_transport(self, command=None, timeout=None):
        return super().open_transport(command=command, timeout=self._bound_timeout(timeout))

    def shell(self, cmdargs, stream=False, timeout=None, encoding="utf-8", rstrip=True):
        return super().shell(
            cmdargs, stream=stream, timeout=self._bound_timeout(timeout),
            encoding=encoding, rstrip=rstrip)

    def shell2(self, cmdargs, timeout=None, encoding="utf-8", rstrip=False, v2=False):
        return super().shell2(
            cmdargs, timeout=self._bound_timeout(timeout), encoding=encoding,
            rstrip=rstrip, v2=v2)


def _limited_device_type(base):
    if issubclass(base, _TimeoutMixin):
        return base
    return type("_Limited{}".format(base.__name__), (_TimeoutMixin, base), {})


@contextmanager
def _limit_device_timeout(dev: adbutils.AdbDevice, timeout: Optional[float]):
    """Return a device copy that bounds every adb socket timeout by ``timeout``.

    adbutils defaults to a 600 second socket timeout (and sync even passes
    timeout=None, which means no timeout at all), while shell() sets the
    timeout again after opening the transport. A stale network transport can
    therefore block connect() for ten minutes. The original AdbDevice is left
    untouched so concurrent users keep their own timeouts.
    """
    if timeout is None or not isinstance(dev, adbutils.AdbDevice):
        yield dev
        return
    if timeout <= 0:
        raise ValueError(f"timeout must be > 0, got {timeout}")
    limited = object.__new__(_limited_device_type(type(dev)))
    limited.__dict__.update(dev.__dict__)
    limited._timeout_limit = timeout
    yield limited


def reconnect_device(serial: str, timeout: float = 10, force: bool = False) -> adbutils.AdbDevice:
    """Return an AdbDevice that is reachable through the current adb server.

    `adb kill-server` restarts the server without the TCP devices it used to
    know, so a cached AdbDevice fails on its next shell/sync call with
    AdbError("device '...' not found"). Remote serials have to be connected
    again, local ones only need to be waited for.

    Args:
        serial: device serialno, e.g. 127.0.0.1:6555 or an usb serial
        timeout: seconds to wait for the device to come online
        force: skip the "already listed" shortcut and reconnect a remote serial,
            even if adb still reports it as online

    Returns:
        adbutils.AdbDevice

    Raises:
        ConnectError: the device is not online within timeout
    """
    if timeout < 0:
        raise ValueError(f"timeout must be >= 0, got {timeout}")
    adb = adbutils.adb
    # an already listed device needs no extra adb round trip, this is also the
    # path _wait_for_device() took for a device that was online from the start
    if not force:
        for d in adb.device_list():
            if d.serial == serial:
                return d

    is_remote = _RE_REMOTE_SERIAL.match(serial) is not None
    deadline = time.time() + timeout
    # a single adb round trip must not consume the whole reconnect budget
    attempt_timeout = min(1.0, timeout)
    while time.time() < deadline:
        title = "device reconnecting" if is_remote else "wait-for-device"
        logger.debug("%s, time left(%.1fs)", title, deadline - time.time())
        if is_remote:
            try:
                adb.disconnect(serial)
                adb.connect(serial, timeout=attempt_timeout)
            except (adbutils.AdbError, adbutils.AdbTimeout) as e:
                logger.debug("adb reconnect error: %s", str(e))
                time.sleep(min(1.0, max(0.0, deadline - time.time())))
                continue
        try:
            adb.wait_for(serial, timeout=attempt_timeout)
        except (adbutils.AdbError, adbutils.AdbTimeout):
            continue
        return adb.device(serial)
    raise ConnectError(f"device {serial} not online")


class MockAdbProcess:
    def __init__(self, conn: adbutils.AdbConnection) -> None:
        self._conn = conn
        self._event = threading.Event()
        self._output = bytearray()
        def wait_finished():
            try:
                while chunk := self._conn.conn.recv(1024):
                    logger.debug("MockAdbProcess: %s", chunk)
                    self._output.extend(chunk)
            except:
                pass
            self._event.set()
        
        t = threading.Thread(target=wait_finished)
        t.daemon = True
        t.name = "wait_adb_conn"
        t.start()
    
    @property
    def output(self) -> bytes:
        """ subprocess do not have this property """
        return self._output

    def wait(self) -> bool:
        return self._event.wait(timeout=3)

    def pool(self) -> Optional[int]:
        if self._event.is_set():
            return 0
        return None

    def kill(self):
        self._conn.close()
        self.wait()


def launch_uiautomator(dev: adbutils.AdbDevice, port: int, apk_path: Optional[str] = None) -> MockAdbProcess:
    """Launch uiautomator2 server on device"""
    if not apk_path:
        apk_path = get_apk_path()
    # single quotes keep a custom path with spaces usable by the device shell
    command = f"CLASSPATH='{apk_path}' app_process / com.github.uiautomator2.Console -p {port}"
    logger.debug("launch uiautomator with cmd: %s", command)
    conn = dev.shell(command, stream=True)
    # The stream stays open for the whole server lifetime, so it must not be
    # closed by the short connect timeout while the process is idle.
    if hasattr(conn, "conn"):
        conn.conn.settimeout(None)
    process = MockAdbProcess(conn)
    return process


class HTTPResponse:
    def __init__(self, content: bytes) -> None:
        self.content = content
    
    def json(self):
        return json.loads(self.content)

    @property
    def text(self):
        return self.content.decode("utf-8", errors="ignore")


class AdbHTTPConnection(HTTPConnection):
    def __init__(self, device: adbutils.AdbDevice, port: int):
        super().__init__("localhost", port)
        self.__device = device
        self.__port = port

    def connect(self):
        try:
            self.sock = self.__device.create_connection(adbutils.Network.TCP, self.__port)
        except adbutils.AdbError as e:
            raise HTTPError(f"Unable to connect to uiautomator2 server: {e}") from e
        # adbutils leaves its own long timeout on the socket, apply ours instead
        if self.timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
            self.sock.settimeout(self.timeout)

    def __enter__(self) -> HTTPConnection:
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        

def _http_request(dev: adbutils.AdbDevice, device_port: int, method: str, path: str, data: Optional[Dict[str, Any]] = None, timeout=10.0, print_request: bool = False) -> HTTPResponse:
    """Send http request to uiautomator2 server"""
    try:
        logger.debug("http request %s %s %s", method, path, data)

        # https://stackoverflow.com/questions/2386299/running-sites-on-localhost-is-extremely-slow
        # so here use 127.0.0.1 instead of localhost
        if print_request:
            start_time = datetime.datetime.now()
            current_time = start_time.strftime("%H:%M:%S.%f")[:-3]
            url = f"http://127.0.0.1:{device_port}{path}"
            fields = [current_time, f"$ curl -X {method}", url]
            if data:
                fields.append(f"-d '{json.dumps(data)}'")
            print(f"# http timeout={timeout}")
            print(" ".join(fields))
        
        # set Accept-Encoding to empty to avoid gzip compression
        # nanohttpd gzip has resource leaks
        # https://github.com/NanoHttpd/nanohttpd/issues/492
        # https://blog.csdn.net/fcp12138/article/details/80436644
        headers = {
            'User-Agent': 'uiautomator2',
            'Accept-Encoding': '',
            'Content-Type': 'application/json'
        }
        with AdbHTTPConnection(dev, port=device_port) as conn:
            conn.timeout = timeout
            if not data:
                conn.request(method, path, headers=headers)
            else:
                conn.request(method, path, json.dumps(data), headers=headers)
            _response = conn.getresponse()
            content = _response.read()
            if _response.status != 200:
                raise HTTPError(f"HTTP request failed: {_response.status} {_response.reason}")
            response = HTTPResponse(content)

        if print_request:
            end_time = datetime.datetime.now()
            current_time = end_time.strftime("%H:%M:%S.%f")[:-3]
            print(f"{current_time} Response >>>")
            print(response.text.rstrip())
            print(f"<<< END timed_used = %.3f\n" % (end_time - start_time).total_seconds())
        return response
    except (socket.timeout, TimeoutError) as e:
        raise HTTPTimeoutError(f"HTTP request timeout: {e}") from e
    except (OSError, HTTPException) as e:
        raise HTTPError(f"HTTP request failed: {e}") from e


def _jsonrpc_call(dev: adbutils.AdbDevice, device_port: int, method: str, params: Any, timeout: float, print_request: bool) -> Any:
    """Send jsonrpc call to uiautomator2 server
    
    Raises:
        UiAutomationError
    """
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": params
    }
    r = _http_request(dev, device_port, "POST", "/jsonrpc/0", payload, timeout=timeout, print_request=print_request)
    data = r.json()
    if not isinstance(data, dict):
        raise RPCInvalidError("Unknown RPC error: not a dict")
    
    if isinstance(data, dict) and "error" in data:
        logger.debug("jsonrpc error: %s", data)
        code = data['error'].get('code')
        message = data['error'].get('message', '')
        stacktrace = data['error'].get('data')
        if "UiAutomation not connected" in r.text:
            raise UiAutomationNotConnectedError("UiAutomation not connected")
        if "android.os.DeadObjectException" in message:
            # https://developer.android.com/reference/android/os/DeadObjectException
            raise UiAutomationNotConnectedError("android.os.DeadObjectException")
        if "android.os.DeadSystemRuntimeException" in message:
            raise UiAutomationNotConnectedError("android.os.DeadSystemRuntimeException")
        if "uiautomator.UiObjectNotFoundException" in message:
            raise UiObjectNotFoundError(code, message, params)
        if "java.lang.StackOverflowError" in message:
            raise RPCStackOverflowError(f"StackOverflowError: {message}", params, stacktrace[:1000] + "..." + stacktrace[-1000:])
        raise RPCUnknownError(f"Unknown RPC error: {code} {message}", params, stacktrace)
    
    if "result" not in data:
        raise RPCInvalidError("Unknown RPC error: no result field")
    return data["result"]


class BasicUiautomatorServer(AbstractUiautomatorServer):
    """ Simple uiautomator2 server client
    this is runs without atx-agent
    """
    _device_server_port: int
    _connect_timeout: Optional[float] = None
    # One lock per (serial, port) pair so instances for the same device serialize
    # start/stop without blocking instances for other devices.
    _locks: ClassVar[Dict[Tuple[str, int], threading.Lock]] = {}
    _locks_guard: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self, dev: adbutils.AdbDevice, device_server_port: int = DEFAULT_SERVER_PORT,
                 timeout: Optional[float] = None) -> None:
        check_port(device_server_port)
        key = (dev.serial, device_server_port)
        with BasicUiautomatorServer._locks_guard:
            if key not in BasicUiautomatorServer._locks:
                BasicUiautomatorServer._locks[key] = threading.Lock()
            self._lock = BasicUiautomatorServer._locks[key]
        self._dev = dev
        self._process = None
        self._debug = False
        self._device_server_port = device_server_port
        self._connect_timeout = timeout
        self._apk_path = get_apk_path()
        self.start_uiautomator()
        atexit.register(self.stop_uiautomator, wait=False)
    
    @property
    def debug(self) -> bool:
        return self._debug

    @debug.setter
    def debug(self, value: bool):
        self._debug = bool(value)

    def start_uiautomator(self):
        """
        Start uiautomator2 server

        Raises:
            LaunchUiautomatorError: uiautomator2 server not ready
        """
        with self._lock:
            with _limit_device_timeout(self._dev, self._connect_timeout) as dev:
                try:
                    self._start_uiautomator(dev)
                except (adbutils.AdbError, socket.timeout, TimeoutError) as e:
                    # adb kill-server restarts the server without the device the
                    # AdbDevice was cached for, so the first sync/shell call fails.
                    # Reconnect once and retry instead of failing the whole call.
                    logger.debug("adb error, reconnecting device: %s", e)
                    self._clear_process()
                    self._dev = self._reconnect_device(force=True)
                    with _limit_device_timeout(self._dev, self._connect_timeout) as dev:
                        self._start_uiautomator(dev)

    def _reconnect_device(self, force: bool = False) -> adbutils.AdbDevice:
        if self._connect_timeout is None:
            return reconnect_device(self._dev.serial)
        if force:
            return reconnect_device(self._dev.serial, timeout=self._connect_timeout, force=True)
        return reconnect_device(self._dev.serial, timeout=self._connect_timeout)

    def _start_uiautomator(self, dev: Optional[adbutils.AdbDevice] = None):
        if dev is None:
            dev = self._dev
        self._setup_apk(dev)
        if self._process:
            if self._process.pool() is not None:
                self._process = None
        if not self._check_alive(dev):
            self._process = launch_uiautomator(dev, self._device_server_port, self._apk_path)
            self._wait_ready(dev=dev)

    def _clear_process(self):
        """Drop the server process started over an adb connection that is gone"""
        if not self._process:
            return
        try:
            self._process.kill()
        except Exception:
            # the transport is already dead, a half closed connection must not
            # hide the reconnect error
            logger.debug("failed to kill stale uiautomator process", exc_info=True)
        self._process = None

    def _setup_apk(self, dev: Optional[adbutils.AdbDevice] = None):
        if dev is None:
            dev = self._dev
        with with_package_resource("assets/u2.apk") as apk_path:
            try:
                self._install_apk(dev, apk_path, self._apk_path)
                return
            except adbutils.AdbError as e:
                if not _is_push_failure(e):
                    raise
                if self._apk_path != DEFAULT_APK_PATH:
                    raise adbutils.AdbError(
                        "failed to push u2.apk to %s (%s); set U2_APK_PATH to a writable path on the device"
                        % (self._apk_path, e)) from e
                logger.warning(
                    "push u2.apk to %s failed (%s), trying %s instead",
                    self._apk_path, e, FALLBACK_APK_PATH)
            try:
                self._install_apk(dev, apk_path, FALLBACK_APK_PATH)
            except adbutils.AdbError as e:
                if not _is_push_failure(e):
                    raise
                raise adbutils.AdbError(
                    "failed to push u2.apk to %s and %s (%s); set U2_APK_PATH to a writable path on the device"
                    % (self._apk_path, FALLBACK_APK_PATH, e)) from e
            self._apk_path = FALLBACK_APK_PATH

    def _install_apk(self, dev: adbutils.AdbDevice, apk_path: str, target_path: str):
        if dev.sync.stat(target_path).mode & stat.S_IFDIR:
            # Some devices already have a directory at the apk path. adb push
            # would then write <path>/u2.apk while size check and CLASSPATH
            # still use the directory, so the server never starts.
            logger.warning("%s is a directory on device, removing it", target_path)
            dev.shell(["rm", "-rf", target_path])
        if self._check_device_file_size(apk_path, target_path, dev=dev):
            logger.debug("file u2.apk already pushed")
            return
        # a custom U2_APK_PATH may point into a directory that does not exist
        parent_dir = os.path.dirname(target_path)
        if parent_dir:
            dev.shell(["mkdir", "-p", parent_dir])
        logger.debug("push %s -> %s", apk_path, target_path)
        try:
            dev.sync.push(apk_path, target_path, check=True)
        except adbutils.AdbError as e:
            if not _is_push_failure(e):
                raise
            # A half-pushed file, or a file we are not allowed to overwrite,
            # makes the device reject SEND before any data is transferred.
            logger.debug("push to %s failed (%s), removing target and retrying", target_path, e)
            try:
                dev.shell(["rm", "-rf", target_path])
            except adbutils.AdbError:
                logger.debug("failed to remove %s", target_path, exc_info=True)
            dev.sync.push(apk_path, target_path, check=True)

    def _setup_jar(self):
        """Deprecated, use _setup_apk instead """
        self._setup_apk()
    
    def _check_device_file_size(self, local_file: Union[str, Path], remote_file: str,
                                dev: Optional[adbutils.AdbDevice] = None) -> bool:
        """ check whether remote file exists and has the same size as the local one """
        if dev is None:
            dev = self._dev
        local_size = os.path.getsize(local_file)
        remote_info = dev.sync.stat(remote_file)
        # adbutils returns mtime None when the file does not exist
        if remote_info.mtime is None:
            return False
        logger.debug("file %s size: local=%d remote=%d", os.path.basename(local_file), local_size, remote_info.size)
        return local_size == remote_info.size

    def _wait_ready(self, launch_timeout=30, dev: Optional[adbutils.AdbDevice] = None):
        """Wait until uiautomator2 server is ready"""
        self._wait_app_process_ready(launch_timeout, dev=dev)
    
    def _wait_app_process_ready(self, timeout: float, dev: Optional[adbutils.AdbDevice] = None):
        """
        ERROR1:
            [server] INFO: [UiAutomator2Server] Starting Server
            java.lang.IllegalStateException: UiAutomationService android.accessibilityservice.IAccessibilityServiceClient$Stub$Proxy@5deffd5already registered!

        NORMAL:
            [server] INFO: [UiAutomator2Server] Starting Server
            SLF4J: Failed to load class "org.slf4j.impl.StaticLoggerBinder".
            SLF4J: Defaulting to no-operation (NOP) logger implementation
            SLF4J: See http://www.slf4j.org/codes.html#StaticLoggerBinder for further details.
        """
        deadline = time.time() + timeout
        output_buffer = ''
        while time.time() < deadline:
            output = self._process.output.decode("utf-8", errors="ignore")
            output_buffer += output
            if "already registered" in output:
                raise AccessibilityServiceAlreadyRegisteredError(output)
            if self._process.pool() is not None:
                raise LaunchUiAutomationError("server quit unexpectedly", output_buffer)
            if self._check_alive(dev):
                return
            time.sleep(.5)
        raise LaunchUiAutomationError("server not ready", output_buffer)

    def _check_alive(self, dev: Optional[adbutils.AdbDevice] = None) -> bool:
        try:
            response = _http_request(dev or self._dev, self._device_server_port, "GET", "/ping")
            return response.content == b"pong"
        except (HTTPError, ConnectionError):
            return False
    
    def stop_uiautomator(self, wait=True):
        with self._lock:
            if self._process:
                self._process.kill()
                self._process = None
        # wait server quit
        if wait:
            deadline = time.time() + 10
            while time.time() < deadline:
                if not self._check_alive():
                    return
                time.sleep(.5)

    def http_get(self, path: str, timeout: float = 10) -> HTTPResponse:
        """GET a non-JSON-RPC endpoint, e.g. /screenshot/0 which returns a PNG"""
        return _http_request(self._dev, self._device_server_port, "GET", path,
                             timeout=timeout, print_request=self._debug)

    def jsonrpc_call(self, method: str, params: Any = None, timeout: float = 10) -> Any:
        """Send jsonrpc call to uiautomator2 server"""
        try:
            return _jsonrpc_call(self._dev, self._device_server_port, method, params, timeout, self._debug)
        except (HTTPError, UiAutomationNotConnectedError, ConnectionResetError) as e:
            logger.debug("uiautomator2 is not ok, error: %s", e)
            self.stop_uiautomator()
            self.start_uiautomator()
            return _jsonrpc_call(self._dev, self._device_server_port, method, params, timeout, self._debug)
