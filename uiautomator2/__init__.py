#!/usr/bin/env python
# -*- coding: utf-8 -*-

from __future__ import absolute_import, print_function

import base64
import contextlib
import dataclasses
import io
import logging
import os
import re
import time
import warnings
from functools import cached_property
from typing import Any, Dict, List, Optional, Tuple, Union

import adbutils
from lxml import etree
from PIL import Image
from retry import retry

from uiautomator2 import xpath
from uiautomator2._input import InputMethodMixIn
from uiautomator2._proto import HTTP_TIMEOUT, SCROLL_STEPS, Direction
from uiautomator2._selector import Selector, UiObject
from uiautomator2.abstract import AbstractShell, AbstractUiautomatorServer, ShellResponse
from uiautomator2.base import _BaseClient
from uiautomator2.core import DEFAULT_SERVER_PORT
from uiautomator2.exceptions import *
from uiautomator2.settings import Settings
from uiautomator2.swipe import SwipeExt
from uiautomator2.utils import deprecated, image_convert, list2cmdline
from uiautomator2.watcher import WatchContext, Watcher

_TOAST_SHOW_UNSUPPORTED = (
    "toast.show() was removed in uiautomator2 3.x (see docs/2to3.md): u2.apk "
    "no longer provides the makeToast RPC. Use d.last_toast to read the last "
    "toast shown on the device.")

WAIT_FOR_DEVICE_TIMEOUT = int(os.getenv("WAIT_FOR_DEVICE_TIMEOUT", 20))
# Display IME policy values, mirrors of WindowManager's DISPLAY_IME_POLICY_*:
# the RPCs pass them through to the platform, so the numbers are part of the
# client/server protocol.
DISPLAY_IME_POLICY_LOCAL = 0
DISPLAY_IME_POLICY_FALLBACK_DISPLAY = 1
DISPLAY_IME_POLICY_HIDE = 2

# Display.getFlags() bits needed for a virtual display to keep its own input
# focus without stealing the main screen's IME focus (Android 14+). These are
# the platform's hidden constants, stable across Android 14-17.
DISPLAY_FLAG_TRUSTED = 1 << 7
DISPLAY_FLAG_OWN_FOCUS = 1 << 11
DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED = 1 << 12

# DisplayManager.VIRTUAL_DISPLAY_FLAG_* bits for create_virtual_display.
# Several are hidden platform constants; the server passes the int through.
VIRTUAL_DISPLAY_FLAG_PUBLIC = 1 << 0
VIRTUAL_DISPLAY_FLAG_PRESENTATION = 1 << 1
VIRTUAL_DISPLAY_FLAG_SECURE = 1 << 2
VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY = 1 << 3
VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR = 1 << 4
VIRTUAL_DISPLAY_FLAG_CAN_SHOW_WITH_INSECURE_KEYGUARD = 1 << 5
VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH = 1 << 6
VIRTUAL_DISPLAY_FLAG_ROTATES_WITH_CONTENT = 1 << 7
VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL = 1 << 8
VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS = 1 << 9
VIRTUAL_DISPLAY_FLAG_TRUSTED = 1 << 10
VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP = 1 << 11
VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED = 1 << 12
VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED = 1 << 13
VIRTUAL_DISPLAY_FLAG_OWN_FOCUS = 1 << 14
VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP = 1 << 15
VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED = 1 << 16
VIRTUAL_DISPLAY_FLAG_ALLOWS_CONTENT_MODE_SWITCH = 1 << 17

# Used when create_virtual_display() is called without flags: a public,
# touchable display with its own focus that cannot steal the main screen's
# IME focus (the focus flags need Android 14+, older systems ignore them).
_DEFAULT_VIRTUAL_DISPLAY_FLAGS = (
    VIRTUAL_DISPLAY_FLAG_PUBLIC
    | VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY
    | VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH
    | VIRTUAL_DISPLAY_FLAG_ROTATES_WITH_CONTENT
    | VIRTUAL_DISPLAY_FLAG_TRUSTED
    | VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP
    | VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED
    | VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED
    | VIRTUAL_DISPLAY_FLAG_OWN_FOCUS
    | VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP
    | VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED
)


def _missing_display_focus_flags(flags: int) -> List[str]:
    """Names of the focus-isolation display flags missing from ``flags``."""
    missing = []
    if not flags & DISPLAY_FLAG_TRUSTED:
        missing.append("FLAG_TRUSTED")
    if not flags & DISPLAY_FLAG_OWN_FOCUS:
        missing.append("FLAG_OWN_FOCUS")
    if not flags & DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED:
        missing.append("FLAG_STEAL_TOP_FOCUS_DISABLED")
    return missing

# pasteClipboard injects Ctrl+V and returns before the focused view reads the
# clipboard; wait this long for the text to show up before restoring.
PASTE_CONSUME_TIMEOUT = 1.0
# Seconds between successive MOVE events in an interpolated touch.move().
_TOUCH_MOVE_INTERVAL = 0.02
# A swipe-form long_click must not run up to the JSON-RPC deadline: leaving a
# margin avoids a timeout that jsonrpc_call would treat as a server failure and
# retry, injecting the same gesture twice.
_LONG_CLICK_TIMEOUT_MARGIN = 10
# The server delays 5 ms before the first move and sends (steps-1) moves before
# UP, so steps * 5 ms is roughly the pressed time.
_LONG_CLICK_SWIPE_STEP_SECONDS = 0.005
# ViewConfiguration.getLongPressTimeout() defaults to 500 ms and AndroidX
# Gestures.longClick presses for 1.5x that. A swipe whose UP lands exactly on
# the threshold can be seen as a short press on fast devices, so keep the same
# margin: with use_swipe=True, duration is a lower bound on the press time.
_LONG_CLICK_SWIPE_PRESS_RATIO = 1.5
# Maximum requested duration, i.e. the swipe that still fits the timeout.
_LONG_CLICK_MAX_DURATION = (
    (HTTP_TIMEOUT - _LONG_CLICK_TIMEOUT_MARGIN) / _LONG_CLICK_SWIPE_PRESS_RATIO
)

logger = logging.getLogger(__name__)

