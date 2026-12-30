# coding: utf-8
"""An in-process fake Android device for tests.

The fake replaces only the two boundaries the client talks to: adb (``shell``,
``sync``, ``window_size`` ...) and the socket used for HTTP, pointing at a local
``ThreadingHTTPServer`` that speaks the uiautomator2 JSON-RPC protocol.  The
library code path is unchanged: tests build a real ``uiautomator2.Device`` and
every selector, gesture, watcher and app-lifecycle call goes through it.

Unknown JSON-RPC methods answer with an error instead of a made-up result so a
test fails when the client starts calling something new.
"""

from __future__ import absolute_import, print_function

import base64
import contextlib
import datetime
import io
import json
import logging
import re
import shlex
import socket
import stat
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
from unittest import mock

from adbutils import AdbDevice, FileInfo, WindowSize
from lxml import etree
from PIL import Image

import uiautomator2
from uiautomator2.core import DEFAULT_SERVER_PORT
from uiautomator2.exceptions import AdbShellError
from uiautomator2.version import __u2_version__

logger = logging.getLogger(__name__)

MOCK_SERIAL = "emulator-mock"
PACKAGE = "com.example.mock"
MAIN_ACTIVITY = ".MainActivity"
U2_PACKAGE = "com.github.uiautomator2"
IME_ID = U2_PACKAGE + "/.AdbKeyboard"
SCREEN_SIZE = (1080, 1920)

# The asset is downloaded by `make sync` and not committed; the fake device
# already has the server package, so the tests only need *some* local file
# with its size.
MOCK_APK = b"mock u2.apk"


def _bounds(x1: int, y1: int, x2: int, y2: int) -> str:
    return "[%d,%d][%d,%d]" % (x1, y1, x2, y2)


def _node(cls: str = "android.widget.TextView",
          text: str = "",
          desc: str = "",
          rid: str = "",
          bounds: Tuple[int, int, int, int] = (0, 0, 0, 0),
          clickable: bool = False,
          focusable: bool = False,
          editable: bool = False,
          children: Optional[List[Dict[str, Any]]] = None,
          **extra: Any) -> Dict[str, Any]:
    node = {
        "class": cls,
        "package": PACKAGE,
        "text": text,
        "content-desc": desc,
        "resource-id": rid,
        "checkable": "false",
        "checked": "false",
        "clickable": "true" if clickable else "false",
        "enabled": "true",
        "focusable": "true" if focusable else "false",
        "focused": "false",
        "long-clickable": "false",
        "password": "false",
        "editable": "true" if editable else "false",
        "scrollable": "false",
        "selected": "false",
        "bounds": _bounds(*bounds),
        "children": children or [],
    }
    node.update({k.replace("_", "-"): ("true" if v is True else "false" if v is False else str(v))
                 for k, v in extra.items()})
    return node


def default_screen() -> Dict[str, Any]:
    """Hierarchy of the mock app.

    Every element is laid out on a 1080x1920 screen; the tests assert the RPC
    coordinates derived from these bounds.
    """
    content = _node(
        cls="android.widget.FrameLayout",
        rid="android:id/content",
        bounds=(0, 0, 1080, 1920),
        children=[
            _node(text="Settings", rid=PACKAGE + ":id/settings",
                  bounds=(80, 300, 1000, 420), clickable=True),
            _node(text="Addition", rid=PACKAGE + ":id/addition",
                  bounds=(80, 500, 1000, 620), clickable=True),
            _node(text="", cls="android.widget.EditText",
                  rid=PACKAGE + ":id/num1", bounds=(80, 700, 400, 800),
                  focusable=True, editable=True),
            _node(text="Add", rid=PACKAGE + ":id/add",
                  bounds=(450, 700, 650, 800), clickable=True),
            _node(text="Result: 0", rid=PACKAGE + ":id/result",
                  bounds=(80, 900, 1000, 1000)),
            _node(text="Continue", rid=PACKAGE + ":id/continue",
                  bounds=(80, 1100, 1000, 1220), clickable=True),
            _node(desc="pinch image", rid=PACKAGE + ":id/pinch",
                  bounds=(100, 1300, 500, 1500), clickable=True),
        ])
    root = _node(cls="android.widget.FrameLayout",
                 rid="android:id/decor_content_parent",
                 bounds=(0, 0, 1080, 1920),
                 children=[content])
    return root


