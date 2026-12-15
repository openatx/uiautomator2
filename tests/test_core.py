# coding: utf-8
#

import json
import socket
import struct
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch

import adbutils
import pytest
from adbutils import FileInfo

from uiautomator2.core import DEFAULT_SERVER_PORT, BasicUiautomatorServer, _http_request, _limit_device_timeout, reconnect_device
from uiautomator2.exceptions import ConnectError, HTTPError, HTTPTimeoutError


@pytest.fixture
def mock_server():
    """Create a mock BasicUiautomatorServer instance with a mock device"""
    mock_dev = Mock()
    with patch.object(BasicUiautomatorServer, '__init__', return_value=None):
        server = BasicUiautomatorServer(None, DEFAULT_SERVER_PORT)
        server._dev = mock_dev
        server._device_server_port = DEFAULT_SERVER_PORT
        server._apk_path = "/data/local/tmp/u2.apk"
        # __init__ is patched out, mirror what start_uiautomator relies on
        server._lock = threading.Lock()
        server._process = None
        # the device has no file yet, so the directory/size checks see a miss
        mock_dev.sync.stat.return_value = FileInfo(mode=0, size=0, mtime=None, path=server._apk_path)
        yield server, mock_dev


class TestCheckDeviceFileSize:
    """Test the _check_device_file_size method"""

    def test_same_size(self, mock_server, tmp_path):
        """Test when the remote file has the same size as the local one"""
        server, mock_dev = mock_server
        local_file = tmp_path / "u2.apk"
        local_file.write_bytes(b"test content")
        mock_dev.sync.stat.return_value = FileInfo(
            mode=0o100644, size=len(b"test content"), mtime=datetime.now(), path="/data/local/tmp/u2.apk")

        assert server._check_device_file_size(local_file, "/data/local/tmp/u2.apk") is True
        mock_dev.sync.stat.assert_called_once_with("/data/local/tmp/u2.apk")
        # no shell command should be used anymore
        mock_dev.shell.assert_not_called()

    def test_size_mismatch(self, mock_server, tmp_path):
        """Test when the remote file has a different size"""
        server, mock_dev = mock_server
        local_file = tmp_path / "u2.apk"
        local_file.write_bytes(b"test content")
        mock_dev.sync.stat.return_value = FileInfo(
            mode=0o100644, size=1, mtime=datetime.now(), path="/data/local/tmp/u2.apk")

        assert server._check_device_file_size(local_file, "/data/local/tmp/u2.apk") is False
        mock_dev.shell.assert_not_called()

    def test_file_not_exists(self, mock_server, tmp_path):
        """Test when the remote file does not exist (adbutils reports mtime None)"""
        server, mock_dev = mock_server
        local_file = tmp_path / "u2.apk"
        local_file.write_bytes(b"test content")
        mock_dev.sync.stat.return_value = FileInfo(
            mode=0, size=0, mtime=None, path="/data/local/tmp/u2.apk")

        assert server._check_device_file_size(local_file, "/data/local/tmp/u2.apk") is False
        mock_dev.shell.assert_not_called()


@contextmanager
def fake_u2_apk_resource(name, path="/tmp/u2.apk"):
    assert name == "assets/u2.apk"
    yield path


class TestSetupApk:
    """Test pushing the device side u2.apk"""

    def test_push_when_not_up_to_date(self, mock_server):
        server, mock_dev = mock_server

        with patch("uiautomator2.core.with_package_resource", fake_u2_apk_resource), \
                patch.object(server, "_check_device_file_size", return_value=False):
            server._setup_apk()

        mock_dev.sync.push.assert_called_once_with("/tmp/u2.apk", "/data/local/tmp/u2.apk", check=True)

    def test_skip_push_when_size_matches(self, mock_server):
        server, mock_dev = mock_server

        with patch("uiautomator2.core.with_package_resource", fake_u2_apk_resource), \
                patch.object(server, "_check_device_file_size", return_value=True):
            server._setup_apk()

        mock_dev.sync.push.assert_not_called()