def enable_pretty_logging(level=logging.DEBUG):
    if not logger.handlers: # pragma: no cover
        # Configure handler
        handler = logging.StreamHandler()
        formatter = logging.Formatter('[%(levelname)1.1s %(asctime)s %(module)s:%(lineno)d pid:%(process)d] %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    logger.setLevel(level)

def _validate_display_id(display_id: int) -> int:
    if isinstance(display_id, bool) or not isinstance(display_id, int) or display_id < 0:
        raise ValueError(f"display_id must be a non-negative integer, got {display_id!r}")
    return display_id


def _normalize_pointer_gestures(gestures) -> List[List[Tuple[Any, Any]]]:
    if gestures is None:
        raise ValueError("gestures must provide at least 2 pointers")
    try:
        pointers = list(gestures)
    except TypeError:
        raise ValueError("gestures must be a sequence of pointer trajectories")
    if len(pointers) < 2:
        raise ValueError("gestures must provide at least 2 pointers")
    normalized: List[List[Tuple[Any, Any]]] = []
    for pointer in pointers:
        try:
            points = list(pointer)
        except TypeError:
            raise ValueError("each pointer trajectory must be a sequence of (x, y) points")
        if not points:
            raise ValueError("each pointer trajectory needs at least one point")
        path: List[Tuple[Any, Any]] = []
        for point in points:
            try:
                x, y = point
            except (TypeError, ValueError):
                raise ValueError("each point must be an (x, y) pair")
            path.append((x, y))
        normalized.append(path)
    return normalized


def _gestures_to_w3c_actions(normalized: List[List[Tuple[Any, Any]]]):
    max_steps = max(len(path) for path in normalized)
    sources = []
    for index, path in enumerate(normalized):
        steps = [
            {"type": "pointerMove", "duration": 0,
             "x": path[0][0], "y": path[0][1]},
            {"type": "pointerDown", "button": 0},
        ]
        for step_index in range(1, max_steps):
            if step_index < len(path):
                x, y = path[step_index]
                steps.append({"type": "pointerMove", "duration": 5,
                              "x": x, "y": y})
            else:
                steps.append({"type": "pause", "duration": 5})
        steps.append({"type": "pointerUp", "button": 0})
        sources.append({
            "type": "pointer",
            "id": "finger%d" % (index + 1),
            "parameters": {"pointerType": "touch"},
            "actions": steps,
        })
    return sources


def _normalize_w3c_sources(sources):
    if not isinstance(sources, (list, tuple)):
        raise ValueError("actions must be a list of W3C action sources")
    if not sources:
        raise ValueError("actions must not be empty")
    normalized = []
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("each W3C action source must be a dict")
        if not isinstance(source.get("actions"), (list, tuple)):
            raise ValueError("each W3C action source needs an actions list")
        steps = []
        for step in source["actions"]:
            if not isinstance(step, dict):
                raise ValueError("each W3C action must be a dict")
            steps.append(dict(step))
        item = dict(source)
        item["actions"] = steps
        normalized.append(item)
    return normalized


def _validate_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def _validate_non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


class _Device(_BaseClient):
    __orientation = (  # device orientation
        (0, "natural", "n", 0), (1, "left", "l", 90),
        (2, "upsidedown", "u", 180), (3, "right", "r", 270))

    def show_touch_trace(self, pointer_location: bool = True, show_touches: bool = True):
        """
        Show touch trace on device screen

        Args:
            pointer_location (bool): screen overlay showing current touch data
            show_touches (bool): show visual feedback for taps
        """
        self.shell(f"settings put system pointer_location {int(pointer_location)}")
        self.shell(f"settings put system show_touches {int(show_touches)}")

    def window_size(self, display_id: Optional[int] = None):
        """Return (width, height) of a display.

        Args:
            display_id (int): target display. None or 0 uses the physical
                display (no extra RPC); a secondary display is resolved through
                getDisplays().
        """
        if display_id is None or display_id == 0:
            w, h = self._dev.window_size()
            return w, h
        _validate_display_id(display_id)
        displays = self.displays()
        for display in displays:
            if display["id"] == display_id:
                return display["width"], display["height"]
        raise ValueError(f"display {display_id} not found, available: "
                         f"{[display['id'] for display in displays]}")

    def displays(self) -> List[Dict[str, int]]:
        """List displays as ``[{"id": 0, "width": 1080, "height": 2400}, ...]``.

        Requires a u2.apk that knows ``getDisplays``.
        """
        try:
            return self.jsonrpc.getDisplays()
        except RPCUnknownError as e:
            # Only a missing RPC means the APK is too old. A server-side
            # failure must keep its own message instead of suggesting an
            # unrelated reinstall.
            if "-32601" not in str(e) and "Method not found" not in str(e):
                raise
            raise RPCUnknownError(
                "getDisplays is not supported by the installed u2.apk; "
                "upgrade it with `python -m uiautomator2 init`") from e

    def display(self, display_id: int) -> "DisplayProxy":
        """Return a device handle scoped to one display.

        All coordinate gestures, hierarchy dumps, selectors, xpath, key events,
        text input and app starts on the handle default to ``display_id``.

        Example:
            d.display(5).click(0.5, 0.5)
            d.display(5)(text="Login").click()
        """
        return DisplayProxy(self, display_id)

    def screenshot(self, filename: Optional[str] = None, format="pillow", display_id: Optional[int] = None, quality: Optional[int] = 80):
        """
        Take screenshot of device

        Returns:
            PIL.Image.Image, np.ndarray (OpenCV format) or None

        Args:
            filename (str): saved filename, if filename is set then return None
            format (str): used when filename is empty. one of ["pillow", "opencv"]
            display_id (int): use specific display if device has multiple screen
            quality (int): JPEG quality (1-100) for the device-side screenshot,
                defaults to 80. Pass None to get a lossless PNG from the
                uiautomator server instead (no adb screencap round trip), so
                pixel colors stay exact. Save as .png, a .jpg save compresses
                again.

        Examples:
            screenshot("saved.jpg")
            screenshot().save("saved.png")
            screenshot(quality=None).save("lossless.png")  # no JPEG artifacts
            cv2.imwrite('saved.jpg', screenshot(format='opencv'))
        """
        if quality is not None and not 1 <= quality <= 100:
            raise ValueError(f"quality must be between 1 and 100, or None for lossless: {quality!r}")

        if display_id is None and quality is None:
            # The server next to /jsonrpc/0 also serves /screenshot/0 as a PNG,
            # which skips the JPEG encoder on the device.
            r = self.http_get("/screenshot/0", timeout=HTTP_TIMEOUT)
            pil_img = Image.open(io.BytesIO(r.content))
        elif display_id is None:
            base64_data = self.jsonrpc.takeScreenshot(1, quality)
            # takeScreenshot may return None
            if base64_data:
                jpg_raw = base64.b64decode(base64_data)
                pil_img = Image.open(io.BytesIO(jpg_raw))
            else:
                pil_img = self._dev.screenshot(display_id=0)
        else:
            pil_img = self._dev.screenshot(display_id=display_id)
        
        if filename:
            pil_img.save(filename)
            return
        return image_convert(pil_img, format)
        
    def dump_hierarchy(self, compressed=False, pretty=False, max_depth: Optional[int] = None, root_in_active: Optional[bool] = None, display_id: Optional[int] = None) -> str:
        """
        Dump window hierarchy

        Args:
            compressed (bool): return compressed xml
            pretty (bool): pretty print xml
            max_depth (int): max depth of hierarchy
            root_in_active (bool): dump only the active window root when set
            display_id (int): dump the hierarchy of this display instead of the
                default one (Android 11+)

        Returns:
            xml content
        """
        if display_id is not None:
            _validate_display_id(display_id)
        try:
            if max_depth is None:
                max_depth = self.settings['max_depth']
            content = self._do_dump_hierarchy(compressed, max_depth, root_in_active, display_id)
        except HierarchyEmptyError: # pragma: no cover
            logger.warning("dump empty, return empty xml")
            content = '<?xml version=\'1.0\' encoding=\'UTF-8\' standalone=\'yes\' ?>\r\n<hierarchy rotation="0" />'

        if pretty:
            root = etree.fromstring(content.encode("utf-8"))
            content = etree.tostring(root, pretty_print=True, encoding='UTF-8', xml_declaration=True)
            content = content.decode("utf-8")
        return content

    @retry(HierarchyEmptyError, tries=3, delay=1)
    def _do_dump_hierarchy(self, compressed=False, max_depth=None, root_in_active: Optional[bool] = None, display_id: Optional[int] = None) -> str:
        if max_depth is None:
            max_depth = 50
        if display_id:
            content = self.jsonrpc.dumpWindowHierarchy(compressed, max_depth,
                                                       bool(root_in_active), display_id)
        elif root_in_active is None:
            content = self.jsonrpc.dumpWindowHierarchy(compressed, max_depth)
        else:
            content = self.jsonrpc.dumpWindowHierarchy(compressed, max_depth, root_in_active)
        if content == "":
            raise HierarchyEmptyError("dump hierarchy is empty")
        
        # '<?xml version=\'1.0\' encoding=\'UTF-8\' standalone=\'yes\' ?>\r\n<hierarchy rotation="0" />'
        if '<hierarchy rotation="0" />' in content:
            logger.debug("dump empty, call clear_traversed_text and retry")
            # self.clear_traversed_text()
            raise HierarchyEmptyError("dump hierarchy is empty with no children")
        return content

    def implicitly_wait(self, seconds: Optional[float] = None) -> float:
        """set default wait timeout
        Args:
            seconds(float): to wait element show up

        Returns:
            Current implicitly wait seconds

        Deprecated:
            recommend use: d.settings['wait_timeout'] = 10
        """
        if seconds:
            self.settings["wait_timeout"] = seconds
        return self.settings['wait_timeout']

    def pos_rel2abs(self, x, y, display_id: Optional[int] = None):
        """Convert percent coordinates to pixels using the target display size.

        A display may be smaller than the physical screen (a VirtualDisplay often
        is), so resolving a relative coordinate against the default display would
        inject the event at the wrong place. Absolute coordinates skip the
        getDisplays() round trip.
        """
        assert x >= 0
        assert y >= 0

        if x < 1 or y < 1:
            if display_id:
                size = self.window_size(display_id)
            else:
                size = self.window_size()
            if x < 1:
                x = int(size[0] * x)
            if y < 1:
                y = int(size[1] * y)
        return x, y

    @contextlib.contextmanager
    def _operation_delay(self, operation_name: str = None):
        before, after = self.settings['operation_delay']
        # 排除不要求延迟的方法
        if operation_name not in self.settings['operation_delay_methods']:
            before, after = 0, 0

        if before:
            logger.debug(f"operation [{operation_name}] pre-delay {before}s")
            time.sleep(before)
        yield
        if after:
            logger.debug(f"operation [{operation_name}] post-delay {after}s")
            time.sleep(after)

    @cached_property
    def _touch_positions(self):
        # Each access to d.touch creates a fresh chain. Keep active positions
        # in pixels on the device so separate calls and display proxies agree.
        return {}

    @cached_property
    def _touch_rejected(self):
        # Display IDs with a rejected injection since their last down().
        return set()

    @cached_property
    def _touch_display_id(self):
        # Most recently addressed display, shared across fresh touch chains.
        return [0]

    @property
    def touch(self):
        """Inject single-pointer events on a display.

        A single MOVE may be ignored by a scrollable view. Use multiple
        steps for a drag, or use swipe() for a complete swipe::

            d.touch.down(360, 900).move(360, 300, steps=12).up(360, 300)
            d.display(5).touch.down(.5, .8).move(.5, .2, steps=12).up(.5, .2)

        The chain's ``ok`` reports whether any injection was rejected on
        the most recently addressed display since its last down(). Touch
        state is shared per device and display across separate calls and
        display proxies. Each access to d.touch returns a fresh chain.
        RPC errors propagate.

        Multi-touch gestures are available through ``perform_actions``.
        """
        ACTION_DOWN = 0
        ACTION_MOVE = 2
        ACTION_UP = 1

        obj = self
        positions = self._touch_positions
        rejected = self._touch_rejected
        last_display = self._touch_display_id

        class _Touch:
            @property
            def ok(self):
                return last_display[0] not in rejected

            def _inject(self, action: int, x, y, display_id: int):
                # Invalidate the origin on UP, rejection or RPC failure.
                last_display[0] = display_id
                active = positions.pop(display_id, None) is not None
                if display_id == 0:
                    result = obj.jsonrpc.injectInputEvent(action, x, y, 0)
                else:
                    result = obj.jsonrpc.injectInputEvent(
                        action, x, y, 0, display_id)
                if result is False:
                    rejected.add(display_id)
                elif (action == ACTION_DOWN
                      or (action == ACTION_MOVE and active)):
                    positions[display_id] = x, y
                return result

            def down(self, x, y, display_id: int = 0):
                _validate_display_id(display_id)
                x, y = obj.pos_rel2abs(x, y, display_id)
                rejected.discard(display_id)
                self._inject(ACTION_DOWN, x, y, display_id)
                return self

            def move(self, x, y, display_id: int = 0, *, steps: int = 1,
                     interval: float = _TOUCH_MOVE_INTERVAL):
                """Send steps MOVE events, including the exact endpoint.

                steps is a positive integer, default 1 (a single MOVE).
                Multiple steps need a down on the same display. Wait
                interval seconds between events (default 0.02, zero skips
                the wait). A rejected event stops the remaining steps.

                Example:
                    d.touch.down(50, 600).move(50, 100, steps=8).up(50, 100)
                """
                _validate_display_id(display_id)
                _validate_positive_int(steps, "steps")
                if (isinstance(interval, bool)
                        or not isinstance(interval, (int, float))
                        or not 0 <= interval < float("inf")):
                    raise ValueError(
                        "interval must be finite and non-negative")
                if steps > 1 and display_id not in positions:
                    # A rejected down() must still let a chain reach up().
                    if display_id in rejected:
                        last_display[0] = display_id
                        return self
                    raise ValueError(
                        "move() with steps > 1 requires a successful "
                        f"down() on display {display_id}")

                x, y = obj.pos_rel2abs(x, y, display_id)
                if steps > 1:
                    sx, sy = positions[display_id]
                    for i in range(1, steps):
                        px = sx + (x - sx) * i / steps
                        py = sy + (y - sy) * i / steps
                        result = self._inject(ACTION_MOVE, px, py, display_id)
                        if result is False:
                            return self
                        if interval:
                            time.sleep(interval)
                self._inject(ACTION_MOVE, x, y, display_id)
                return self

            def up(self, x, y, display_id: int = 0):
                _validate_display_id(display_id)
                x, y = obj.pos_rel2abs(x, y, display_id)
                self._inject(ACTION_UP, x, y, display_id)
                return self

            def perform_actions(self, actions, display_id: int = 0):
                """Perform W3C WebDriver actions on the target display."""
                return obj.perform_actions(actions, display_id=display_id)

            def sleep(self, seconds: float):
                time.sleep(seconds)
                return self

        return _Touch()

    def _prepare_actions(self, actions, display_id: int):
        if isinstance(actions, dict):
            if "actions" not in actions:
                raise ValueError("actions object must contain an actions key")
            sources = _normalize_w3c_sources(actions["actions"])
            body = dict(actions)
            body["actions"] = [
                self._convert_action_source(source, display_id)
                for source in sources
            ]
            return body
        try:
            items = list(actions)
        except TypeError:
            raise ValueError("actions must be a W3C actions list or gesture trajectories")
        if not items:
            raise ValueError("actions must not be empty")
        if isinstance(items[0], dict):
            sources = _normalize_w3c_sources(items)
        else:
            normalized = _normalize_pointer_gestures(items)
            sources = _gestures_to_w3c_actions(normalized)
        return [
            self._convert_action_source(source, display_id)
            for source in sources
        ]

    def _convert_action_source(self, source, display_id: int):
        steps = []
        for step in source["actions"]:
            item = dict(step)
            if item.get("type") == "pointerMove" and "x" in item and "y" in item:
                x, y = self.pos_rel2abs(item["x"], item["y"], display_id)
                item["x"] = x
                item["y"] = y
            steps.append(item)
        converted = dict(source)
        converted["actions"] = steps
        return converted

    def perform_actions(self, actions, display_id: int = 0) -> bool:
        """Perform W3C WebDriver pointer actions on the target display.

        The W3C WebDriver actions format is the same action sequence accepted
        by WebDriverAgent's ``POST /actions`` endpoint: each pointer source has
        ``type="pointer"``, an ``id`` and an ``actions`` list containing
        ``pointerMove``, ``pointerDown``, ``pointerUp`` or ``pause`` items.
        A dict with an ``actions`` key, or the convenience trajectory format
        ``list[list[(x, y)]]``, is accepted as well.

        Args:
            actions: W3C actions array, {"actions": [...]} object, or pointer
                trajectories. Coordinates below 1 are relative to the target
                display size.
            display_id: target display ID.

        Returns:
            The boolean result reported by the server.
        """
        _validate_display_id(display_id)
        prepared = self._prepare_actions(actions, display_id)
        if display_id == 0:
            return self._display_rpc("performActions", prepared)
        return self._display_rpc("performActions", prepared, display_id)

    def perform_multi_pointer_gesture(self, gestures, display_id: int = 0) -> bool:
        """Perform a multi-touch gesture on the target display.

        Convenience wrapper around :meth:`perform_actions` accepting one
        trajectory per pointer: ``list[list[(x, y)]]``.
        """
        return self.perform_actions(gestures, display_id=display_id)

    def click(self, x: Union[float, int], y: Union[float, int], display_id: int = 0):
        _validate_display_id(display_id)
        x, y = self.pos_rel2abs(x, y, display_id)
        with self._operation_delay("click"):
            if display_id == 0:
                self.jsonrpc.click(x, y)
            else:
                self.jsonrpc.click(x, y, 100, display_id)

    def double_click(self, x, y, duration=0.1, display_id: int = 0):
        """
        double click position
        """
        _validate_display_id(display_id)
        x, y = self.pos_rel2abs(x, y, display_id)
        self.touch.down(x, y, display_id=display_id).up(x, y, display_id=display_id)
        time.sleep(duration)
        self.click(x, y, display_id=display_id)  # use click last is for htmlreport

    def long_click(self, x, y, duration: float = .5, display_id: int = 0, use_swipe: bool = False):
        '''long click at arbitrary coordinates.

        By default the press is injected as a click with a duration, which is
        the behaviour used by all devices and server versions. On a few
        devices a second long-click at the same coordinates is ignored when it
        is injected as a click; passing ``use_swipe=True`` sends a zero-length
        swipe instead, which those devices treat as a new gesture. The swipe
        form is opt-in because some implementations cancel a long-press as
        soon as they receive an ACTION_MOVE event, so on those devices it can
        silently turn a long press into a short press.

        With ``use_swipe=True`` the press lasts about ``1.5 * duration``
        (``steps * 5ms`` for ``steps`` proportional to ``duration``), because a
        press that lands exactly on the 500 ms long-press threshold can be
        treated as a short press on fast devices; ``duration`` is therefore a
        lower bound. A gesture must finish before the JSON-RPC timeout, so
        durations that would run longer than ``HTTP_TIMEOUT - 10`` seconds
        raise ``ValueError`` instead of being silently truncated; the 10 second
        margin covers connection and response overhead so the swipe cannot time
        out and be retried as a duplicate gesture.

        Args:
            duration (float): seconds of pressed (a lower bound when use_swipe=True)
            display_id (int): target display ID
            use_swipe (bool): send a zero-length swipe instead of a timed click
        '''
        _validate_display_id(display_id)
        x, y = self.pos_rel2abs(x, y, display_id)
        with self._operation_delay("click"):
            if use_swipe:
                if duration > _LONG_CLICK_MAX_DURATION:
                    raise ValueError(
                        f"long_click duration={duration}s exceeds the safe maximum of "
                        f"{_LONG_CLICK_MAX_DURATION}s (HTTP_TIMEOUT={HTTP_TIMEOUT}s "
                        f"minus a {_LONG_CLICK_TIMEOUT_MARGIN}s margin for connection "
                        f"and response overhead, divided by the "
                        f"{_LONG_CLICK_SWIPE_PRESS_RATIO}x long-press ratio)"
                    )
                steps = max(
                    2,
                    int(round(duration / _LONG_CLICK_SWIPE_STEP_SECONDS *
                              _LONG_CLICK_SWIPE_PRESS_RATIO)),
                )
                if display_id == 0:
                    self.jsonrpc.swipe(x, y, x, y, steps)
                else:
                    self.jsonrpc.swipe(x, y, x, y, steps, display_id)
            elif display_id == 0:
                self.jsonrpc.click(x, y, int(duration * 1000))
            else:
                self.jsonrpc.click(x, y, int(duration * 1000), display_id)

    def swipe(self, fx, fy, tx, ty, duration: Optional[float] = None, steps: Optional[int] = None, display_id: int = 0):
        """
        Args:
            fx, fy: from position
            tx, ty: to position
            duration (float): duration
            steps: 1 steps is about 5ms, if set, duration will be ignore
            display_id (int): target display ID

        Documents:
            uiautomator use steps instead of duration
            As the document say: Each step execution is throttled to 5ms per step.

        Links:
            https://developer.android.com/reference/android/support/test/uiautomator/UiDevice.html#swipe%28int,%20int,%20int,%20int,%20int%29
        """
        _validate_display_id(display_id)
        if duration is not None and steps is not None:
            warnings.warn("duration and steps can not be set at the same time, use steps", UserWarning)
            duration = None
        if duration:
            steps = int(duration * 200)
        if not steps:
            steps = SCROLL_STEPS
        logger.debug("swipe from (%s, %s) to (%s, %s), steps: %d", fx, fy, tx, ty, steps)
        fx, fy = self.pos_rel2abs(fx, fy, display_id)
        tx, ty = self.pos_rel2abs(tx, ty, display_id)
        steps = max(2, steps)  # step=1 has no swipe effect
        with self._operation_delay("swipe"):
            if display_id == 0:
                return self.jsonrpc.swipe(fx, fy, tx, ty, steps)
            return self.jsonrpc.swipe(fx, fy, tx, ty, steps, display_id)

    def swipe_points(self, points: List[Tuple[int, int]], duration: float = 0.5, display_id: int = 0):
        """
        Args:
            points: is point array containing at least one point object. eg [[200, 300], [210, 320]]
            duration: duration to inject between two points
            display_id (int): target display ID

        Links:
            https://developer.android.com/reference/android/support/test/uiautomator/UiDevice.html#swipe(android.graphics.Point[], int)
        """
        _validate_display_id(display_id)
        ppoints = []
        for p in points:
            x, y = self.pos_rel2abs(p[0], p[1], display_id)
            ppoints.append(x)
            ppoints.append(y)
        # Each step execution is throttled to 5ms per step. So for a 100 steps, the swipe will take about 1/ 2 second to complete
        steps = int(duration / .005)
        if display_id == 0:
            return self.jsonrpc.swipePoints(ppoints, steps)
        return self.jsonrpc.swipePoints(ppoints, steps, display_id)

    def drag(self, sx, sy, ex, ey, duration=0.5, display_id: int = 0):
        '''Swipe from one point to another point.'''
        _validate_display_id(display_id)
        sx, sy = self.pos_rel2abs(sx, sy, display_id)
        ex, ey = self.pos_rel2abs(ex, ey, display_id)
        with self._operation_delay("drag"):
            if display_id == 0:
                return self.jsonrpc.drag(sx, sy, ex, ey, int(duration * 200))
            return self.jsonrpc.drag(sx, sy, ex, ey, int(duration * 200), display_id)

    def press(self, key: Union[int, str], meta=None, display_id: int = 0):
        """
        press key via name or key code. Supported key name includes:
            home, back, left, right, up, down, center, menu, search, enter,
            delete(or del), recent(recent apps), volume_up, volume_down,
            volume_mute, camera, power.

        Args:
            display_id (int): inject the key event into this display (Android 11+).
                On Android 13+ the server targets the app focused on that
                display; when the target is rejected or its uid cannot be
                resolved this returns False instead of retrying an untargeted
                injection that could reach the main display's IME.
        """
        _validate_display_id(display_id)
        with self._operation_delay("press"):
            if display_id:
                if isinstance(key, int):
                    return self._display_rpc("pressKeyCode", key, meta or 0, display_id)
                return self._display_rpc("pressKey", key, display_id)
            if isinstance(key, int):
                return self.jsonrpc.pressKeyCode(
                    key, meta) if meta else self.jsonrpc.pressKeyCode(key)
            else:
                return self.jsonrpc.pressKey(key)
    
    def long_press(self, key: Union[int, str], display_id: int = 0) -> Optional[bool]:
        """
        long press key via name or key code

        Args:
            key: key name or key code
            display_id (int): target display ID. A secondary display is only
                injected through the server's targeted path; ``input -d
                keyevent --longpress`` follows the global input focus and can
                reach the main screen's IME, so it is never used as a fallback.

        Returns:
            True when the key was delivered to the target display. False when
            the server refused or could not resolve the display's focused app.
            On display 0 this wraps ``adb shell input keyevent --longpress``
            and returns None.

        Examples:
            long_press("home") same as "adb shell input keyevent --longpress KEYCODE_HOME"
        """
        _validate_display_id(display_id)
        with self._operation_delay("press"):
            if display_id:
                if isinstance(key, int):
                    return self._display_rpc("longPressKeyCode", key, display_id)
                return self._display_rpc("longPressKey", str(key).lower(), display_id)
            args = ["input", "keyevent", "--longpress",
                    str(key) if isinstance(key, int) else key.upper()]
            self.shell(args)

    def screen_on(self):
        self.jsonrpc.wakeUp()

    def screen_off(self):
        self.jsonrpc.sleep()

    @property
    def orientation(self) -> str:
        '''
        orienting the device to left/right or natural.
        left/l:       rotation=90 , displayRotation=1
        right/r:      rotation=270, displayRotation=3
        natural/n:    rotation=0  , displayRotation=0
        upsidedown/u: rotation=180, displayRotation=2
        '''
        return self.__orientation[self.info["displayRotation"]][1]

    @orientation.setter
    def orientation(self, value: str):
        '''setter of orientation property.'''
        for values in self.__orientation:
            if value in values:
                # can not set upside-down until api level 18.
                self.jsonrpc.setOrientation(values[1])
                break
        else:
            raise ValueError("Invalid orientation.")

    def freeze_rotation(self, freezed: bool = True):
        self.jsonrpc.freezeRotation(freezed)

    @property
    def last_traversed_text(self):
        '''get last traversed text. used in webview for highlighted text.'''
        return self.jsonrpc.getLastTraversedText()

    def clear_traversed_text(self):
        '''clear the last traversed text.'''
        self.jsonrpc.clearLastTraversedText()
    
    @property
    def last_toast(self) -> Optional[str]:
        return self.jsonrpc.getLastToast()
    
    def clear_toast(self):
        self.jsonrpc.clearLastToast()

    def open_notification(self):
        return self.jsonrpc.openNotification()

    def open_quick_settings(self):
        return self.jsonrpc.openQuickSettings()

    def open_url(self, url: str):
        self.shell(
            ['am', 'start', '-a', 'android.intent.action.VIEW', '-d', url])

    def exists(self, **kwargs):
        return self(**kwargs).exists

    @property
    def clipboard(self) -> Optional[str]:
        return self.jsonrpc.getClipboard()

    @clipboard.setter
    def clipboard(self, text: str):
        self.set_clipboard(text)

    def set_clipboard(self, text, label=None):
        '''
        Args:
            text: The actual text in the clip.
            label: User-visible label for the clip data.
        '''
        self.jsonrpc.setClipboard(label, text)
    
    def _display_text_field(self, display_id: int) -> UiObject:
        """Return an editable node on display_id without clicking it.

        ACTION_SET_TEXT works without focus. Clicking a field on a secondary
        display would request input focus and verify the field as a text
        target, which steals the active IME session from the main display and
        dismisses its keyboard.
        """
        display = self.display(display_id)
        field = display(focused=True)
        if field.exists:
            return field
        field = display(className="android.widget.EditText")
        if not field.exists:
            raise UiObjectNotFoundError({
                "code": -32002,
                "data": f"display {display_id} has no focused editable node or EditText",
                "method": "send_keys",
            })
        return field

    def clear_text(self, display_id: int = 0):
        """Clear the focused input text.

        On a secondary display the field is cleared with ACTION_SET_TEXT
        without clicking it, so the main display keeps its keyboard and input
        focus. ``xpath.set_text`` reuses this path.
        """
        _validate_display_id(display_id)
        if display_id:
            return self._display_text_field(display_id).set_text(None)
        self.jsonrpc.clearInputText()
    
    def send_keys(self, text: str, display_id: int = 0):
        """
        send text to the focused input area

        Args:
            text: input text
            display_id (int): target display. The global IME cannot target a
                display. On a secondary display a focused field receives
                printable ASCII text through directed key events (the same path
                as ``send_text``), which neither focuses an EditText nor starts
                an IME session, so the main display keeps its keyboard.
                Non-ASCII text, control characters and an unfocused fallback
                EditText use ACTION_SET_TEXT without clicking/focusing the
                field. Use ``send_text`` when the main display must keep its
                keyboard and only ASCII is needed.
        """
        _validate_display_id(display_id)
        if display_id:
            field = self._display_text_field(display_id)
            if (isinstance(text, str) and text.isascii() and text.isprintable()
                    and field.selector.get("focused")):
                # set_text() replaces the field content; mirror that with a
                # no-focus clear followed by targeted key events. If key
                # injection is unavailable (Android <13 target uid, old apk,
                # mapping failure), restore the full text with ACTION_SET_TEXT
                # instead of leaving the cleared field empty.
                field.set_text(None)
                try:
                    ok = self.send_text(text, display_id)
                except RPCUnknownError:
                    ok = False
                if ok:
                    return True
                return field.set_text(text)
            return field.set_text(text)
        # 使用el =self(focused=True); el.set_text(el.get_text()+text)不可取
        # 因为placeholder中的文字也会加进去
        previous = self.clipboard
        self.clipboard = text
        try:
            if self.clipboard != text:
                raise UiAutomationError("setClipboard failed")
            self.jsonrpc.pasteClipboard()
            # pasteClipboard injects Ctrl+V and returns when the event is
            # queued, not when the focused view has read the clipboard. Wait
            # for the text to show up so a busy app does not paste the
            # clipboard we are about to restore. Fields that hide their text
            # (passwords) never match, so this is bounded and best effort.
            deadline = time.time() + PASTE_CONSUME_TIMEOUT
            while text:
                try:
                    field = self.jsonrpc.getText(Selector(focused=True))
                except Exception:
                    field = None
                if isinstance(field, str) and text in field:
                    break
                if time.time() >= deadline:
                    break
                time.sleep(0.05)
        finally:
            # do not leave the typed text (maybe a password) in the clipboard.
            # Only text clips can be restored: a non-text clip (image/URI)
            # reads back as None and is replaced by an empty text clip.
            try:
                self.clipboard = previous or ""
            except Exception as e:
                logger.warning("restore clipboard failed: %s", e)

    def keyevent(self, v, display_id: int = 0) -> Optional[bool]:
        """Send a key event.

        Args:
            v: eg home wakeup back
            display_id (int): inject the key event into this display (Android 10+).
                A secondary display uses only the server's targeted injection:
                ``input -d keyevent`` follows the global input focus and can
                reach the main display's IME, so it is never a fallback.
                False means the server could not deliver the key. On display 0
                this runs ``adb shell input keyevent`` and returns None.
        """
        _validate_display_id(display_id)
        if display_id:
            if isinstance(v, int):
                return self._display_rpc("pressKeyCode", v, 0, display_id)
            return self._display_rpc("pressKey", str(v).lower(), display_id)
        self.shell("input keyevent " + str(v).upper())
        return None

    def send_action(self, code: Union[str, int] = None, display_id: int = 0):
        """Perform the focused editor's IME action.

        On display 0 this keeps the legacy AdbKeyboard broadcast and accepts
        explicit action codes. On a secondary display only the default action
        (``None`` or ``0``) is supported: it is injected as a directed editor
        key at that display's focused app, so the global input method is not
        switched and the main display's keyboard stays untouched. Key injection
        cannot carry an arbitrary EditorInfo action code, so non-zero codes are
        rejected instead of silently running the field's default action.

        Args:
            code (str or int): input method editor action, e.g. "search" or 3
                (only ``None``/``0`` on a secondary display)
            display_id (int): target display
        """
        _validate_display_id(display_id)
        if not display_id:
            return InputMethodMixIn.send_action(self, code)
        if code not in (None, 0, "") or isinstance(code, bool):
            raise ValueError(
                "send_action on a secondary display only supports the default "
                f"editor action (0), got {code!r}")
        return self._display_rpc("sendAction", 0, display_id)

    def send_text(self, text: str, display_id: int = 0) -> bool:
        """Type text with key events instead of an IME.

        Unlike ``send_keys`` this neither focuses an EditText nor starts an IME
        session, so a virtual display does not open the keyboard on the main
        display. Only characters representable by the virtual keyboard
        (ASCII/Latin, no Chinese) can be sent.

        A secondary display needs Android 13 (API 33) or newer: the key events
        can only be directed when the uid of that display's focused app is
        known. The installed u2.apk must provide the ``sendText`` RPC, otherwise
        this raises ``RPCUnknownError``.

        Args:
            text: text to type
            display_id (int): target display

        Returns:
            True when every character was injected. False means the text
            cannot be represented, or the target was unavailable before the
            first character. A rejection partway through can have typed a
            prefix already; clear the field before retrying the whole text.
        """
        _validate_display_id(display_id)
        return self._display_rpc("sendText", text, display_id)

    def ime_window(self, display_id: int = 0) -> Optional[Dict[str, int]]:
        """Bounds of the input method window on a display.

        A virtual display usually has no IME window: Android puts the keyboard
        on the default display even when an EditText on the virtual display has
        focus. Use this to check whether reading the UI would include the
        keyboard, or whether ``ime_window(0)`` is covering the physical screen.

        Args:
            display_id (int): target display

        Returns:
            ``{"left": .., "top": .., "right": .., "bottom": .., "width": ..,
            "height": ..}`` or None when the display has no IME window.
        """
        _validate_display_id(display_id)
        bounds = self._display_rpc("getImeWindow", display_id)
        if not bounds:
            return None
        left, top, right, bottom = bounds
        return {
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "width": right - left,
            "height": bottom - top,
        }

    def set_display_ime_policy(self, display_id: int, policy: int) -> bool:
        """Set where the input method may appear on a display.

        A virtual display cannot host the system IME: when its ``EditText``
        gets focus the keyboard opens on the physical display and the global
        IME client rebinds there, stealing input focus from the main screen.
        Policy ``DISPLAY_IME_POLICY_HIDE`` refuses the IME on the display, so
        the keyboard never appears and the main screen keeps its input focus.
        Text still goes in: ``send_keys`` types ASCII with directed key events
        and falls back to ACTION_SET_TEXT (without clicking/focusing the field)
        for non-ASCII text, so no keyboard is requested.

        Args:
            display_id (int): target display; display 0 is rejected because
                the platform fixes its policy
            policy (int): ``DISPLAY_IME_POLICY_LOCAL``, ``FALLBACK_DISPLAY``
                or ``DISPLAY_IME_POLICY_HIDE``

        Returns:
            True only when the platform reports the requested policy after the
            write. False means it was refused (Android 11 has no hide policy,
            some ROMs ignore the call): keep checking ``ime_window(0)`` before
            assuming the keyboard is gone.

        Note:
            The IME policy is not focus isolation. When the display lacks the
            ``TRUSTED | OWN_FOCUS | STEAL_TOP_FOCUS_DISABLED`` flags (Android
            14+) this emits a ``UserWarning``: starting an app there can still
            steal input focus from the main screen.
        """
        _validate_display_id(display_id)
        result = self._display_rpc("setDisplayImePolicy", display_id, policy)
        if result and display_id:
            self._warn_if_display_not_focus_isolated(display_id)
        return result

    def _warn_if_display_not_focus_isolated(self, display_id: int):
        try:
            flags = self.get_display_flags(display_id)
        except RPCUnknownError:
            # An older apk that has the IME policy but not getDisplayFlags:
            # keep the policy call working instead of turning the probe into
            # an error.
            return
        if flags < 0:
            return
        missing = _missing_display_focus_flags(flags)
        if not missing:
            return
        warnings.warn(
            f"display {display_id} is not focus-isolated: Display flags "
            f"0x{flags:x} lack {', '.join(missing)}. The IME policy keeps the "
            "keyboard off the main screen, but the display can still steal "
            "input focus from the main screen when its app starts; recreate it "
            "with TRUSTED | OWN_FOCUS | STEAL_TOP_FOCUS_DISABLED (Android 14+).",
            UserWarning, stacklevel=3)

    def get_display_flags(self, display_id: int = 0) -> int:
        """Read the raw ``Display.getFlags()`` bitmask of a display.

        Args:
            display_id (int): target display

        Returns:
            The platform display flags, or -1 when the display is unknown or
            ``Display.getFlags()`` is not available. Compare against
            ``DISPLAY_FLAG_TRUSTED``, ``DISPLAY_FLAG_OWN_FOCUS`` and
            ``DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED``. Requires a u2.apk with
            the ``getDisplayFlags`` RPC (older apks raise ``RPCUnknownError``).
        """
        _validate_display_id(display_id)
        return self._display_rpc("getDisplayFlags", display_id)

    def is_display_focus_isolated(self, display_id: int = 0) -> bool:
        """Whether a display has the flags that keep it from stealing focus.

        A virtual display is focus-isolated only when it is ``TRUSTED``, has
        ``OWN_FOCUS`` and ``STEAL_TOP_FOCUS_DISABLED`` (all Android 14+).
        Displays created by ``create_virtual_display`` include those flags by
        default; this checks any display's read-back flags. Returns False when
        the flags cannot be read.
        """
        _validate_display_id(display_id)
        flags = self.get_display_flags(display_id)
        return flags >= 0 and not _missing_display_focus_flags(flags)

    def get_display_ime_policy(self, display_id: int = 0) -> int:
        """Read the IME policy of a display.

        Args:
            display_id (int): target display

        Returns:
            ``DISPLAY_IME_POLICY_LOCAL``, ``FALLBACK_DISPLAY`` or
            ``DISPLAY_IME_POLICY_HIDE``, or -1 when the platform has no
            readable policy (Android 10 and older, hidden API removed).
        """
        _validate_display_id(display_id)
        return self._display_rpc("getDisplayImePolicy", display_id)

    def create_virtual_display(
        self,
        name: str = "u2",
        width: Optional[int] = None,
        height: Optional[int] = None,
        dpi: int = 0,
        flags: Optional[int] = None,
        destroy_content: bool = True,
        system_decorations: bool = False,
        ime_policy: Optional[int] = DISPLAY_IME_POLICY_LOCAL,
    ) -> int:
        """Create a virtual display and return its display id.

        The display is created on the device side server with a surface that
        keeps it awake, so apps can be started on it with ``app_start(...,
        display_id=id)`` or ``d.display(id).app_start(...)``. The caller
        controls the platform's ``DisplayManager.VIRTUAL_DISPLAY_FLAG_*`` bits
        through ``flags``; use ``VIRTUAL_DISPLAY_FLAG_TRUSTED |
        VIRTUAL_DISPLAY_FLAG_OWN_FOCUS |
        VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED`` (Android 14+) so
        focusing an EditText on this display neither steals the main screen's
        input focus nor dismisses its IME.

        Args:
            name (str): virtual display name shown by ``dumpsys display``
            width (int): width in pixels; None uses the main display width
            height (int): height in pixels; None uses the main display height
            dpi (int): density in dpi; 0 auto-scales from the main display,
                matching the larger dimension of the requested display
            flags (int): raw ``VIRTUAL_DISPLAY_FLAG_*`` bitmask; None uses
                the focus-isolated default set
            destroy_content (bool): True adds
                ``VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL`` so apps on
                the display are destroyed when it is released; False keeps
                them alive and moves them to the main display
            system_decorations (bool): True adds
                ``VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS`` so
                system bars and the IME can appear on the display (requires
                ``VIRTUAL_DISPLAY_FLAG_TRUSTED``)
            ime_policy (int): IME policy applied after creation via
                ``set_display_ime_policy`` (``DISPLAY_IME_POLICY_LOCAL``,
                ``DISPLAY_IME_POLICY_FALLBACK_DISPLAY`` or
                ``DISPLAY_IME_POLICY_HIDE``); None leaves the platform default

        Returns:
            int: the new display id

        Raises:
            RPCUnknownError: the installed u2.apk does not support
                ``createVirtualDisplay`` (upgrade with
                ``python -m uiautomator2 init``)
            RuntimeError: the server refused the configuration, the platform
                denied the request (for example a missing permission for
                trusted displays) or the IME policy could not be applied; the
                display is released again before returning the error

        Note:
            When the created display's flags are read back without
            ``TRUSTED | OWN_FOCUS | STEAL_TOP_FOCUS_DISABLED`` (Android 14+)
            this emits a ``UserWarning``, like ``set_display_ime_policy``.
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"name must be a non-empty string, got {name!r}")
        if width is None or height is None:
            main_width, main_height = self.window_size()
            if width is None:
                width = main_width
            if height is None:
                height = main_height
        _validate_positive_int(width, "width")
        _validate_positive_int(height, "height")
        _validate_non_negative_int(dpi, "dpi")
        if flags is None:
            flags = _DEFAULT_VIRTUAL_DISPLAY_FLAGS
        else:
            _validate_non_negative_int(flags, "flags")
        if not isinstance(destroy_content, bool):
            raise ValueError(f"destroy_content must be a bool, got {destroy_content!r}")
        if not isinstance(system_decorations, bool):
            raise ValueError(
                f"system_decorations must be a bool, got {system_decorations!r}")
        if ime_policy is None:
            policy = -1
        else:
            if (isinstance(ime_policy, bool) or not isinstance(ime_policy, int)
                    or ime_policy not in (DISPLAY_IME_POLICY_LOCAL,
                                          DISPLAY_IME_POLICY_FALLBACK_DISPLAY,
                                          DISPLAY_IME_POLICY_HIDE)):
                raise ValueError(
                    "ime_policy must be DISPLAY_IME_POLICY_LOCAL, "
                    "DISPLAY_IME_POLICY_FALLBACK_DISPLAY, DISPLAY_IME_POLICY_HIDE "
                    f"or None, got {ime_policy!r}")
            policy = ime_policy
        display_id = self._display_rpc(
            "createVirtualDisplay", name, width, height, dpi, flags,
            destroy_content, system_decorations, policy)
        if isinstance(display_id, bool) or not isinstance(display_id, int) or display_id < 0:
            raise RuntimeError(
                f"create_virtual_display failed for {name!r} "
                f"({width}x{height}@{dpi}, flags=0x{flags:x}); check the u2 server log")
        self._warn_if_display_not_focus_isolated(display_id)
        return display_id

    def resize_virtual_display(self, display_id: int, width: int, height: int, dpi: int = 0) -> bool:
        """Resize a virtual display created by ``create_virtual_display``.

        Args:
            display_id (int): display id returned by ``create_virtual_display``
            width (int): new width in pixels
            height (int): new height in pixels
            dpi (int): new density in dpi; 0 auto-scales from the main display

        Returns:
            True when the server resized the display; False when the display
            is unknown or the platform rejected the size.
        """
        _validate_display_id(display_id)
        _validate_positive_int(width, "width")
        _validate_positive_int(height, "height")
        _validate_non_negative_int(dpi, "dpi")
        return self._display_rpc("resizeVirtualDisplay", display_id, width, height, dpi)

    def set_virtual_display_rotation(self, display_id: int, rotation: int) -> bool:
        """Set the rotation of a virtual display.

        Args:
            display_id (int): display id returned by ``create_virtual_display``
            rotation (int): ``Surface.ROTATION_*`` value 0, 1, 2 or 3
                (0, 90, 180 or 270 degrees)

        Returns:
            True when the rotation was applied. False means the display is
            unknown or the platform has no ``VirtualDisplay.setRotation``
            (public on Android 16 / API 36+).
        """
        _validate_display_id(display_id)
        if (isinstance(rotation, bool) or not isinstance(rotation, int)
                or rotation not in (0, 1, 2, 3)):
            raise ValueError(
                "rotation must be one of 0, 1, 2, 3 (Surface.ROTATION_*), "
                f"got {rotation!r}")
        return self._display_rpc("setVirtualDisplayRotation", display_id, rotation)

    def release_virtual_display(self, display_id: int) -> bool:
        """Release a virtual display created by ``create_virtual_display``.

        ``destroy_content`` on creation decides whether running apps are
        destroyed or moved to the main display.
        """
        _validate_display_id(display_id)
        released = self._display_rpc("releaseVirtualDisplay", display_id)
        if released:
            self._touch_positions.pop(display_id, None)
            self._touch_rejected.discard(display_id)
        return released

    def _display_rpc(self, method: str, *params):
        """Call a multi-display RPC with the usual old-apk hint."""
        try:
            return getattr(self.jsonrpc, method)(*params)
        except RPCUnknownError as e:
            if "-32601" not in str(e) and "Method not found" not in str(e):
                raise
            raise RPCUnknownError(
                f"{method} is not supported by the installed u2.apk; "
                "upgrade it with `python -m uiautomator2 init`") from e


    @cached_property
    def serial(self) -> str:
        """
        If connected with USB, here should return self._serial
        When this situation happens

            d = u2.connect_usb("10.0.0.1:5555")
            d.serial # should be "10.0.0.1:5555"
            d.shell(['getprop', 'ro.serialno']).output.strip() # should uniq str like ffee123ca

        This logic should not change, because it used in tmq-service
        and if you break it, some people will not happy
        """
        if self._serial:
            return self._serial
        return self.shell(['getprop', 'ro.serialno']).output.strip()
    
    def __call__(self, selector: Optional[Selector] = None, **kwargs) -> 'UiObject':
        return UiObject(self, Selector(selector, **kwargs))


# dumpsys activity activities prints one "Display #N" section per display and
# one "* Task{...}" block per task. The header is the only reliable marker:
# nested task fragments and activities are indented differently across versions.
_DISPLAY_SECTION_RE = re.compile(r'(?m)^Display #(?P<id>\d+) \(activities from top to bottom\):')
_TASK_BLOCK_RE = re.compile(r'(?m)^[ \t]*\*?[ \t]*(?:Root)?Task\{')
# Android 13+ uses "topResumedActivity=", older versions "mResumedActivity:".
_RESUMED_ACTIVITY_RE = re.compile(
    r'(?<!\w)(?:topResumedActivity=|mResumedActivity:|ResumedActivity:)[ \t]*'
    r'ActivityRecord\{[ \t]*(?P<record>[0-9a-f]+)[ \t]+(?:u-?\d+[ \t]+)?'
    r'(?P<package>[^\s/]+)/(?P<activity>[^\s}]+)')
_HISTORY_ENTRY_RE = re.compile(
    r'(?m)^[ \t]*(?:\*[ \t]*)?Hist[ \t]+#\d+:[ \t]*ActivityRecord\{[ \t]*([0-9a-f]+)\b')
_PROCESS_RECORD_RE = re.compile(
    r'(?m)(?:(?P<app>app=)|^[ \t]*)ProcessRecord\{[ \t]*[0-9a-f]+[ \t]+(?P<pid>\d+):(?P<process>[^\s/]+)')
# `dumpsys window displays` prints one section per display, each with focus
# lines. Android 15+ no longer prints them in `dumpsys window windows`.
_WINDOW_DISPLAY_SECTION_RE = re.compile(
    r'(?m)^[ \t]*Display: mDisplayId=(?P<id>\d+)[^\n]*')
_WINDOW_FOCUS_RE = re.compile(
    r'(?m)^[ \t]*mCurrentFocus=Window\{[ \t]*[0-9a-f]+[ \t]+(?:u-?\d+[ \t]+)?'
    r'(?P<package>[^\s/}]+)/(?P<activity>[^\s}]+)\}')
_FOCUSED_APP_RE = re.compile(
    r'(?m)^[ \t]*mFocusedApp=[^\n]*?ActivityRecord\{[ \t]*[0-9a-f]+[ \t]+'
    r'(?:u-?\d+[ \t]+)?(?P<package>[^\s/}]+)/(?P<activity>[^\s}]+)')


def _parse_resumed_activity(text: str) -> Optional[Dict[str, Any]]:
    m = _RESUMED_ACTIVITY_RE.search(text)
    if not m:
        return None
    info = {
        'package': m.group('package'),
        'activity': m.group('activity'),
        'pid': 0,
    }
    # Several activities of the same package can run in different processes.
    # Splitting at Hist gives alternating ActivityRecord IDs and entry bodies.
    history = _HISTORY_ENTRY_RE.split(text)[1:]
    if history:
        entries = zip(history[::2], history[1::2])
        text = next((entry for record, entry in entries if record == m.group('record')), '')
    for process in _PROCESS_RECORD_RE.finditer(text):
        # Only a matching Hist entry identifies a bare ProcessRecord as the app.
        if not history and not process.group('app'):
            continue
        process_name = process.group('process')
        if process_name == info['package'] or process_name.startswith(info['package'] + ':'):
            info['pid'] = int(process.group('pid'))
            break
    return info


def _parse_foreground_app(output: str) -> Optional[Dict[str, Any]]:
    """Return the app of the visible task from `dumpsys activity activities` output.

    Window focus is not used on purpose: a floating window or a system dialog can
    hold focus while the user's app is still the one on screen. Only tasks that
    Android reports as visible are considered, and the primary display is
    preferred so a task on a secondary display cannot win.
    """
    matches = list(_DISPLAY_SECTION_RE.finditer(output))
    sections = []
    for index, m in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(output)
        sections.append((int(m.group('id')), output[m.end():end]))
    if sections:
        # Sections are printed from top to bottom, so take Display #0 if present.
        section = next((text for display_id, text in sections if display_id == 0), sections[0][1])
    else:
        section = output

    parts = _TASK_BLOCK_RE.split(section)
    blocks = parts[1:]
    if blocks:
        # Only the task header carries the task's own visibility. Activity
        # records further down the block may also print "visible=false" (for a
        # paused activity in the same task), which must not hide the whole task.
        headers = [block.split('\n', 1)[0] for block in blocks]
        has_visibility = any('visible=' in header for header in headers)
        candidates = [block for block, header in zip(blocks, headers) if not re.search(r'\bvisible=false\b', header)]
        if has_visibility:
            if not candidates:
                # Everything is hidden (screen off, keyguard): don't guess from
                # stale resumed lines, let the adbutils fallback answer or raise.
                return None
            for block in candidates:
                info = _parse_resumed_activity(block)
                if info:
                    return info
            # Android 13/14 prints the top-level resumed activity before the
            # task blocks. Keep that preamble and the visible blocks, but drop
            # hidden tasks so their stale activity cannot win.
            return _parse_resumed_activity(parts[0] + ''.join(candidates))

        # Older dumps have no visibility flag and only one task block.
        info = _parse_resumed_activity(blocks[0])
        if info:
            return info

    # Very old dumps put the resumed activity after the stacks. Use the first
    # one, not the last ACTIVITY like `dumpsys activity top` does.
    return _parse_resumed_activity(output)


def _parse_window_focus(output: str) -> Optional[Dict[str, Any]]:
    """Return the focused app from `dumpsys window displays` output.

    Prefer the primary display's section, and fall back from mCurrentFocus to
    mFocusedApp when a system window such as the notification shade holds focus.
    """
    matches = list(_WINDOW_DISPLAY_SECTION_RE.finditer(output))
    sections = []
    for index, m in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(output)
        sections.append((int(m.group('id')), output[m.end():end]))
    if sections:
        section = next((text for display_id, text in sections if display_id == 0), sections[0][1])
    else:
        section = output

    for regex in (_WINDOW_FOCUS_RE, _FOCUSED_APP_RE):
        m = regex.search(section)
        if m:
            return {
                'package': m.group('package'),
                'activity': m.group('activity'),
                'pid': 0,
            }
    return None


class _AppMixIn(AbstractShell):
    _device_server_port: int  # must be provided by BasicUiautomatorServer in the MRO

    def session(self, package_name: str, attach: bool = False) -> "Session":
        """
        launch app and keep watching the app's state

        Args:
            package_name: package name
            attach: attach to existing session or not

        Returns:
            Session
        """
        self.app_start(package_name, stop=not attach)
        return Session(self.adb_device, package_name, port=self._device_server_port)

    def _compat_shell_ps(self) -> str:
        """
        Compatible with some devices that does not support `ps` command
        """
        output = self.shell("ps -A").output
        if len(output.strip().splitlines()) <= 1:
            output = self.shell("ps").output
        return output.strip().replace("\r\n", "\n")
        
    def _pidof_app(self, package_name) -> Optional[int]:
        """
        Return pid of package name
        """
        output = self._compat_shell_ps()
        lines = output.splitlines()
        for line in lines:
            # line example: u0_a1    1318  123   1010000 27580 SyS_epoll_ 0000000000 S com.github.uiautomator
            fields = line.strip().split()
            if len(fields) < 9:
                continue
            if fields[-1] == package_name:
                return int(fields[1])

    def app_current(self):
        """
        Returns:
            dict(package, activity, pid?)

        Raises:
            DeviceError

        For developer:
            Function reset_uiautomator need this function, so can't use jsonrpc here.
        """
        # adbutils looks at window focus first, which floating windows, dialogs
        # and secondary displays can steal, and falls back to `dumpsys activity
        # top` where the last ACTIVITY is often a background app. Prefer the
        # activity manager's visible task instead.
        output = self.shell(['dumpsys', 'activity', 'activities']).output
        info = _parse_foreground_app(output)
        if info:
            return info

        # adbutils reads `dumpsys window windows`, whose focus lines were
        # removed on Android 15. Read the display contents section directly
        # before falling back to adbutils for devices with unusual output.
        output = self.shell(['dumpsys', 'window', 'displays']).output
        info = _parse_window_focus(output)
        if info:
            return info

        info = self.adb_device.app_current()
        if info:
            return dataclasses.asdict(info)
        raise DeviceError("Couldn't get focused app")

    def app_install(self, data: str):
        """
        Install app

        Args:
            data: can be file path or url or file object
        """
        self.adb_device.install(data)

    def wait_activity(self, activity, timeout=10) -> bool:
        """ wait activity
        Args:
            activity (str): name of activity
            timeout (float): max wait time

        Returns:
            bool of activity
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            current_activity = self.app_current().get('activity')
            if activity == current_activity:
                return True
            time.sleep(.5)
        return False

    def app_start(self, package_name: str, activity: Optional[str] = None, wait: bool = False, stop: bool = False, use_monkey: bool = False, display_id: Optional[int] = None):
        """ Launch application
        Args:
            package_name (str): package name
            activity (str): app activity; resolves the launcher activity when omitted
            stop (bool): stop the package first with app_stop(); that is package-wide
            use_monkey (bool): force monkey launch; ignored for a non-None
                display_id because monkey cannot target a display
            wait (bool): wait until app started. default False
            display_id (int): start the activity on this display (am start --display)
        """
        if display_id is not None:
            _validate_display_id(display_id)
        if stop:
            self.app_stop(package_name)

        if not activity and not use_monkey:
            result = self.shell([
                'cmd', 'package', 'resolve-activity', '--brief',
                '-a', 'android.intent.action.MAIN',
                '-c', 'android.intent.category.LAUNCHER', package_name
            ])
            lines = result.output.strip().splitlines()
            if result.exit_code == 0 and lines:
                package, separator, resolved_activity = lines[-1].strip().partition('/')
                if separator and package == package_name and resolved_activity:
                    activity = resolved_activity

        if (use_monkey or not activity) and display_id is None:
            self.shell([
                'monkey', '-p', package_name, '-c',
                'android.intent.category.LAUNCHER', '1'
            ])
            if wait:
                self.app_wait(package_name)
            return

        if not activity:
            # Only reachable when display_id is set. monkey has no display
            # option, so resolve the launcher intent through am instead of
            # silently launching on the default screen.
            self.shell([
                'am', 'start', '-a', 'android.intent.action.MAIN', '-c',
                'android.intent.category.LAUNCHER', '--display',
                str(display_id), package_name,
            ])
            if wait:
                self.app_wait(package_name)
            return

        # -D: enable debugging
        # -W: wait for launch to complete
        # -S: force stop the target app before starting the activity
        # --user <USER_ID> | current: Specify which user to run as; if not
        #    specified then run as the current user.
        # -e <EXTRA_KEY> <EXTRA_STRING_VALUE>
        # --ei <EXTRA_KEY> <EXTRA_INT_VALUE>
        # --ez <EXTRA_KEY> <EXTRA_BOOLEAN_VALUE>
        args = [
            'am', 'start', '-a', 'android.intent.action.MAIN', '-c',
            'android.intent.category.LAUNCHER',
        ]
        if display_id is not None:
            args += ['--display', str(display_id)]
        args += ['-n', f'{package_name}/{activity}']
        self.shell(args)

        if wait:
            self.app_wait(package_name)

    def app_wait(self,
                 package_name: str,
                 timeout: float = 20.0,
                 front=False) -> int:
        """ Wait until app launched
        Args:
            package_name (str): package name
            timeout (float): maximum wait time
            front (bool): wait until app is current app

        Returns:
            pid (int) 0 if launch failed
        """
        pid = None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if front:
                if self.app_current()['package'] == package_name:
                    pid = self._pidof_app(package_name)
            else:
                if package_name in self.app_list_running():
                    pid = self._pidof_app(package_name)
            if pid:
                return pid
            time.sleep(1)

        return pid or 0

    def app_list(self, filter: str = None) -> List[str]:
        """
        List installed app package names

        Args:
            filter: [-f] [-d] [-e] [-s] [-3] [-i] [-u] [--user USER_ID] [FILTER]
        
        Returns:
            list of apps by filter
        """
        output, _ = self.shell(['pm', 'list', 'packages', filter])
        packages = re.findall(r'package:([^\s]+)', output)
        return list(packages)

    def app_list_running(self) -> List[str]:
        """
        Returns:
            list of running apps
        """
        output, _ = self.shell('pm list packages')
        packages = re.findall(r'package:([^\s]+)', output)
        ps_output = self._compat_shell_ps()
        process_names = re.findall(r'(\S+)$', ps_output, re.M)
        return list(set(packages).intersection(process_names))

    def app_stop(self, package_name: str):
        """ Stop one application """
        self.adb_device.app_stop(package_name)

    def app_stop_all(self, excludes=[]):
        """ Stop all third party applications
        Args:
            excludes (list): apps that do not want to kill

        Returns:
            a list of killed apps
        """
        our_apps = ['com.github.uiautomator', 'com.github.uiautomator.test', 'com.github.uiautomator2']
        kill_pkgs = set(self.app_list_running()).difference(our_apps +
                                                            excludes)
        for pkg_name in kill_pkgs:
            self.app_stop(pkg_name)
        return list(kill_pkgs)

    def app_clear(self, package_name: str):
        """ Stop and clear app data: pm clear """
        self.adb_device.app_clear(package_name)

    def app_uninstall(self, package_name: str) -> bool:
        """ Uninstall an app 

        Returns:
            bool: success
        """
        ret = self.shell(["pm", "uninstall", package_name])
        return ret.exit_code == 0

    def app_uninstall_all(self, excludes=[], verbose=False):
        """ Uninstall all apps """
        our_apps = ['com.github.uiautomator', 'com.github.uiautomator.test', 'com.github.uiautomator2']
        output, _ = self.shell(['pm', 'list', 'packages', '-3'])
        pkgs = re.findall(r'package:([^\s]+)', output)
        pkgs = set(pkgs).difference(our_apps + excludes)
        pkgs = list(pkgs)
        for pkg_name in pkgs:
            if verbose:
                print("uninstalling", pkg_name, " ", end="", flush=True)
            ok = self.app_uninstall(pkg_name)
            if verbose:
                print("OK" if ok else "FAIL")

        return pkgs

    def app_info(self, package_name: str) -> Dict[str, Any]:
        """
        Get app info

        Args:
            package_name (str): package name

        Return example:
            {
                "versionName": "1.1.7",
                "versionCode": 1001007
            }

        Raises:
            AppNotFoundError
        """
        info = self.adb_device.app_info(package_name)
        if not info:
            raise AppNotFoundError("App not installed", package_name)
        return {
            "versionName": info.version_name,
            "versionCode": info.version_code,
        }

    def app_auto_grant_permissions(self, package_name: str):
        """ auto grant permissions

        Args:
            package_name (str): package name
        
        Help of "adb shell pm":
            grant [--user USER_ID] PACKAGE PERMISSION
            revoke [--user USER_ID] PACKAGE PERMISSION
                These commands either grant or revoke permissions to apps.  The permissions
                must be declared as used in the app's manifest, be runtime permissions
                (protection level dangerous), and the app targeting SDK greater than Lollipop MR1 (API level 22).
        
        Help of "Android official pm" see <https://developer.android.com/tools/adb#pm>
            Grant a permission to an app. On devices running Android 6.0 (API level 23) and higher,
              the permission can be any permission declared in the app manifest.
            On devices running Android 5.1 (API level 22) and lower,
              must be an optional permission defined by the app.
        """
        sdk_version_output = self.shell(['getprop', 'ro.build.version.sdk']).output.strip()
        sdk_version = int(sdk_version_output) if sdk_version_output.isdigit() else None
        if sdk_version is None:
            logger.warning("can't get sdk version")
            return
        if sdk_version < 23:
            # TODO: support android 5.1 (API 22) and lower
            logger.warning("auto grant permissions only support android 6.0+ (API 23+)")
            return
        
        dumpsys_package_output = self.shell(['dumpsys', 'package',  package_name]).output
        target_sdk_match = re.search(r'targetSdk=(\d+)', dumpsys_package_output)
        if not target_sdk_match:
            logger.warning("can't get targetSdk from dumpsys package")
            return
        target_sdk = int(target_sdk_match.group(1))
        if target_sdk < 22:
            logger.warning("auto grant permissions only support app targetSdk >= 22")
            return
            
        # Match the whole name at the start of the line: some runtime permissions, such as
        # com.android.voicemail.permission.ADD_VOICEMAIL, do not start with "android."
        permissions = re.findall(r'^\s*(\S+\.permission\.\w+): granted=false', dumpsys_package_output, re.M)
        for permission in permissions:
            ret = self.shell(['pm', 'grant', package_name, permission])
            # pm rejects names that are not runtime permissions declared by the app, so only
            # report a grant that actually succeeded.
            if ret.exit_code != 0:
                logger.warning(f'fail to auto grant permission {permission} '
                               f'(exit code {ret.exit_code}, output: {ret.output.strip()!r})')
                continue
            logger.info(f'auto grant permission {permission}')


class _DeprecatedMixIn: # pragma: no cover
    @property
    def wait_timeout(self):  # wait element timeout
        return self.settings['wait_timeout']

    @wait_timeout.setter
    def wait_timeout(self, v: Union[int, float]):
        self.settings['wait_timeout'] = v

    @property
    def click_post_delay(self):
        """ Deprecated or not deprecated, this is a question """
        return self.settings['post_delay']

    @click_post_delay.setter
    def click_post_delay(self, v: Union[int, float]):
        self.settings['post_delay'] = v

    def unlock(self):
        """ unlock screen with swipe from left-bottom to right-top """
        if not self.info['screenOn']:
            # WAKEUP might be stuck
            self.shell("input keyevent POWER")
            self.swipe(0.1, 0.9, 0.9, 0.1)

    def show_float_window(self, show=True):
        """ 显示悬浮窗，提高uiautomator运行的稳定性 """
        print("show_float_window is deprecated, this is not needed anymore")
    
    @deprecated(reason="u2.apk no longer supports showing a toast")
    def make_toast(self, text, duration=1.0):
        """ Not supported anymore: u2.apk no longer provides the makeToast RPC.

        Raises:
            NotImplementedError: always
        """
        raise NotImplementedError(_TOAST_SHOW_UNSUPPORTED)
    
    @property
    def toast(self):
        obj = self

        class Toast(object):
            def get_message(self,
                            wait_timeout=10,
                            cache_timeout=10,
                            default=None):
                """
                Args:
                    wait_timeout: seconds of max wait time if toast now show right now
                    cache_timeout: deprecated
                    default: default message to return when no toast show up

                Returns:
                    None or toast message
                """
                deadline = time.time() + wait_timeout
                while 1:
                    message = obj.jsonrpc.getLastToast()
                    if message:
                        return message
                    if time.time() > deadline:
                        return default
                    time.sleep(.5)

            def reset(self):
                return obj.jsonrpc.clearLastToast()

            def show(self, text, duration=1.0):
                """ Not supported anymore: u2.apk no longer provides the makeToast RPC.

                Raises:
                    NotImplementedError: always
                """
                raise NotImplementedError(_TOAST_SHOW_UNSUPPORTED)

        return Toast()
    
    def set_orientation(self, value: str):
        '''setter of orientation property.'''
        self.orientation = value


class _PluginMixIn:
    def watch_context(self, autostart: bool = True, builtin: bool = False) -> WatchContext:
        wc = WatchContext(self, builtin=builtin)
        if autostart:
            wc.start()
        return wc

    @cached_property
    def watcher(self) -> Watcher:
        return Watcher(self)

    @cached_property
    def xpath(self) -> xpath.XPathEntry:
        return xpath.XPathEntry(self)

    @cached_property
    def image(self):
        from uiautomator2 import image as _image
        return _image.ImageX(self)

    @cached_property
    def screenrecord(self):
        from uiautomator2 import screenrecord as _sr
        return _sr.Screenrecord(self)

    @cached_property
    def swipe_ext(self) -> SwipeExt:
        return SwipeExt(self)


class Device(_Device, _AppMixIn, _PluginMixIn, InputMethodMixIn, _DeprecatedMixIn):
    """ Device object """

    def clear_text(self, display_id: int = 0):
        """ clear input text """
        _validate_display_id(display_id)
        if display_id:
            return _Device.clear_text(self, display_id=display_id)
        if self.is_input_ime_installed():
            InputMethodMixIn.clear_text(self)
        else:
            _Device.clear_text(self)
    
    def send_keys(self, text: str, clear: bool = False, display_id: int = 0):
        """
        send text to focused input area
        
        Args:
            text: input text
            clear: clear text before input
            display_id (int): target display. Secondary displays bypass the
                global IME: ASCII goes to a focused node as directed key
                events, non-ASCII or an unfocused fallback uses ACTION_SET_TEXT
                without clicking the field.
        """
        _validate_display_id(display_id)
        if clear:
            self.clear_text(display_id=display_id)
        if display_id:
            return _Device.send_keys(self, text, display_id=display_id)
        if self.is_input_ime_installed():
            InputMethodMixIn.send_keys(self, text)
            return
        try:
            _Device.send_keys(self, text)            
        except:
            # 安装输入法后继续输入
            InputMethodMixIn.send_keys(self, text)


class DisplayProxy:
    """A ``Device`` handle whose defaults target one display.

    It shares the connection, settings and watcher of the wrapped device. Use
    ``d.display(5)`` instead of passing ``display_id=5`` everywhere.
    """

    def __init__(self, device: Device, display_id: int):
        _validate_display_id(display_id)
        object.__setattr__(self, "_device", device)
        object.__setattr__(self, "display_id", display_id)

    def __getattr__(self, name):
        if name == "_device":
            raise AttributeError(name)
        return getattr(self._device, name)

    def __setattr__(self, name, value):
        # Writes such as ``screen.wait_timeout = 5`` must reach the wrapped
        # device, otherwise only the short-lived proxy changes.
        if name in ("_device", "display_id") or name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._device, name, value)

    def __call__(self, **kwargs) -> UiObject:
        # Display 0 is the server default: leave the selector payload alone so
        # an older u2.apk keeps working and existing RPCs stay byte-identical.
        if self.display_id:
            kwargs.setdefault("displayId", self.display_id)
        return UiObject(self, Selector(**kwargs))

    def display(self, display_id: int) -> "DisplayProxy":
        return DisplayProxy(self._device, display_id)

    def exists(self, **kwargs):
        return self(**kwargs).exists

    def pos_rel2abs(self, x, y, display_id: Optional[int] = None):
        return self._device.pos_rel2abs(
            x, y, self.display_id if display_id is None else display_id)

    def window_size(self):
        return self._device.window_size(self.display_id)

    def displays(self):
        return self._device.displays()

    def screenshot(self, filename: Optional[str] = None, format="pillow",
                   display_id: Optional[int] = None, quality: Optional[int] = 80):
        if display_id is None:
            display_id = self.display_id
        return self._device.screenshot(filename, format=format,
                                       display_id=display_id, quality=quality)

    def dump_hierarchy(self, compressed=False, pretty=False,
                       max_depth: Optional[int] = None,
                       root_in_active: Optional[bool] = None,
                       display_id: Optional[int] = None) -> str:
        if display_id is None:
            display_id = self.display_id
        return self._device.dump_hierarchy(compressed, pretty=pretty,
                                           max_depth=max_depth,
                                           root_in_active=root_in_active,
                                           display_id=display_id)

    def click(self, x, y, display_id: Optional[int] = None):
        target = self.display_id if display_id is None else display_id
        return self._device.click(x, y, display_id=target)

    def double_click(self, x, y, duration=0.1,
                     display_id: Optional[int] = None):
        target = self.display_id if display_id is None else display_id
        return self._device.double_click(x, y, duration,
                                         display_id=target)

    def long_click(self, x, y, duration: float = .5,
                   display_id: Optional[int] = None, use_swipe: bool = False):
        target = self.display_id if display_id is None else display_id
        return self._device.long_click(x, y, duration,
                                       display_id=target, use_swipe=use_swipe)

    def swipe(self, fx, fy, tx, ty, duration: Optional[float] = None,
              steps: Optional[int] = None, display_id: Optional[int] = None):
        target = self.display_id if display_id is None else display_id
        return self._device.swipe(fx, fy, tx, ty, duration=duration, steps=steps,
                                  display_id=target)

    def swipe_points(self, points, duration: float = 0.5,
                     display_id: Optional[int] = None):
        target = self.display_id if display_id is None else display_id
        return self._device.swipe_points(points, duration=duration,
                                         display_id=target)

    def drag(self, sx, sy, ex, ey, duration=0.5,
             display_id: Optional[int] = None):
        target = self.display_id if display_id is None else display_id
        return self._device.drag(sx, sy, ex, ey, duration=duration,
                                 display_id=target)

    @property
    def touch(self):
        """Inject touch events on this display, see ``Device.touch``."""
        touch = self._device.touch
        display_id = self.display_id
        rejected = self._device._touch_rejected

        class _Touch:
            @property
            def ok(self):
                return display_id not in rejected

            def down(self, x, y):
                touch.down(x, y, display_id=display_id)
                return self

            def move(self, x, y, *, steps: int = 1,
                     interval: float = _TOUCH_MOVE_INTERVAL):
                """Move on this display with Device.touch.move pacing."""
                touch.move(x, y, display_id=display_id,
                           steps=steps, interval=interval)
                return self

            def up(self, x, y):
                touch.up(x, y, display_id=display_id)
                return self

            def perform_actions(self, actions):
                return touch.perform_actions(actions, display_id=display_id)

            def sleep(self, seconds: float):
                touch.sleep(seconds)
                return self

        return _Touch()

    def perform_actions(self, actions, display_id: Optional[int] = None) -> bool:
        target = self.display_id if display_id is None else display_id
        return self._device.perform_actions(actions, display_id=target)

    def perform_multi_pointer_gesture(self, gestures, display_id: Optional[int] = None) -> bool:
        target = self.display_id if display_id is None else display_id
        return self._device.perform_multi_pointer_gesture(gestures, display_id=target)

    def press(self, key: Union[int, str], meta=None):
        return self._device.press(key, meta=meta, display_id=self.display_id)

    def long_press(self, key: Union[int, str]):
        return self._device.long_press(key, display_id=self.display_id)

    def keyevent(self, v):
        return self._device.keyevent(v, display_id=self.display_id)

    def send_keys(self, text: str, clear: bool = False):
        return self._device.send_keys(text, clear=clear,
                                      display_id=self.display_id)

    def clear_text(self):
        return self._device.clear_text(display_id=self.display_id)

    def send_text(self, text: str) -> bool:
        return self._device.send_text(text, display_id=self.display_id)

    def send_action(self, code: Union[str, int] = None):
        """Perform this display's focused editor default IME action.

        Explicit action codes are only supported on display 0; on a secondary
        display only ``None``/``0`` is accepted and the global IME is not
        switched.
        """
        return self._device.send_action(code, display_id=self.display_id)

    @property
    def swipe_ext(self) -> SwipeExt:
        """Swipe on this display, see ``Device.swipe_ext``."""
        return SwipeExt(self)

    def ime_window(self) -> Optional[Dict[str, int]]:
        return self._device.ime_window(self.display_id)

    def set_display_ime_policy(self, policy: int) -> bool:
        """Set this display's IME policy, see ``set_display_ime_policy``."""
        return self._device.set_display_ime_policy(self.display_id, policy)

    def get_display_ime_policy(self) -> int:
        """Read this display's IME policy, see ``get_display_ime_policy``."""
        return self._device.get_display_ime_policy(self.display_id)

    def get_display_flags(self) -> int:
        """Read this display's raw flags, see ``get_display_flags``."""
        return self._device.get_display_flags(self.display_id)

    def is_display_focus_isolated(self) -> bool:
        """Whether this display is focus-isolated, see ``is_display_focus_isolated``."""
        return self._device.is_display_focus_isolated(self.display_id)

    def app_start(self, package_name: str, activity: Optional[str] = None,
                  wait: bool = False, stop: bool = False,
                  use_monkey: bool = False):
        return self._device.app_start(package_name, activity=activity, wait=wait,
                                      stop=stop, use_monkey=use_monkey,
                                      display_id=self.display_id)

    @cached_property
    def xpath(self):
        return xpath.XPathEntry(self)