def secondary_screen() -> Dict[str, Any]:
    """A 720x1280 virtual display with text that only exists on that display."""
    content = _node(
        cls="android.widget.FrameLayout",
        rid="android:id/content",
        bounds=(0, 0, 720, 1280),
        children=[
            _node(text="Secondary", rid=PACKAGE + ":id/secondary",
                  bounds=(40, 100, 680, 200), clickable=True),
            _node(text="", cls="android.widget.EditText",
                  rid=PACKAGE + ":id/secondary_input",
                  bounds=(40, 300, 680, 400), focusable=True, focused=True,
                  editable=True),
        ])
    return _node(cls="android.widget.FrameLayout",
                 rid="android:id/decor_content_parent",
                 bounds=(0, 0, 720, 1280),
                 children=[content])



def _iter_nodes(node: Dict[str, Any]):
    yield node
    for child in node.get("children", []):
        for item in _iter_nodes(child):
            yield item


def _node_xml(parent: etree._Element, node: Dict[str, Any]):
    el = etree.SubElement(parent, "node")
    for key, value in node.items():
        if key == "children":
            continue
        el.set(key, str(value))
    for child in node.get("children", []):
        _node_xml(el, child)


def screen_xml(root: Dict[str, Any]) -> str:
    hierarchy = etree.Element("hierarchy", rotation="0")
    _node_xml(hierarchy, root)
    return etree.tostring(hierarchy, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def _display_flags_for_virtual(flags: int) -> int:
    """Map VIRTUAL_DISPLAY_FLAG_* focus bits to Display.getFlags() bits."""
    result = 0
    if flags & uiautomator2.VIRTUAL_DISPLAY_FLAG_TRUSTED:
        result |= uiautomator2.DISPLAY_FLAG_TRUSTED
    if flags & uiautomator2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS:
        result |= uiautomator2.DISPLAY_FLAG_OWN_FOCUS
    if flags & uiautomator2.VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED:
        result |= uiautomator2.DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED
    return result


def _info(node: Dict[str, Any]) -> Dict[str, Any]:
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node["bounds"]))
    return {
        "text": node.get("text", ""),
        "className": node.get("class", ""),
        "packageName": node.get("package", ""),
        "contentDescription": node.get("content-desc", ""),
        "resourceName": node.get("resource-id", ""),
        "checkable": node.get("checkable") == "true",
        "checked": node.get("checked") == "true",
        "clickable": node.get("clickable") == "true",
        "enabled": node.get("enabled") == "true",
        "focusable": node.get("focusable") == "true",
        "focused": node.get("focused") == "true",
        "longClickable": node.get("long-clickable") == "true",
        "editable": node.get("editable") == "true",
        "scrollable": node.get("scrollable") == "true",
        "selected": node.get("selected") == "true",
        "childCount": len(node.get("children", [])),
        "index": int(node.get("index", 0)),
        "bounds": {"left": x1, "top": y1, "right": x2, "bottom": y2},
        "visibleBounds": {"left": x1, "top": y1, "right": x2, "bottom": y2},
    }


_BOOL_KEYS = {
    "checkable": "checkable",
    "checked": "checked",
    "clickable": "clickable",
    "enabled": "enabled",
    "focusable": "focusable",
    "focused": "focused",
    "longClickable": "long-clickable",
    "scrollable": "scrollable",
    "selected": "selected",
}
_TEXT_KEYS = {
    "textContains": "text",
    "textMatches": "text",
    "textStartsWith": "text",
    "descriptionContains": "content-desc",
    "descriptionMatches": "content-desc",
    "descriptionStartsWith": "content-desc",
    "classNameMatches": "class",
    "resourceIdMatches": "resource-id",
    "packageNameMatches": "package",
    "description": "content-desc",
    "className": "class",
    "resourceId": "resource-id",
    "packageName": "package",
}


class MockRPCError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _matches(node: Dict[str, Any], selector: Dict[str, Any]) -> bool:
    for key, expected in selector.items():
        if key in ("mask", "childOrSibling", "childOrSiblingSelector", "instance",
                   "displayId"):
            continue
        if key == "text":
            if node.get("text", "") != expected:
                return False
        elif key in ("textContains", "textMatches", "textStartsWith",
                     "descriptionContains", "descriptionMatches",
                     "descriptionStartsWith", "classNameMatches",
                     "resourceIdMatches", "packageNameMatches"):
            value = node.get(_TEXT_KEYS[key], "")
            if key.endswith("Contains"):
                if expected not in value:
                    return False
            elif key.endswith("StartsWith"):
                if not value.startswith(expected):
                    return False
            elif not re.search(expected, value):
                return False
        elif key in ("description", "className", "resourceId", "packageName"):
            if node.get(_TEXT_KEYS[key], "") != expected:
                return False
        elif key in _BOOL_KEYS:
            if (node.get(_BOOL_KEYS[key]) == "true") != bool(expected):
                return False
        elif key == "index":
            if int(node.get("index", 0)) != int(expected):
                return False
        else:
            # A selector the fake does not understand must not silently match.
            raise MockRPCError(-32602, "mock selector does not support %r" % key)
    return True