class FakeU2Handler(BaseHTTPRequestHandler):
    """Plays the uiautomator2 server, each request is handled by the next queued action"""

    def do_POST(self):
        self.server.requests.append((self.command, self.path))
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        action = self.server.actions.pop(0)
        self.close_connection = True
        if action == "hang":
            self.server.released.wait(10)
        elif action == "pong":
            body = b"pong"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif action == "reset":
            # SO_LINGER 0 makes close() send RST instead of FIN
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            self.connection.close()
        elif action == "short":
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b'{"jsonrpc": "2.0"')
        elif action != "close":
            if isinstance(action, bytes):
                # binary endpoint, e.g. /screenshot/0 serving a PNG
                body = action
            else:
                body = json.dumps(action).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    do_GET = do_POST

    def log_message(self, format, *args):
        pass


@pytest.fixture
def fake_u2_server():
    """Local HTTP server standing in for the uiautomator2 server on the device"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeU2Handler)
    server.actions = []
    server.requests = []
    server.released = threading.Event()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield server
    server.released.set()
    server.shutdown()
    server.server_close()


def connect_to(server):
    """Side effect for device.create_connection, returns a socket to the fake server"""
    def create_connection(network, port):
        sock = socket.create_connection(server.server_address)
        # adbutils returns the socket with its own long timeout (600s) set,
        # a shorter one here keeps a failing run from hanging
        sock.settimeout(5)
        return sock
    return create_connection


class TestHTTPRequest:
    """Test _http_request timeout and error mapping"""

    def test_timeout_is_applied(self, fake_u2_server):
        """Test the timeout argument overrides the timeout set on the adb socket"""
        fake_u2_server.actions.append("hang")
        mock_dev = Mock()
        mock_dev.create_connection.side_effect = connect_to(fake_u2_server)

        start = time.monotonic()
        with pytest.raises(HTTPTimeoutError):
            _http_request(mock_dev, DEFAULT_SERVER_PORT, "GET", "/ping", timeout=0.5)
        assert time.monotonic() - start < 3

    @pytest.mark.parametrize("action", ["close", "reset", "short"])
    def test_dropped_connection(self, fake_u2_server, action):
        """Test a connection dropped by the server raises HTTPError"""
        fake_u2_server.actions.append(action)
        mock_dev = Mock()
        mock_dev.create_connection.side_effect = connect_to(fake_u2_server)

        with pytest.raises(HTTPError):
            _http_request(mock_dev, DEFAULT_SERVER_PORT, "POST", "/jsonrpc/0", {"method": "ping"}, timeout=1)

    def test_http_get_returns_raw_body(self, mock_server, fake_u2_server):
        """Test http_get uses GET and returns the body untouched (e.g. a PNG)"""
        server, mock_dev = mock_server
        server._debug = False
        mock_dev.create_connection.side_effect = connect_to(fake_u2_server)
        png = b"\x89PNG\r\n"
        fake_u2_server.actions.append(png)

        response = server.http_get("/screenshot/0", timeout=1)

        assert response.content == png
        assert fake_u2_server.requests == [("GET", "/screenshot/0")]

    def test_jsonrpc_call_retries_after_dropped_connection(self, mock_server, fake_u2_server):
        """Test jsonrpc_call restarts the server and retries when the connection is dropped"""
        server, mock_dev = mock_server
        server._debug = False
        mock_dev.create_connection.side_effect = connect_to(fake_u2_server)
        fake_u2_server.actions.extend(["close", {"jsonrpc": "2.0", "id": 1, "result": "pong"}])

        with patch.object(server, "stop_uiautomator") as stop, patch.object(server, "start_uiautomator") as start:
            assert server.jsonrpc_call("ping") == "pong"
        stop.assert_called_once_with()
        start.assert_called_once_with()


class TestReconnectDevice:
    """Test reconnecting a device after the adb server restarted"""

    def test_online_device_is_reused(self):
        """A device the adb server still lists needs no reconnect round trip"""
        adb = Mock()
        online = Mock(serial="abcdef")
        adb.device_list.return_value = [online]

        with patch("adbutils.adb", adb):
            assert reconnect_device("abcdef") is online
        adb.wait_for.assert_not_called()

    def test_usb_device_is_waited_for(self):
        """A local serial only has to be waited for, never connected"""
        adb = Mock()
        adb.device_list.return_value = []
        device = Mock()
        adb.device.return_value = device

        with patch("adbutils.adb", adb):
            assert reconnect_device("abcdef") is device
        adb.wait_for.assert_called_once_with("abcdef", timeout=1)
        adb.connect.assert_not_called()

    def test_remote_device_is_connected_again(self):
        """A remote serial is gone from the restarted server, connect it again"""
        adb = Mock()
        adb.device_list.return_value = []
        device = Mock()
        adb.device.return_value = device

        with patch("adbutils.adb", adb):
            assert reconnect_device("127.0.0.1:6555") is device
        adb.disconnect.assert_called_once_with("127.0.0.1:6555")
        adb.connect.assert_called_once_with("127.0.0.1:6555", timeout=1)
        adb.wait_for.assert_called_once_with("127.0.0.1:6555", timeout=1)

    def test_timeout_raises_connect_error(self):
        """A device that never comes back raises ConnectError"""
        adb = Mock()
        adb.device_list.return_value = []

        with patch("adbutils.adb", adb):
            with pytest.raises(ConnectError):
                reconnect_device("127.0.0.1:6555", timeout=0)


class TestStartUiautomatorReconnect:
    """Test start_uiautomator heals itself when the cached device is stale"""

    def test_stale_device_is_setup_on_the_reconnected_one(self, mock_server, fake_u2_server, tmp_path):
        """The reported failure: sync.stat of the cached device raises after adb kill-server"""
        server, mock_dev = mock_server
        mock_dev.serial = "127.0.0.1:6555"
        mock_dev.sync.stat.side_effect = adbutils.AdbError("device '127.0.0.1:6555' not found")
        apk = tmp_path / "u2.apk"
        apk.write_bytes(b"test content")
        new_dev = Mock()
        new_dev.serial = "127.0.0.1:6555"
        new_dev.sync.stat.return_value = FileInfo(
            mode=0o100644, size=apk.stat().st_size, mtime=datetime.now(), path=server._apk_path)
        new_dev.create_connection.side_effect = connect_to(fake_u2_server)
        fake_u2_server.actions.append("pong")

        with patch("uiautomator2.core.with_package_resource", partial(fake_u2_apk_resource, path=str(apk))), \
                patch("uiautomator2.core.reconnect_device", return_value=new_dev) as reconnect:
            server.start_uiautomator()

        reconnect.assert_called_once_with("127.0.0.1:6555")
        assert server._dev is new_dev
        # the server is alive on the new connection, nothing is launched
        new_dev.shell.assert_not_called()
        assert server._process is None

    @pytest.mark.parametrize("serial", ["127.0.0.1:6555", "abcdef"])
    def test_retries_once_after_adb_error(self, mock_server, serial):
        """An AdbError from the first attempt reconnects once and retries"""
        server, mock_dev = mock_server
        mock_dev.serial = serial
        old_process = Mock()
        server._process = old_process
        new_dev = Mock()
        new_dev.serial = serial
        server._setup_apk = Mock(side_effect=[adbutils.AdbError(f"device '{serial}' not found"), None])

        with patch("uiautomator2.core.reconnect_device", return_value=new_dev) as reconnect, \
                patch.object(server, "_check_alive", return_value=True):
            server.start_uiautomator()

        reconnect.assert_called_once_with(serial)
        assert server._dev is new_dev
        assert server._process is None
        old_process.kill.assert_called_once_with()
        assert server._setup_apk.call_count == 2

    def test_stale_process_is_cleared_when_kill_fails(self, mock_server):
        """The stale server process is dropped, not kept next to the new dev"""
        server, mock_dev = mock_server
        mock_dev.serial = "127.0.0.1:6555"
        server._process = Mock()
        server._process.kill.side_effect = adbutils.AdbError("transport closed")
        server._setup_apk = Mock(side_effect=[adbutils.AdbError("gone"), None])
        new_dev = Mock()

        with patch("uiautomator2.core.reconnect_device", return_value=new_dev), \
                patch.object(server, "_check_alive", return_value=True):
            server.start_uiautomator()

        assert server._dev is new_dev
        assert server._process is None

    def test_second_adb_error_is_raised(self, mock_server):
        """Only one retry: a second AdbError reaches the caller"""
        server, mock_dev = mock_server
        mock_dev.serial = "127.0.0.1:6555"
        server._setup_apk = Mock(side_effect=[adbutils.AdbError("gone"), adbutils.AdbError("still gone")])

        with patch("uiautomator2.core.reconnect_device", return_value=Mock()) as reconnect:
            with pytest.raises(adbutils.AdbError):
                server.start_uiautomator()
        assert reconnect.call_count == 1

    def test_reconnect_failure_is_raised(self, mock_server):
        """A device that cannot be reconnected surfaces ConnectError"""
        server, mock_dev = mock_server
        mock_dev.serial = "127.0.0.1:6555"
        server._setup_apk = Mock(side_effect=adbutils.AdbError("gone"))

        with patch("uiautomator2.core.reconnect_device", side_effect=ConnectError("device not online")):
            with pytest.raises(ConnectError):
                server.start_uiautomator()


class TestWaitForDevice:
    """Test _BaseClient._wait_for_device delegates to reconnect_device"""

    def test_delegates_to_reconnect_device(self):
        from uiautomator2.base import _BaseClient

        client = object.__new__(_BaseClient)
        client._BaseClient__serial = "127.0.0.1:6555"
        device = Mock()

        with patch("uiautomator2.base.reconnect_device", return_value=device) as reconnect:
            assert client._wait_for_device() is device
        reconnect.assert_called_once_with("127.0.0.1:6555", timeout=10)


class TestConnectTimeout:
    """Test the timeout argument of connect() and its plumbing"""

    def test_connect_forwards_port_and_timeout(self):
        from uiautomator2 import connect

        with patch("uiautomator2.connect_usb") as connect_usb:
            connect("127.0.0.1:6555", port=9009, timeout=5)
        connect_usb.assert_called_once_with("127.0.0.1:6555", port=9009, timeout=5)

    def test_connect_usb_forwards_timeout_to_device(self):
        from uiautomator2 import connect_usb

        with patch("uiautomator2.Device") as device_cls:
            connect_usb("127.0.0.1:6555", timeout=5)
        device_cls.assert_called_once_with("127.0.0.1:6555", port=DEFAULT_SERVER_PORT, timeout=5)

    def test_base_client_uses_timeout_for_wait_and_startup(self):
        from uiautomator2.base import _BaseClient

        device = Mock()
        with patch("uiautomator2.base.reconnect_device", return_value=device) as reconnect, \
                patch.object(BasicUiautomatorServer, "__init__", return_value=None) as init:
            client = _BaseClient("127.0.0.1:6555", port=9009, timeout=5)
        reconnect.assert_called_once_with("127.0.0.1:6555", timeout=5)
        init.assert_called_once_with(client, dev=device, device_server_port=9009, timeout=5)

    @pytest.mark.parametrize("timeout", [0, -1])
    def test_base_client_rejects_non_positive_timeout(self, timeout):
        from uiautomator2.base import _BaseClient

        with pytest.raises(ValueError):
            _BaseClient("127.0.0.1:6555", timeout=timeout)


def make_real_adb_device():
    """An AdbDevice instance with a mock adb client, without constructor IO"""
    dev = object.__new__(adbutils.AdbDevice)
    client = Mock()
    conn = Mock()
    conn.conn = Mock()
    conn.read_until_close.return_value = "ok"
    client.make_connection.return_value = conn
    dev._client = client
    dev._serial = "127.0.0.1:6555"
    dev._transport_id = 1
    dev._properties = {}
    dev._features = set()
    return dev, client, conn


class TestForcedAdbTimeout:
    """Test adb transport timeout limiting during connection setup"""

    def test_wrapper_caps_adb_device_methods_without_mutating_original(self):
        dev, client, conn = make_real_adb_device()
        with _limit_device_timeout(dev, 2) as limited:
            assert limited is not dev
            limited.open_transport(timeout=600)
            assert client.make_connection.call_args == (( ), {"timeout": 2})

            assert limited.shell(["rm", "-rf", "/data/local/tmp/x"], timeout=600) == "ok"
            assert client.make_connection.call_args == ((), {"timeout": 2})
            conn.conn.settimeout.assert_called_once_with(2)

        assert "open_transport" not in dev.__dict__
        assert "shell" not in dev.__dict__
        assert "shell2" not in dev.__dict__

    def test_clones_are_independent_for_nested_contexts(self):
        dev, client, _ = make_real_adb_device()
        with _limit_device_timeout(dev, 2) as first, _limit_device_timeout(dev, 5) as second:
            assert first is not second
            first.open_transport()
            assert client.make_connection.call_args == ((), {"timeout": 2})
            second.open_transport()
            assert client.make_connection.call_args == ((), {"timeout": 5})

    def test_non_positive_timeout_is_rejected(self):
        dev, _, _ = make_real_adb_device()
        with pytest.raises(ValueError):
            with _limit_device_timeout(dev, 0):
                pass


class TestReconnectRetries:
    def test_remote_device_retries_transient_adb_connect(self):
        adb = Mock()
        adb.device_list.return_value = []
        device = Mock()
        adb.device.return_value = device
        adb.connect.side_effect = [adbutils.AdbTimeout("connect timed out"), "connected"]

        with patch("adbutils.adb", adb), patch("uiautomator2.core.time.sleep"):
            assert reconnect_device("127.0.0.1:6555", timeout=5) is device
        assert adb.connect.call_count == 2
        assert adb.connect.call_args_list[0] == (("127.0.0.1:6555",), {"timeout": 1.0})
        assert adb.wait_for.call_args == (("127.0.0.1:6555",), {"timeout": 1.0})

    def test_force_reconnects_remote_device_still_listed_as_online(self):
        adb = Mock()
        adb.device_list.return_value = [Mock(serial="127.0.0.1:6555")]
        device = Mock()
        adb.device.return_value = device

        with patch("adbutils.adb", adb):
            assert reconnect_device("127.0.0.1:6555", timeout=5, force=True) is device
        adb.disconnect.assert_called_once_with("127.0.0.1:6555")
        adb.connect.assert_called_once_with("127.0.0.1:6555", timeout=1.0)
        adb.wait_for.assert_called_once_with("127.0.0.1:6555", timeout=1.0)

    def test_start_uiautomator_timeout_forces_reconnect(self, mock_server):
        server, mock_dev = mock_server
        server._connect_timeout = 5
        mock_dev.serial = "127.0.0.1:6555"
        new_dev = Mock()
        new_dev.serial = "127.0.0.1:6555"
        server._setup_apk = Mock(side_effect=[socket.timeout("timed out"), None])

        with patch("uiautomator2.core.reconnect_device", return_value=new_dev) as reconnect, \
                patch.object(server, "_check_alive", return_value=True):
            server.start_uiautomator()
        reconnect.assert_called_once_with("127.0.0.1:6555", timeout=5, force=True)
        assert server._dev is new_dev