class Session(Device):
    """Session keeps watch the app status
    each jsonrpc call will check if the package is still running
    """
    def __init__(self, dev: adbutils.AdbDevice, package_name: str, port: int):
        super().__init__(dev, port=port)
        self._package_name = package_name
        self._pid = self.app_wait(self._package_name)
    
    def running(self) -> bool:
        return self._pid == self._pidof_app(self._package_name)

    @property
    def pid(self) -> int:
        return self._pid
        
    def jsonrpc_call(self, method: str, params: Any = None, timeout: float = 10) -> Any:
        if not self.running():
            raise SessionBrokenError(f"app:{self._package_name} pid:{self._pid} is quit")
        return super().jsonrpc_call(method, params, timeout)
    
    def restart(self):
        """ restart app """
        self.app_start(self._package_name, wait=True, stop=True)
        self._pid = self._pidof_app(self._package_name)
    
    def close(self):
        """ close app """
        self.app_stop(self._package_name)
        self._pid = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def connect(serial: Union[str, adbutils.AdbDevice] = None, *, port: int = DEFAULT_SERVER_PORT,
            timeout: Optional[float] = None) -> Device:
    """
    Args:
        serial (str): Android device serialno or adb device instance
        port (int): uiautomator2 server port on device
        timeout (float): seconds to wait for the device and bound adb operations
            while connecting (default 10). Raise it for slow remote devices.

    Returns:
        Device

    Raises:
        ConnectError

    Example:
        connect("10.0.0.1:5555")
        connect("cff1123ea")  # adb device serial number
        connect("10.0.0.1:5555", timeout=30)
    """
    if not serial:
        serial = os.getenv("ANDROID_SERIAL")
    return connect_usb(serial, port=port, timeout=timeout)


def connect_usb(serial: Union[str, adbutils.AdbDevice, None] = None, *, port: int = DEFAULT_SERVER_PORT,
                timeout: Optional[float] = None) -> Device:
    """
    Args:
        serial (str): android device serial or adb device instance
        port (int): uiautomator2 server port on device
        timeout (float): seconds to wait for the device and bound adb operations
            while connecting (default 10)

    Returns:
        Device

    Raises:
        ConnectError
    """
    if not serial:
        serial = adbutils.adb.device()
    return Device(serial, port=port, timeout=timeout)