class MockSync(object):
    def __init__(self, device: "MockAdbDevice"):
        self._device = device

    def stat(self, path: str) -> FileInfo:
        if Path(path).name == "u2.apk":
            return FileInfo(mode=stat.S_IFREG | 0o644, size=self._device.apk_size,
                            mtime=datetime.datetime.now(), path=path)
        if path in self._device.files:
            data = self._device.files[path]
            return FileInfo(mode=stat.S_IFREG | 0o644, size=len(data),
                            mtime=datetime.datetime.now(), path=path)
        return FileInfo(mode=0, size=0, mtime=None, path=path)

    def push(self, src, dst: str, mode: int = 0o755, check: bool = False) -> int:
        if hasattr(src, "read"):
            data = src.read()
        else:
            data = Path(src).read_bytes()
        if isinstance(data, str):
            data = data.encode()
        self._device.files[dst] = data
        self._device.pushed.append(dst)
        return len(data)

    def pull(self, src: str, dst, exist_ok: bool = False):
        if src not in self._device.files:
            raise FileNotFoundError(src)
        Path(dst).write_bytes(self._device.files[src])


class _ShellReturn(object):
    def __init__(self, command: str, output: str, returncode: int = 0):
        self.command = command
        self.output = output
        self.stdout = output
        self.stderr = ""
        self.returncode = returncode


class MockAdbDevice(AdbDevice):
    """``adbutils.AdbDevice`` with the adb transport swapped for in-process state.

    ``AdbDevice.__init__`` is skipped on purpose: it needs an adb server and a
    transport.  Only the methods uiautomator2 calls are implemented here.
    """

    def __init__(self, serial: str = MOCK_SERIAL, packages: Sequence[str] = (PACKAGE,)):
        self._serial = serial
        self._sync = MockSync(self)
        self._server = MockU2Server(self)
        self._server.start()
        self.apk_size = len(MOCK_APK)
        # the bundled u2.apk provides the IME, so the fake reports it installed
        self.uiautomator_version = __u2_version__
        self.props = {
            "ro.serialno": serial,
            "ro.build.version.sdk": "34",
            "ro.build.version.release": "14",
            "ro.product.brand": "mock",
            "ro.product.model": "Mock Phone",
            "ro.product.cpu.abi": "arm64-v8a",
        }
        self.packages = list(packages)
        self.running = {p: 4000 + i for i, p in enumerate(packages)}
        self.current = {"package": packages[0] if packages else None,
                        "activity": MAIN_ACTIVITY if packages else None}
        self.next_pid = 5000
        self.screen = default_screen()
        self.screens = {0: self.screen, 5: secondary_screen()}
        # Existing display propagation tests use 2, 3 and 4 as stand-ins for a
        # smaller virtual display. 5 has its own hierarchy for selector tests.
        self.display_sizes = {
            0: SCREEN_SIZE,
            2: (720, 1280),
            3: (720, 1280),
            4: (720, 1280),
            5: (720, 1280),
        }
        self.files: Dict[str, bytes] = {}
        self.pushed: List[str] = []
        # IME policy per display, default FALLBACK_DISPLAY: the platform puts
        # a secondary display's keyboard on the default display.
        self.display_ime_policies: Dict[int, int] = {}
        # Display.getFlags() per display. A display is focus-isolated only
        # with TRUSTED | OWN_FOCUS | STEAL_TOP_FOCUS_DISABLED (1 << 7 | 1 << 11
        # | 1 << 12); display 5 mirrors one that has them all.
        self.display_flags: Dict[int, int] = {
            5: (1 << 7) | (1 << 11) | (1 << 12),
        }
        self.next_virtual_display_id = 6
        self.virtual_displays: Dict[int, Dict[str, Any]] = {}
        self.display_rotations: Dict[int, int] = {}
        self.shell_calls: List[List[str]] = []
        self.rpc_calls: List[Tuple[str, Any]] = []
        self.broadcasts: List[Tuple[str, Dict[str, str]]] = []
        self.clipboard = None
        self.last_toast = None
        self.last_traversed_text = ""
        self.ime_enabled = True
        self.display_rotation = 0
        self.screen_on = True
        self._lock = threading.Lock()
        self._ui_objects: Dict[str, Dict[str, Any]] = {}
        self._screenshot_b64 = None

    # -- adb surface -----------------------------------------------------
    @property
    def sync(self) -> MockSync:
        return self._sync

    def create_connection(self, network, address) -> socket.socket:
        sock = socket.create_connection(self._server.address, timeout=5)
        sock.settimeout(5)
        return sock

    def shell2(self, cmdargs, timeout: Optional[float] = None, **kwargs) -> _ShellReturn:
        command = cmdargs if isinstance(cmdargs, str) else " ".join(map(str, cmdargs))
        return _ShellReturn(command, self._run_shell(cmdargs))

    def shell(self, cmdargs, stream: bool = False, timeout: Optional[float] = None,
              encoding: str = "utf-8", rstrip: bool = True) -> str:
        if stream:
            raise NotImplementedError("mock device does not stream shell output")
        output = self._run_shell(cmdargs)
        return output.rstrip() if rstrip else output

    def window_size(self, landscape: Optional[bool] = None) -> WindowSize:
        return WindowSize(*SCREEN_SIZE)

    def wlan_ip(self) -> str:
        return "10.0.0.2"

    def screenshot(self, display_id: Optional[int] = None, error_ok: bool = True) -> Image.Image:
        return Image.open(io.BytesIO(base64.b64decode(self.take_screenshot_b64())))

    def install(self, path_or_url, nolaunch: bool = False, uninstall: bool = False,
                silent: bool = False, callback=None, flags=None):
        self.packages.append(PACKAGE)
        if Path(str(path_or_url)).name == "u2.apk":
            # the only apk the library installs is the bundled u2.apk
            self.uiautomator_version = __u2_version__
        return True

    def uninstall(self, pkg_name: str):
        if pkg_name == U2_PACKAGE:
            self.uiautomator_version = None
        if pkg_name in self.packages:
            self.packages.remove(pkg_name)
        self.running.pop(pkg_name, None)
        return True

    def close(self):
        self._server.close()

    # -- helpers used by the fake server ---------------------------------
    def take_screenshot_b64(self) -> str:
        if self._screenshot_b64 is None:
            image = Image.new("RGB", SCREEN_SIZE, (32, 32, 32))
            buf = io.BytesIO()
            image.save(buf, format="JPEG")
            self._screenshot_b64 = base64.b64encode(buf.getvalue()).decode()
        return self._screenshot_b64

    def nodes(self, display_id: int = 0) -> List[Dict[str, Any]]:
        """Flat node list; sibling indexes are assigned on the way."""
        flat = []
        screen = self.screens.get(display_id)
        if screen is None:
            raise MockRPCError(-32000, "display %s not found" % display_id)

        def walk(node, index):
            node["index"] = str(index)
            flat.append(node)
            for i, child in enumerate(node.get("children", [])):
                walk(child, i)

        walk(screen, 0)
        return flat

    def select(self, selector: Union[Dict[str, Any], str]) -> List[Dict[str, Any]]:
        with self._lock:
            if isinstance(selector, str):
                node = self._ui_objects.get(selector)
                return [node] if any(node is n for n in self.nodes()) else []
            display_id = int(selector.get("displayId", 0))
            found = [node for node in self.nodes(display_id)
                     if _matches(node, selector)]
        instance = selector.get("instance")
        if instance is not None:
            instance = int(instance)
            found = found[instance:instance + 1]
        return found

    def remove_node(self, target: Dict[str, Any]) -> bool:
        def walk(node) -> bool:
            children = node.get("children", [])
            if target in children:
                children.remove(target)
                return True
            return any(walk(child) for child in children)

        with self._lock:
            return walk(self.screen)

    def record_rpc(self, method: str, params: Any):
        with self._lock:
            self.rpc_calls.append((method, params))

    def rpc_calls_of(self, method: str) -> List[Any]:
        with self._lock:
            return [params for name, params in self.rpc_calls if name == method]

    def last_rpc(self, method: str) -> Any:
        calls = self.rpc_calls_of(method)
        return calls[-1] if calls else None

    # -- shell -----------------------------------------------------------
    def _run_shell(self, cmdargs: Union[str, Sequence[str]]) -> str:
        if isinstance(cmdargs, str):
            args = shlex.split(cmdargs)
        else:
            args = [str(a) for a in cmdargs]
        self.shell_calls.append(args)
        if not args:
            return ""
        cmd, rest = args[0], args[1:]
        if cmd == "getprop":
            return self.props.get(rest[0], "") if rest else ""
        if cmd == "wm" and rest[:1] == ["size"]:
            return "Physical size: %dx%d" % SCREEN_SIZE
        if cmd == "settings":
            if rest[:1] == ["get"]:
                return IME_ID if rest[-1:] == ["default_input_method"] else ""
            return ""
        if cmd == "ime":
            if rest[:1] == ["list"]:
                return IME_ID if self.ime_enabled else ""
            return ""
        if cmd == "pm":
            return self._shell_pm(rest)
        if cmd == "ps":
            lines = ["USER PID PPID VSZ RSS WCHAN ADDR S NAME"]
            for pkg, pid in sorted(self.running.items(), key=lambda item: item[1]):
                lines.append("u0_a123 %d 123 1010000 27580 SyS_epoll_ 0000000000 S %s" % (pid, pkg))
            return "\n".join(lines)
        if cmd == "cmd" and rest[:2] == ["package", "resolve-activity"]:
            pkg = rest[-1]
            if pkg in self.packages:
                return "priority=0 preferredOrder=0\n%s/%s" % (pkg, MAIN_ACTIVITY)
            return "No activity found"
        if cmd == "am":
            return self._shell_am(rest)
        if cmd == "monkey":
            if "-p" in rest:
                self._start_package(rest[rest.index("-p") + 1], MAIN_ACTIVITY)
            return "Events injected: 1"
        if cmd == "dumpsys":
            return self._shell_dumpsys(rest)
        if cmd == "input":
            return ""
        if cmd in ("rm", "mkdir", "kill", "chmod", "killall"):
            return ""
        raise AdbShellError("mock shell does not support: %s" % " ".join(args))

    def _shell_pm(self, args: Sequence[str]) -> str:
        if args[:1] == ["list"]:
            flags = set(args[args.index("packages") + 1:]) if "packages" in args else set()
            packages = self.packages
            if "-3" in flags:
                packages = [p for p in packages if not p.startswith("com.android")]
            return "\n".join("package:%s" % p for p in packages)
        if args[:1] == ["path"]:
            pkg = args[1]
            return "package:/data/app/%s/base.apk" % pkg if pkg in self.packages else ""
        if args[:1] == ["clear"]:
            return "Success"
        if args[:1] == ["uninstall"]:
            self.uninstall(args[1])
            return "Success"
        if args[:1] == ["grant"]:
            return ""
        raise AdbShellError("mock pm does not support: %s" % " ".join(args))

    def _start_package(self, package: str, activity: str) -> None:
        if package not in self.packages:
            self.packages.append(package)
        self.running[package] = self.next_pid
        self.next_pid += 1
        self.current = {"package": package, "activity": activity}

    def _shell_am(self, args: Sequence[str]) -> str:
        if args[:1] == ["start"]:
            if "-n" in args:
                package, _, activity = args[args.index("-n") + 1].partition("/")
                self._start_package(package, activity or MAIN_ACTIVITY)
            return "Starting: Intent { act=android.intent.action.MAIN }"
        if args[:1] == ["force-stop"]:
            package = args[1]
            self.running.pop(package, None)
            if self.current["package"] == package:
                self.current = {"package": None, "activity": None}
            return ""
        if args[:1] == ["broadcast"]:
            action = args[args.index("-a") + 1] if "-a" in args else ""
            extras: Dict[str, str] = {}
            for index, token in enumerate(args):
                if token in ("--es", "--ei") and index + 2 < len(args):
                    extras[args[index + 1]] = args[index + 2]
            self.broadcasts.append((action, extras))
            return 'Broadcast completed: result=-1, data="success"'
        return ""

    def _shell_dumpsys(self, args: Sequence[str]) -> str:
        if args[:2] == ["activity", "activities"]:
            if not self.current["package"]:
                return "Display #0 (activities from top to bottom):\n"
            package = self.current["package"]
            activity = self.current["activity"]
            pid = self.running.get(package, 0)
            return (
                "Display #0 (activities from top to bottom):\n"
                "  * Task{8ea3a4c #123 type=standard A=10086:%s}\n"
                "    mResumedActivity: ActivityRecord{2c8f4a3 u0 %s/%s t123}\n"
                "    app=ProcessRecord{4f1c2a %d:%s/u0a123}\n"
            ) % (package, package, activity, pid, package)
        if args[:1] == ["package"]:
            package = args[1]
            if package == U2_PACKAGE:
                if self.uiautomator_version is None:
                    return ""
                return (
                    "Packages:\n"
                    "  Package [%s] (abc):\n"
                    "    versionName=%s\n"
                    "    versionCode=42\n"
                    "    pkgFlags=[ DEBUGGABLE HAS_CODE ]\n"
                ) % (package, self.uiautomator_version)
            if package not in self.packages:
                return ""
            return (
                "Packages:\n"
                "  Package [%s] (abc):\n"
                "    versionName=1.2.3\n"
                "    versionCode=42\n"
                "    pkgFlags=[ DEBUGGABLE HAS_CODE ]\n"
                "    firstInstallTime=2024-01-01 00:00:00\n"
                "    lastUpdateTime=2024-01-02 00:00:00\n"
                "    PackageSignatures{1234 [deadbeef]}\n"
                "    targetSdk=34\n"
                "    android.permission.CAMERA: granted=false\n"
                "    com.android.voicemail.permission.ADD_VOICEMAIL: granted=false, flags=[ USER_SENSITIVE_WHEN_GRANTED]\n"
                "    android.permission.RECORD_AUDIO: granted=true, flags=[ USER_SET]\n"
            ) % package
        if args[:1] == ["window"]:
            return ""
        raise AdbShellError("mock dumpsys does not support: %s" % " ".join(args))


class MockU2Server(object):
    """Local HTTP server that answers /ping and /jsonrpc/0."""

    def __init__(self, device: MockAdbDevice):
        self.device = device
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(device))
        self._thread = None

    @property
    def address(self):
        return self._httpd.server_address

    def start(self):
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        kwargs={"poll_interval": 0.02},
                                        daemon=True,
                                        name="mock-u2-server")
        self._thread.start()

    def close(self):
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=2)


def _make_handler(device: MockAdbDevice):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            logger.debug("mock u2: " + format, *args)

        def _send(self, body: bytes, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/ping":
                self._send(b"pong")
            else:
                self._send(b"not found", status=404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            response = self._dispatch(payload)
            self._send(json.dumps(response).encode())

        def _dispatch(self, payload: Dict[str, Any]) -> Dict[str, Any]:
            method = payload.get("method", "")
            params = payload.get("params")
            if params is None:
                params = []
            device.record_rpc(method, params)
            try:
                result = _handle_rpc(device, method, params)
                return {"jsonrpc": "2.0", "id": payload.get("id"), "result": result}
            except MockRPCError as error:
                return {
                    "jsonrpc": "2.0",
                    "id": payload.get("id"),
                    "error": {"code": error.code, "message": error.message, "data": error.message},
                }
            except Exception as error:  # pragma: no cover - surfaced to the test
                logger.exception("mock u2 handler failed")
                return {
                    "jsonrpc": "2.0",
                    "id": payload.get("id"),
                    "error": {"code": -32603, "message": str(error), "data": str(error)},
                }

    return Handler


def _require(device: MockAdbDevice, selector: Any) -> Dict[str, Any]:
    found = device.select(selector)
    if not found:
        raise MockRPCError(-32002, "uiautomator.UiObjectNotFoundException: %r" % (selector,))
    return found[0]


def _handle_rpc(device: MockAdbDevice, method: str, params: Any) -> Any:
    if method == "deviceInfo":
        return {
            "displayRotation": device.display_rotation,
            "displaySizeDpX": SCREEN_SIZE[0],
            "displaySizeDpY": SCREEN_SIZE[1],
            "screenOn": device.screen_on,
            "productName": "Mock Phone",
        }
    if method == "dumpWindowHierarchy":
        display_id = params[3] if len(params) >= 4 else 0
        screen = device.screens.get(display_id)
        if screen is None:
            raise MockRPCError(-32000, "display %s not found" % display_id)
        return screen_xml(screen)
    if method == "getDisplays":
        return [{"id": display_id, "width": size[0], "height": size[1]}
                for display_id, size in sorted(device.display_sizes.items())]
    if method == "getDisplayFlags":
        display_id = params[0] if params else 0
        if display_id not in device.display_sizes:
            return -1
        return device.display_flags.get(display_id, 0)
    if method == "getImeWindow":
        display_id = params[0] if params else 0
        if display_id == 0:
            return [0, 1500, SCREEN_SIZE[0], SCREEN_SIZE[1]]
        return None
    if method == "setDisplayImePolicy":
        display_id, policy = params[0], params[1]
        if display_id == 0:
            # The default display's policy is fixed by the platform.
            return False
        if policy not in (0, 1, 2):
            raise MockRPCError(-32602, "unknown display IME policy %r" % (policy,))
        device.display_ime_policies[display_id] = policy
        return True
    if method == "getDisplayImePolicy":
        display_id = params[0] if params else 0
        return device.display_ime_policies.get(display_id, 1)
    if method == "createVirtualDisplay":
        (name, width, height, dpi, flags, destroy_content,
         system_decorations, ime_policy) = params
        if not isinstance(name, str) or not name.strip():
            raise MockRPCError(-32602, "invalid virtual display name %r" % (name,))
        if not (isinstance(width, int) and width > 0
                and isinstance(height, int) and height > 0):
            raise MockRPCError(-32602, "invalid virtual display size %r x %r"
                               % (width, height))
        if not isinstance(dpi, int) or dpi < 0:
            raise MockRPCError(-32602, "invalid virtual display dpi %r" % (dpi,))
        if not isinstance(flags, int) or flags < 0:
            raise MockRPCError(-32602, "invalid virtual display flags %r" % (flags,))
        if not isinstance(destroy_content, bool) or not isinstance(system_decorations, bool):
            raise MockRPCError(-32602, "invalid virtual display toggle")
        if ime_policy not in (-1, 0, 1, 2):
            raise MockRPCError(-32602, "unknown display IME policy %r" % (ime_policy,))
        effective_flags = flags
        if destroy_content:
            effective_flags |= uiautomator2.VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL
        if system_decorations:
            effective_flags |= uiautomator2.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS
        display_id = device.next_virtual_display_id
        device.next_virtual_display_id += 1
        device.display_sizes[display_id] = (width, height)
        device.screens[display_id] = _node(
            cls="android.widget.FrameLayout",
            rid="android:id/decor_content_parent",
            bounds=(0, 0, width, height))
        device.display_flags[display_id] = _display_flags_for_virtual(effective_flags)
        device.virtual_displays[display_id] = {
            "name": name, "width": width, "height": height, "dpi": dpi,
            "flags": effective_flags, "rotation": 0,
        }
        if ime_policy != -1:
            device.display_ime_policies[display_id] = ime_policy
        return display_id
    if method == "resizeVirtualDisplay":
        display_id, width, height, dpi = params
        virtual_display = device.virtual_displays.get(display_id)
        if virtual_display is None:
            return False
        if not (isinstance(width, int) and width > 0
                and isinstance(height, int) and height > 0):
            raise MockRPCError(-32602, "invalid virtual display size %r x %r"
                               % (width, height))
        if not isinstance(dpi, int) or dpi < 0:
            raise MockRPCError(-32602, "invalid virtual display dpi %r" % (dpi,))
        virtual_display["width"] = width
        virtual_display["height"] = height
        if dpi > 0:
            virtual_display["dpi"] = dpi
        device.display_sizes[display_id] = (width, height)
        device.screens[display_id] = _node(
            cls="android.widget.FrameLayout",
            rid="android:id/decor_content_parent",
            bounds=(0, 0, width, height))
        return True
    if method == "setVirtualDisplayRotation":
        display_id, rotation = params
        if display_id not in device.virtual_displays or rotation not in (0, 1, 2, 3):
            return False
        device.virtual_displays[display_id]["rotation"] = rotation
        device.display_rotations[display_id] = rotation
        return True
    if method == "releaseVirtualDisplay":
        display_id = params[0]
        if display_id not in device.virtual_displays:
            return False
        device.virtual_displays.pop(display_id, None)
        device.display_sizes.pop(display_id, None)
        device.screens.pop(display_id, None)
        device.display_flags.pop(display_id, None)
        device.display_ime_policies.pop(display_id, None)
        device.display_rotations.pop(display_id, None)
        return True
    if method == "takeScreenshot":
        return device.take_screenshot_b64()
    if method == "objInfo":
        return _info(_require(device, params[0]))
    if method == "objInfoOfAllInstances":
        return [_info(node) for node in device.select(params[0])]
    if method == "exist":
        selector = params[0]
        if not isinstance(selector, str) and not selector.get("childOrSibling"):
            # The real server turns a flat selector into a BySelector, which
            # cannot carry instance, so the instance is dropped and any single
            # match answers True (issue #1241). A selector chain takes the
            # UiSelector path, which does apply the instance.
            selector = {k: v for k, v in selector.items() if k != "instance"}
        return len(device.select(selector)) > 0
    if method == "count":
        return len(device.select(params[0]))
    if method == "waitForExists":
        selector, timeout_ms = params[0], params[1]
        if device.select(selector):
            return True
        # Cap the wait: a bad default timeout must not stall CI.
        threading.Event().wait(min(timeout_ms / 1000.0, 0.5))
        return len(device.select(selector)) > 0
    if method == "waitUntilGone":
        selector, timeout_ms = params[0], params[1]
        if not device.select(selector):
            return True
        threading.Event().wait(min(timeout_ms / 1000.0, 0.5))
        return not device.select(selector)
    if method == "click":
        x, y = params[0], params[1]
        for node in device.nodes():
            if node.get("text") == "Continue":
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", node["bounds"]))
                if x1 <= x <= x2 and y1 <= y <= y2:
                    device.remove_node(node)
                    break
        return True
    if method == "sendText":
        text, display_id = params[0], params[1]
        if text and not text.isascii():
            return False
        if display_id != 0:
            for node in device.nodes(display_id):
                if node.get("focused") == "true" and node.get("editable") == "true":
                    node["text"] = node.get("text", "") + (text or "")
                    break
        return True
    if method == "sendAction":
        return True
    if method in ("pressKey", "pressKeyCode", "longPressKey", "longPressKeyCode",
                  "injectInputEvent", "performActions", "swipe",
                  "swipePoints", "drag", "dragTo", "flingForward", "flingBackward",
                  "flingToBeginning", "flingToEnd", "scrollForward", "scrollBackward",
                  "scrollToBeginning", "scrollToEnd", "scrollTo", "gesture",
                  "pinchIn", "pinchOut", "openNotification", "openQuickSettings",
                  "wakeUp", "sleep", "freezeRotation", "pasteClipboard",
                  "clearInputText", "clearLastTraversedText", "clearLastToast"):
        if method == "wakeUp":
            device.screen_on = True
        elif method == "sleep":
            device.screen_on = False
        elif method == "clearLastToast":
            device.last_toast = None
        elif method == "clearLastTraversedText":
            device.last_traversed_text = ""
        elif method == "pinchIn":
            for node in device.nodes():
                if node.get("text", "").startswith("Result:"):
                    node["text"] = "Result: 0.50"
        return True
    if method == "setOrientation":
        orientation = params[0]
        device.display_rotation = {"natural": 0, "left": 1, "upsidedown": 2, "right": 3}[orientation]
        return True
    if method == "getLastTraversedText":
        return device.last_traversed_text
    if method == "makeToast":
        device.last_toast = params[0]
        return True
    if method == "getLastToast":
        return device.last_toast
    if method == "setClipboard":
        device.clipboard = params[1]
        return True
    if method == "getClipboard":
        return device.clipboard
    if method == "setText":
        node = _require(device, params[0])
        node["text"] = params[1]
        return True
    if method == "getText":
        return _require(device, params[0]).get("text", "")
    if method == "clearTextField":
        _require(device, params[0])["text"] = ""
        return True
    if method in ("childByText", "childByDescription", "childByInstance"):
        parent, selector, value = params[:3]
        # UiCollection searches the default hierarchy even for a scoped parent.
        if isinstance(parent, dict):
            parent = dict(parent, displayId=0)
        base = _require(device, parent)
        children = [child for child in base.get("children", []) if _matches(child, selector)]
        if method == "childByInstance":
            candidates = children[value:value + 1]
        else:
            field = "text" if method == "childByText" else "content-desc"
            candidates = [child for child in children if child.get(field) == value]
        if not candidates:
            raise MockRPCError(-32002, "uiautomator.UiObjectNotFoundException: %r" % value)
        # The Java API returns an opaque string ID, not a selector dictionary.
        handle = "ui-object-%d" % len(device._ui_objects)
        device._ui_objects[handle] = candidates[0]
        return handle
    raise MockRPCError(-32601, "Method not found: %s" % method)


@contextlib.contextmanager
def mock_device(serial: str = MOCK_SERIAL, port: int = DEFAULT_SERVER_PORT,
                packages: Sequence[str] = (PACKAGE,)):
    """Build a real ``uiautomator2.Device`` backed by the fake device."""
    device = MockAdbDevice(serial=serial, packages=packages)
    apk_dir = tempfile.TemporaryDirectory()
    apk_path = Path(apk_dir.name) / "u2.apk"
    apk_path.write_bytes(MOCK_APK)
    device.apk_size = apk_path.stat().st_size

    patchers = [
        mock.patch("uiautomator2.core.with_package_resource",
                   lambda name: contextlib.nullcontext(apk_path)),
        mock.patch("uiautomator2._input.with_package_resource",
                   lambda name: contextlib.nullcontext(apk_path)),
    ]
    for patcher in patchers:
        patcher.start()
    try:
        d = uiautomator2.Device(device, port=port)
        try:
            yield d
        finally:
            d.stop_uiautomator(wait=False)
    finally:
        for patcher in patchers:
            patcher.stop()
        device.close()
        apk_dir.cleanup()
