# coding: utf-8
"""Device API tests that need an Android device, moved onto the in-process fake.

The real suites stay as they are:
  * ``mobile_tests`` still runs against a device through ``make test``;
  * these tests run on every CI job through ``make cov`` (and ``make mocktest``).

Assertions check both sides of the protocol: the RPC the client sent and the
value it got back.
"""

from __future__ import absolute_import

import base64
import logging
import time

import pytest
from mockdevice import MAIN_ACTIVITY, MOCK_SERIAL, PACKAGE, SCREEN_SIZE, mock_device
from PIL import Image

import uiautomator2 as u2
from uiautomator2.exceptions import RPCUnknownError, UiObjectNotFoundError, XPathElementNotFoundError
from uiautomator2.watcher import WatchContext


@pytest.fixture
def d():
    with mock_device() as dev:
        yield dev


@pytest.fixture
def fake(d):
    return d.adb_device


def test_device_info_and_window_size(d, fake):
    assert d.serial == MOCK_SERIAL
    assert d.window_size() == SCREEN_SIZE
    assert d.wlan_ip == "10.0.0.2"
    assert d.info["displayRotation"] == 0
    assert d.info["screenOn"] is True
    assert d.device_info == {
        "serial": MOCK_SERIAL,
        "sdk": 34,
        "brand": "mock",
        "model": "Mock Phone",
        "arch": "arm64-v8a",
        "version": 14,
    }
    assert fake.last_rpc("deviceInfo") == {}


def test_dump_hierarchy_records_arguments(d, fake):
    xml = d.dump_hierarchy()
    assert xml.startswith("<?xml")
    assert 'text="Settings"' in xml
    assert 'editable="true"' in xml
    assert fake.last_rpc("dumpWindowHierarchy") == [False, 50]

    pretty = d.dump_hierarchy(compressed=True, pretty=True)
    assert pretty.startswith("<?xml")
    assert "\n" in pretty
    assert fake.last_rpc("dumpWindowHierarchy") == [True, 50]

    d.dump_hierarchy(max_depth=3, root_in_active=True)
    assert fake.last_rpc("dumpWindowHierarchy") == [False, 3, True]


def test_editable_property(d, fake):
    edit = d(className="android.widget.EditText")
    assert edit.info["editable"] is True
    assert fake.last_rpc("objInfo")[0]["className"] == "android.widget.EditText"

    assert d(text="Settings").info["editable"] is False
    assert d(text="Settings").info_list()[0]["editable"] is False


def test_text_property(d, fake):
    resource_id = PACKAGE + ":id/settings"
    # Assert the RPC as well as the value: objInfo also carries text, so only
    # getText proves the property keeps get_text()'s request and implicit wait.
    assert d(resourceId=resource_id).text == "Settings"
    assert fake.last_rpc("getText")[0]["resourceId"] == resource_id

    # Read-only: set_text() is the only way to change the text.
    with pytest.raises(AttributeError):
        d(resourceId=resource_id).text = "Changed"

    d.wait_timeout = 0
    with pytest.raises(UiObjectNotFoundError):
        d(text="Missing").text
    assert fake.last_rpc("waitForExists")[1] == 0


def test_screenshot_and_element_crop(d, fake, tmp_path):
    image = d.screenshot()
    assert isinstance(image, Image.Image)
    assert image.size == SCREEN_SIZE
    assert fake.last_rpc("takeScreenshot") == [1, 80]

    target = tmp_path / "shot.png"
    assert d.screenshot(target) is None
    assert target.exists()

    cropped = d(text="Settings").screenshot()
    lx, ly, rx, ry = d(text="Settings").bounds()
    assert cropped.size == (rx - lx, ry - ly)


def test_selector_exists_and_info(d, fake):
    assert d(text="Settings").exists
    assert fake.last_rpc("exist")[0]["text"] == "Settings"

    assert not d(text="Missing").exists
    assert fake.last_rpc("exist")[0]["text"] == "Missing"

    assert d(textContains="Sett").exists
    assert d(resourceId=PACKAGE + ":id/add").exists
    assert d(className="android.widget.EditText", instance=0).exists

    info = d(text="Settings").info
    assert info["text"] == "Settings"
    assert info["resourceName"] == PACKAGE + ":id/settings"
    assert info["bounds"] == {"left": 80, "top": 300, "right": 1000, "bottom": 420}
    assert info["className"] == "android.widget.TextView"

    assert len(d(className="android.widget.TextView").info_list()) >= 5
    assert fake.last_rpc("objInfoOfAllInstances")[0]["className"] == "android.widget.TextView"


def test_instance_selector_exists_and_info(d, fake):
    """d(..., instance=N).exists must reflect the Nth match (#1241).

    Only one "Settings" node is on screen. The device drops the instance for
    flat selectors (BySelector cannot carry it), so exists() answers through
    count() instead, which takes the UiSelector path.
    """
    rid = PACKAGE + ":id/settings"
    assert d(resourceId=rid).count == 1
    assert bool(d(resourceId=rid, instance=0).exists) is True
    assert bool(d(resourceId=rid, instance=1).exists) is False
    assert bool(d(resourceId=rid, instance=7).exists) is False
    # exist() was never trusted: the answer came from count(), which takes
    # the UiSelector path and therefore applies the instance
    assert fake.rpc_calls_of("exist") == []
    assert fake.last_rpc("count")[0]["instance"] == 7
    assert d(className="android.widget.EditText", instance=0).exists
    assert not d(className="android.widget.EditText", instance=1).exists
    # without instance the fast exist() path stays in use
    assert bool(d(resourceId=rid).exists) is True
    assert fake.last_rpc("exist")[0]["resourceId"] == rid

    # out-of-range instance keeps raising for actions that need the node
    with pytest.raises(UiObjectNotFoundError):
        d(resourceId=rid, instance=1).info


def test_missing_element_info_raises(d):
    with pytest.raises(UiObjectNotFoundError):
        d(text="Missing").info


def test_child_by_text_scroll_search_missing_exists_is_false(d):
    parent = d(resourceId="android:id/content")

    child = parent.child_by_text("Missing", allow_scroll_search=True)
    assert not child.exists
    assert child.wait(timeout=0) is False

    assert parent.child_by_text("Settings", allow_scroll_search=True).exists


@pytest.mark.parametrize("lookup,argument,expected_bounds", [
    ("child_by_text", "Settings", (80, 300, 1000, 420)),
    ("child_by_description", "pinch image", (100, 1300, 500, 1500)),
    ("child_by_instance", 0, (80, 300, 1000, 420)),
])
@pytest.mark.parametrize("operation", ["click", "long_click", "swipe", "screenshot", "gesture", "drag_to"])
def test_rpc_child_handle_coordinate_operations(d, fake, lookup, argument, expected_bounds, operation):
    # Unlike regular selectors, the server returns an opaque string handle.
    child = getattr(d(resourceId="android:id/content"), lookup)(
        argument, className="android.widget.TextView")
    assert isinstance(child.selector, str)
    assert child.exists
    assert child.bounds() == expected_bounds
    lx, ly, rx, ry = expected_bounds
    cx, cy = (lx + rx) / 2, (ly + ry) / 2
    if operation == "click":
        child.click(timeout=0)
        assert fake.last_rpc("click") == [cx, cy]
    elif operation == "long_click":
        child.long_click(duration=0.4, timeout=0)
        assert fake.last_rpc("click") == [cx, cy, 400]
    elif operation == "swipe":
        child.swipe("up", steps=15)
        assert fake.last_rpc("swipe") == [cx, cy, cx, ly, 15]
    elif operation == "screenshot":
        assert child.screenshot().size == (rx - lx, ry - ly)
        assert fake.last_rpc("takeScreenshot") == [1, 80]
    elif operation == "gesture":
        child.gesture((0.5, 0.5), (0.6, 0.6), (0.4, 0.4), (0.3, 0.3), steps=20)
        assert fake.last_rpc("gesture") == [
            child.selector,
            {"x": 540, "y": 960}, {"x": 648, "y": 1152},
            {"x": 432, "y": 768}, {"x": 324, "y": 576}, 20,
        ]
    else:
        child.drag_to(0.5, 0.5, timeout=0, duration=0.01)
        assert fake.last_rpc("dragTo") == [child.selector, 540, 960, 2]


@pytest.mark.parametrize("lookup,argument,rpc", [
    ("child_by_text", "Settings", "childByText"),
    ("child_by_description", "pinch image", "childByDescription"),
    ("child_by_instance", 0, "childByInstance"),
])
def test_child_handle_rejects_secondary_display_before_rpc(d, fake, lookup, argument, rpc):
    for parent, options in [
        (d(text="Secondary", displayId=5), {}),
        (d.display(5)(text="Secondary"), {}),
        (d.display(5)(resourceId="android:id/content", displayId=0), {}),
        (d(resourceId="android:id/content"), {"displayId": 5}),
    ]:
        with pytest.raises(NotImplementedError, match="default display"):
            getattr(parent, lookup)(argument, **options)
    assert not fake.rpc_calls_of(rpc)


def test_mock_child_rpc_uses_default_hierarchy(d):
    parent = d(resourceId="android:id/content", displayId=5)
    handle = d.jsonrpc.childByText(parent.selector, {}, "Settings")
    assert d.jsonrpc.exist(handle)
    assert d.jsonrpc.objInfo(handle)["text"] == "Settings"


def test_child_handle_drag_destination_uses_default_display(d, fake):
    parent = d.display(0)(resourceId="android:id/content")
    child = parent.child_by_text("Settings", className="android.widget.TextView")
    child.drag_to(text="Settings", timeout=0, duration=0.01)
    assert "displayId" not in fake.last_rpc("dragTo")[1]


def test_exists_timeout_sends_milliseconds(d, fake):
    started = time.monotonic()
    assert d(text="Missing").exists(timeout=0.1) is False
    assert time.monotonic() - started >= 0.09
    assert fake.last_rpc("waitForExists")[1] == 100

    assert d(text="Settings").exists(timeout=0.1) is True
    assert fake.last_rpc("waitForExists")[1] == 100


def test_scroll_to_http_timeout_stays_on_client(d, fake, monkeypatch):
    from uiautomator2.core import AdbHTTPConnection

    timeouts = []
    connect = AdbHTTPConnection.connect

    def record_timeout(conn):
        connect(conn)
        timeouts.append(conn.sock.gettimeout())

    monkeypatch.setattr(AdbHTTPConnection, "connect", record_timeout)
    obj = d(scrollable=True)
    assert obj.scroll.to(text="Settings", http_timeout=600.5)
    assert fake.last_rpc("scrollTo") == [obj.selector, d(text="Settings").selector, True]
    assert obj.scroll.to(text="Settings", http_timeout=None)
    assert timeouts == [600.5, u2.HTTP_TIMEOUT]


def test_xpath_shorthand_and_queries(d):
    assert d.xpath("Settings").get_text() == "Settings"
    assert d.xpath("@android:id/content").exists
    assert d.xpath("Sett%").exists
    assert d.xpath("%tings").exists
    assert d.xpath("//*[@text='Add']").exists
    assert not d.xpath("Missing").exists

    info = d.xpath("Settings").info
    assert info["resourceName"] == PACKAGE + ":id/settings"

    parent = d.xpath("Settings").parent("@android:id/content")
    assert parent.attrib["resource-id"] == "android:id/content"


def test_xpath_wait_and_click(d, fake):
    assert d.xpath("Missing").wait(timeout=0) is False
    assert d.xpath("Settings").wait(timeout=0) is True

    d.xpath("Settings").click()
    assert fake.last_rpc("click") == [540.0, 360.0]

    with pytest.raises(XPathElementNotFoundError):
        d.xpath("Missing").get(timeout=0)


def test_element_click_and_long_click(d, fake):
    d(text="Settings").click()
    assert fake.last_rpc("click") == [540.0, 360.0]

    d(text="Settings").long_click(duration=0.4)
    assert fake.last_rpc("click") == [540.0, 360.0, 400]

    d(text="Settings").long_click(duration=0.4, use_swipe=True)
    assert fake.last_rpc("swipe") == [540.0, 360.0, 540.0, 360.0, 120]


def test_long_click_swipe_rejects_overlong_duration(d, fake):
    """The swipe form must not silently truncate into a JSON-RPC timeout retry."""
    with pytest.raises(ValueError, match="safe maximum"):
        d.long_click(100, 200, duration=u2._LONG_CLICK_MAX_DURATION + 1, use_swipe=True)
    assert fake.rpc_calls_of("swipe") == []

    d.long_click(100, 200, duration=u2._LONG_CLICK_MAX_DURATION, use_swipe=True)
    steps = fake.last_rpc("swipe")[-1]
    assert steps == round(
        u2._LONG_CLICK_MAX_DURATION / u2._LONG_CLICK_SWIPE_STEP_SECONDS
        * u2._LONG_CLICK_SWIPE_PRESS_RATIO
    )
    assert steps * u2._LONG_CLICK_SWIPE_STEP_SECONDS <= (
        u2.HTTP_TIMEOUT - u2._LONG_CLICK_TIMEOUT_MARGIN
    )


def test_long_click_swipe_holds_past_long_press_threshold(d, fake):
    """duration is a lower bound: keep the AndroidX 1.5x long-press margin."""
    for duration in (0.2, 0.4, 0.5):
        d.long_click(100, 200, duration=duration, use_swipe=True)
        steps = fake.last_rpc("swipe")[-1]
        pressed = steps * u2._LONG_CLICK_SWIPE_STEP_SECONDS
        assert pressed == pytest.approx(
            duration * u2._LONG_CLICK_SWIPE_PRESS_RATIO,
            abs=u2._LONG_CLICK_SWIPE_STEP_SECONDS,
        )

    d.long_click(100, 200, use_swipe=True)  # default duration 0.5s
    steps = fake.last_rpc("swipe")[-1]
    assert steps * u2._LONG_CLICK_SWIPE_STEP_SECONDS > 0.5


def test_click_exists(d, fake):
    assert d(text="Settings").click_exists() is True
    assert fake.last_rpc("waitForExists")[1] == 0

    assert d(text="Missing").click_exists() is False


def test_touch_and_gesture_coordinates(d, fake):
    d.click(0.5, 0.5)
    assert fake.last_rpc("click") == [540, 960]

    d.touch.down(0.1, 0.5).move(0.2, 0.6).up(0.3, 0.7)
    assert fake.rpc_calls_of("injectInputEvent") == [
        [0, 108, 960, 0],
        [2, 216, 1152, 0],
        [1, 324, 1344, 0],
    ]


def test_touch_move_interpolates_between_events(d, fake, monkeypatch):
    sleeps = []

    def record_sleep(seconds):
        sleeps.append((seconds, fake.last_rpc("injectInputEvent")))

    monkeypatch.setattr(time, "sleep", record_sleep)
    touch = d.touch
    result = touch.down(360, 2100).move(360, 600, steps=12).up(360, 600)
    assert result is touch
    assert result.ok is True
    moves = [[2, 360, y, 0] for y in range(1975, 599, -125)]
    assert fake.rpc_calls_of("injectInputEvent") == [
        [0, 360, 2100, 0], *moves, [1, 360, 600, 0],
    ]
    assert sleeps == [(0.02, move) for move in moves[:-1]]


def test_touch_proxy_interpolates_in_display_pixels(d, fake, monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    touch = d.display(5).touch
    assert touch.down(.5, .75).sleep(.1) is touch
    assert touch.move(.25, .25, steps=4, interval=.01) is touch
    assert touch.up(180, 320) is touch
    assert touch.ok is True
    assert fake.rpc_calls_of("injectInputEvent") == [
        [0, 360, 960, 0, 5],
        [2, 315, 800, 0, 5],
        [2, 270, 640, 0, 5],
        [2, 225, 480, 0, 5],
        [2, 180, 320, 0, 5],
        [1, 180, 320, 0, 5],
    ]
    assert len(fake.rpc_calls_of("getDisplays")) == 2
    assert sleeps == [.1, .01, .01, .01]


def test_touch_move_tracks_each_display_across_calls(d, fake, monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    d.touch.down(10, 100)
    d.touch.down(100, 200, 5)
    d.touch.move(104, 180, 5, steps=2, interval=0)
    d.touch.move(12, 80)
    d.touch.move(16, 40, steps=2, interval=0).up(16, 40)
    d.display(5).touch.move(100, 160, steps=2, interval=0)
    d.touch.up(100, 160, display_id=5)
    assert fake.rpc_calls_of("injectInputEvent") == [
        [0, 10, 100, 0], [0, 100, 200, 0, 5],
        [2, 102, 190, 0, 5], [2, 104, 180, 0, 5],
        [2, 12, 80, 0],
        [2, 14, 60, 0], [2, 16, 40, 0], [1, 16, 40, 0],
        [2, 102, 170, 0, 5], [2, 100, 160, 0, 5], [1, 100, 160, 0, 5],
    ]
    assert sleeps == []


def test_touch_move_does_not_rescale_subpixel_points(d, fake):
    d.touch.down(0, 20, 5).move(1, 21, 5, steps=2, interval=0)
    assert fake.rpc_calls_of("injectInputEvent") == [
        [0, 0, 20, 0, 5], [2, .5, 20.5, 0, 5], [2, 1, 21, 0, 5],
    ]
    assert len(fake.rpc_calls_of("getDisplays")) == 1


def test_touch_move_only_interpolates_active_gestures(d, fake, monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    d.touch.move(30, 40).move(40, 50, steps=1)
    with pytest.raises(ValueError, match="down"):
        d.touch.move(.5, .5, steps=2)
    d.touch.down(10, 20, 5)
    with pytest.raises(ValueError, match="down"):
        d.touch.move(30, 40, steps=2)
    d.display(5).touch.up(10, 20)
    with pytest.raises(ValueError, match="down"):
        d.touch.move(.5, .5, 5, steps=2)
    assert fake.rpc_calls_of("injectInputEvent") == [
        [2, 30, 40, 0], [2, 40, 50, 0],
        [0, 10, 20, 0, 5], [1, 10, 20, 0, 5],
    ]
    assert not fake.rpc_calls_of("getDisplays")
    assert sleeps == []


@pytest.mark.parametrize("steps", [0, -1, True, False, 1.5, "3", None])
def test_touch_move_rejects_invalid_steps(d, fake, steps):
    before = list(fake.rpc_calls)
    with pytest.raises(ValueError, match="steps"):
        d.display(5).touch.move(.5, .5, steps=steps)
    assert fake.rpc_calls == before


@pytest.mark.parametrize("interval", [-1, True, "1", None, float("inf"),
                                      float("nan")])
def test_touch_move_rejects_invalid_interval(d, fake, interval):
    before = list(fake.rpc_calls)
    with pytest.raises(ValueError, match="interval"):
        d.touch.move(.5, .5, display_id=5, steps=2, interval=interval)
    assert fake.rpc_calls == before


def test_touch_move_rejection_stops_steps_but_allows_up(d, monkeypatch):
    calls = []

    def inject(method, params, timeout):
        assert method == "injectInputEvent"
        calls.append(params)
        return len(calls) != 3

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    touch = d.display(5).touch
    touch.down(10, 20).move(50, 60, steps=4, interval=0).up(50, 60)
    assert touch.ok is False
    assert calls == [
        (0, 10, 20, 0, 5), (2, 20, 30, 0, 5),
        (2, 30, 40, 0, 5), (1, 50, 60, 0, 5),
    ]
    assert touch.down(10, 20).up(10, 20).ok is True


@pytest.mark.parametrize("rejected", [0, 1, 2])
def test_touch_rejection_invalidates_origin(d, monkeypatch, rejected):
    actions = []

    def inject(method, params, timeout):
        actions.append(params[0])
        return params[0] != rejected

    touch = d.touch.down(10, 20)
    monkeypatch.setattr(d, "jsonrpc_call", inject)
    event = {0: touch.down, 1: touch.up, 2: touch.move}[rejected]
    assert event(30, 40).ok is False
    result = d.touch.move(50, 60, steps=2)
    assert result.ok is False
    assert actions == [rejected]


def test_touch_move_after_rejected_down_keeps_chain(d, monkeypatch):
    actions = []

    def inject(method, params, timeout):
        actions.append(params[0])
        return params[0] != 0

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    result = d.touch.down(10, 20).move(30, 40, steps=2).up(30, 40)
    assert result.ok is False
    assert actions == [0, 1]


def test_touch_move_rpc_error_invalidates_origin(d, monkeypatch):
    def fail(method, params, timeout):
        raise RPCUnknownError("injection failed")

    d.touch.down(10, 20)
    monkeypatch.setattr(d, "jsonrpc_call", fail)
    with pytest.raises(RPCUnknownError, match="injection failed"):
        d.touch.move(30, 40, steps=2)
    with pytest.raises(ValueError, match="down"):
        d.touch.move(50, 60, steps=2)


def test_touch_forgets_released_display(d):
    display_id = d.create_virtual_display(width=720, height=1280)
    touch = d.display(display_id).touch.down(10, 20)
    assert d.release_virtual_display(display_id)
    with pytest.raises(ValueError, match="down"):
        touch.move(30, 40, steps=2)


def test_touch_rejection_is_scoped_to_display(d, monkeypatch):
    calls = []

    def inject(method, params, timeout):
        calls.append(params)
        return len(calls) != 1

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    t = d.touch.down(10, 20, 5)
    assert t.ok is False
    with pytest.raises(ValueError, match="display 0"):
        t.move(30, 40, steps=2)
    assert t.down(20, 30).ok is True
    assert t.move(30, 40, 5, steps=2).ok is False
    assert t.up(30, 40, 5).ok is False
    assert t.move(40, 50, steps=2, interval=0).up(40, 50).ok is True
    assert calls == [
        (0, 10, 20, 0, 5), (0, 20, 30, 0), (1, 30, 40, 0, 5),
        (2, 30, 40, 0), (2, 40, 50, 0), (1, 40, 50, 0),
    ]


def test_touch_rejection_is_shared_across_handles(d, monkeypatch):
    calls = []

    def inject(method, params, timeout):
        calls.append(params)
        return len(calls) != 1

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    assert d.display(5).touch.down(10, 20).ok is False
    assert d.touch.ok is False
    assert d.touch.move(30, 40, 5, steps=2).ok is False
    assert d.display(5).touch.up(30, 40).ok is False
    assert calls == [(0, 10, 20, 0, 5), (1, 30, 40, 0, 5)]
    assert d.touch.down(10, 20, 5).ok is True


@pytest.mark.parametrize("proxy", [True, False])
@pytest.mark.parametrize("response", [True, None, False])
def test_touch_legacy_dispatch(d, monkeypatch, proxy, response):
    calls = []

    def inject(method, params, timeout):
        calls.append(params)
        return response

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    monkeypatch.setattr(time, "sleep", lambda _: pytest.fail("extra wait"))
    t = d.display(0).touch if proxy else d.touch
    assert t.down(10, 20).move(20, 30).up(20, 30) is t
    assert calls == [(0, 10, 20, 0), (2, 20, 30, 0), (1, 20, 30, 0)]
    assert t.ok is (response is not False)


@pytest.mark.parametrize("display_id", [0, 956])
@pytest.mark.parametrize("proxy", [True, False])
def test_touch_mixed_coordinates(d, fake, display_id, proxy):
    fake.display_sizes[956] = (720, 1280)
    width, height = fake.display_sizes[display_id]
    t = d.display(display_id).touch if proxy else d.touch
    kw = {} if proxy else {"display_id": display_id}
    t.down(.5, 1, **kw).move(1, .5, steps=3, interval=0, **kw)
    events = fake.rpc_calls_of("injectInputEvent")
    suffix = [0, display_id] if display_id else [0]
    assert events[0] == [0, width // 2, 1, *suffix]
    assert events[-1] == [2, 1, height // 2, *suffix]
    assert len(events) == 4
    for i in (1, 2):
        x = (width // 2 * (3 - i) + i) / 3
        y = (3 - i + height // 2 * i) / 3
        assert events[i] == pytest.approx([2, x, y, *suffix])


def test_touch_origin_belongs_to_device(d, fake):
    d.touch.down(10, 20, 5)
    with mock_device(serial="independent") as other:
        with pytest.raises(ValueError, match="down"):
            other.display(5).touch.move(30, 40, steps=2)
        assert not other.adb_device.rpc_calls_of("injectInputEvent")
    d.display(5).touch.move(30, 40, steps=2, interval=0)
    assert fake.rpc_calls_of("injectInputEvent")[-2] == [2, 20, 30, 0, 5]


def test_touch_stop_before_sleep_on_rejection(d, monkeypatch):
    actions = []
    sleeps = []

    def inject(method, params, timeout):
        actions.append(params[0])
        return len(actions) != 3

    monkeypatch.setattr(d, "jsonrpc_call", inject)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    t = d.touch.down(10, 20).move(40, 50, steps=3, interval=.03)
    assert t.ok is False
    assert sleeps == [.03]
    assert actions == [0, 2, 2]


def test_touch_move_keyword_only_and_validation(d, fake):
    before = list(fake.rpc_calls)
    with pytest.raises(TypeError):
        d.touch.move(30, 40, 5, 3)
    with pytest.raises(TypeError):
        d.display(5).touch.move(30, 40, 3)
    with pytest.raises(ValueError, match="display_id"):
        d.touch.move(.1, .2, True, steps=3)
    assert fake.rpc_calls == before


def test_swipe_and_drag_parameters(d, fake):
    d.swipe(0.1, 0.5, 0.9, 0.5, steps=10)
    assert fake.last_rpc("swipe") == [108, 960, 972, 960, 10]

    d.swipe(0.1, 0.5, 0.9, 0.5, duration=0.1)
    assert fake.last_rpc("swipe") == [108, 960, 972, 960, 20]

    with pytest.warns(UserWarning):
        d.swipe(0.1, 0.5, 0.9, 0.5, duration=0.1, steps=20)
    assert fake.last_rpc("swipe") == [108, 960, 972, 960, 20]

    d.swipe_points([(0.1, 0.5), (0.2, 0.6)], duration=0.1)
    assert fake.last_rpc("swipePoints") == [[108, 960, 216, 1152], 20]

    d.drag(0.1, 0.1, 0.9, 0.9, duration=0.5)
    assert fake.last_rpc("drag") == [108, 192, 972, 1728, 100]


def test_swipe_ext(d, fake):
    d.swipe_ext("up")
    assert fake.last_rpc("swipe") == [540, 960, 540, 95, 55]

    d.swipe_ext("up", box=(0, 0, 1000, 1000))
    assert fake.last_rpc("swipe") == [500, 500, 500, 49, 55]

    d.swipe_ext("down")
    assert fake.last_rpc("swipe") == [540, 960, 540, 1825, 55]


def test_swipe_ext_unknown_direction(d, fake):
    with pytest.raises(ValueError, match=r"^Unknown direction: 'bottom'$"):
        d.swipe_ext("bottom")


def test_press_and_keyevent(d, fake):
    assert d.press("home") is True
    assert fake.last_rpc("pressKey") == ["home"]

    assert d.press(3) is True
    assert fake.last_rpc("pressKeyCode") == [3]

    assert d.press(3, meta=1) is True
    assert fake.last_rpc("pressKeyCode") == [3, 1]

    d.long_press("volume_down")
    d.long_press(25)
    d.keyevent("home")
    assert ["input", "keyevent", "--longpress", "VOLUME_DOWN"] in fake.shell_calls
    assert ["input", "keyevent", "--longpress", "25"] in fake.shell_calls
    assert ["input", "keyevent", "HOME"] in fake.shell_calls

    assert d.send_text("hi") is True
    assert fake.last_rpc("sendText") == ["hi", 0]
    assert d.ime_window()["height"] == 420


def test_screen_orientation_and_traversal(d, fake):
    d.screen_off()
    assert fake.screen_on is False
    d.screen_on()
    assert fake.screen_on is True

    assert d.orientation == "natural"
    d.orientation = "r"
    assert fake.display_rotation == 3
    assert d.orientation == "right"
    with pytest.raises(ValueError):
        d.orientation = "unknown"

    d.freeze_rotation(True)
    assert fake.last_rpc("freezeRotation") == [True]

    assert d.last_traversed_text == ""
    d.clear_traversed_text()

    d.open_notification()
    d.open_quick_settings()
    assert fake.last_rpc("openQuickSettings") == {}


def test_open_url(d, fake):
    d.open_url("https://example.com")
    assert ["am", "start", "-a", "android.intent.action.VIEW", "-d", "https://example.com"] in fake.shell_calls


def test_toast(d, fake):
    assert d.last_toast is None

    d.toast.show("Saved", duration=1.0)
    assert fake.last_rpc("makeToast") == ["Saved", 1000]
    assert d.last_toast == "Saved"
    assert d.toast.get_message(0) == "Saved"

    d.toast.reset()
    assert d.last_toast is None
    assert d.toast.get_message(0) is None
    assert d.toast.get_message(0, default="d") == "d"


def test_clipboard(d, fake):
    d.clipboard = "hello"
    assert fake.last_rpc("setClipboard") == [None, "hello"]
    assert d.clipboard == "hello"

    d.set_clipboard("world", label="label")
    assert fake.last_rpc("setClipboard") == ["label", "world"]


def test_input_ime_send_keys(d, fake):
    assert d.is_input_ime_installed() is True

    d.send_keys("你好")
    input_action, extras = fake.broadcasts[0]
    assert input_action == "ADB_KEYBOARD_INPUT_TEXT"
    assert base64.b64decode(extras["text"]).decode("utf-8") == "你好"
    assert fake.broadcasts[-1][0] == "ADB_KEYBOARD_HIDE"

    d.set_input_ime(False)
    assert ["ime", "disable", "com.github.uiautomator2/.AdbKeyboard"] in fake.shell_calls


def test_edit_text(d, fake):
    number = d(className="android.widget.EditText", instance=0)
    number.set_text("5")
    assert fake.last_rpc("setText")[1] == "5"
    assert number.get_text() == "5"

    number.clear_text()
    assert fake.last_rpc("clearTextField") is not None
    assert number.get_text() == ""


def test_app_lifecycle(d, fake):
    assert PACKAGE in d.app_list()

    d.app_stop(PACKAGE)
    assert PACKAGE not in d.app_list_running()

    d.app_start(PACKAGE, wait=True)
    assert PACKAGE in d.app_list_running()
    assert d.app_wait(PACKAGE, timeout=1) > 0
    assert d.app_current()["package"] == PACKAGE
    assert d.app_current()["activity"] == MAIN_ACTIVITY
    assert d.app_current()["pid"] > 0

    assert d.wait_activity(MAIN_ACTIVITY, timeout=1) is True
    assert d.wait_activity(".Missing", timeout=0.1) is False

    d.app_start(PACKAGE, activity=".OtherActivity")
    assert d.app_current()["activity"] == ".OtherActivity"

    d.app_clear(PACKAGE)
    assert ["pm", "clear", PACKAGE] in fake.shell_calls

    info = d.app_info(PACKAGE)
    assert info == {"versionName": "1.2.3", "versionCode": 42}
    with pytest.raises(u2.AppNotFoundError):
        d.app_info("no.such.package")

    assert d.app_uninstall(PACKAGE) is True
    assert PACKAGE not in d.app_list()


def test_app_auto_grant_permissions(d, fake):
    d.app_auto_grant_permissions(PACKAGE)
    grants = [call[3] for call in fake.shell_calls if call[:3] == ["pm", "grant", PACKAGE]]
    # the whole permission name, also when it does not start with "android."
    assert grants == ["android.permission.CAMERA", "com.android.voicemail.permission.ADD_VOICEMAIL"]


def test_app_auto_grant_permissions_warns_when_pm_rejects(d, fake, monkeypatch, caplog):
    from uiautomator2.abstract import ShellResponse

    rejected = "com.android.voicemail.permission.ADD_VOICEMAIL"
    shell = d.shell

    def shell_with_rejected_grant(cmdargs, *args, **kwargs):
        ret = shell(cmdargs, *args, **kwargs)
        if cmdargs == ["pm", "grant", PACKAGE, rejected]:
            return ShellResponse("", 255)
        return ret

    monkeypatch.setattr(d, "shell", shell_with_rejected_grant)
    with caplog.at_level(logging.INFO, logger="uiautomator2"):
        d.app_auto_grant_permissions(PACKAGE)

    # a rejected grant is not logged as granted, and the next permission is still tried
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert "fail to auto grant permission %s (exit code 255, output: '')" % rejected in warnings
    assert "auto grant permission android.permission.CAMERA" in infos
    assert "auto grant permission %s" % rejected not in infos


def test_session(d):
    session = d.session(PACKAGE)
    assert session.running() is True
    assert session.pid > 0

    old_pid = session.pid
    session.restart()
    assert session.pid != old_pid
    assert session.running() is True

    session.close()
    assert session.pid is None
    assert PACKAGE not in d.app_list_running()


def test_watcher_runs_and_clicks(d, fake):
    d.watcher.when("Continue").click()

    assert d.watcher.run() is True
    assert fake.last_rpc("click") == [540.0, 1160.0]
    assert not d(text="Continue").exists

    # The dialog is gone, so a second pass must not match anything.
    assert d.watcher.run() is False

    d.watcher.remove()
    assert d.watcher._watchers == []


def test_watch_context_runs_callbacks(d, fake):
    context = d.watch_context(autostart=False)
    context.when("Continue").click()

    assert context._run() is True
    assert fake.last_rpc("click") == [540.0, 1160.0]
    assert not d(text="Continue").exists
    assert context._run() is False


def test_watcher_callback_arguments(d):
    received = []
    d.watcher.when("Continue").call(lambda d, el, selector, source: received.append((d, el.text, selector, source)))

    assert d.watcher.run() is True
    device, text, selector, source = received[0]
    assert device is d
    assert text == "Continue"
    assert selector.exists
    assert "Continue" in str(source._xml_content)


def test_watcher_keeps_running_after_a_callback_with_a_wrong_argument(d, fake):
    d.watcher.when("Continue").call(lambda element: None)
    d.watcher.run()
    assert d.watcher.triggering is False

    d.watcher.remove()
    d.watcher.when("Continue").click()
    assert d.watcher.run() is True
    assert fake.last_rpc("click") == [540.0, 1160.0]


@pytest.fixture
def fast_watch_context(monkeypatch):
    run_forever = WatchContext._run_forever
    monkeypatch.setattr(WatchContext, "_run_forever", lambda self, interval: run_forever(self, 0.01))


def test_watch_context_keeps_watching_after_an_error(d, fake, monkeypatch, fast_watch_context):
    errors = [RuntimeError("dump failed")]
    dump_hierarchy = d.dump_hierarchy

    def flaky_dump_hierarchy():
        if errors:
            raise errors.pop()
        return dump_hierarchy()

    monkeypatch.setattr(d, "dump_hierarchy", flaky_dump_hierarchy)

    context = d.watch_context(autostart=False)
    context.when("Continue").click()
    context.wait_stable(seconds=0.5, timeout=10)
    context.stop()

    assert errors == []
    assert fake.last_rpc("click") == [540.0, 1160.0]


def test_watch_context_is_not_stable_while_the_checks_fail(d, monkeypatch, fast_watch_context):
    def broken_dump_hierarchy():
        raise RuntimeError("dump failed")

    monkeypatch.setattr(d, "dump_hierarchy", broken_dump_hierarchy)

    context = d.watch_context(autostart=False)
    context.when("Continue").click()
    with pytest.raises(TimeoutError):
        context.wait_stable(seconds=0.5, timeout=1.5)
    context.stop()


def test_settings_operation_delay(d, fake):
    d.settings["operation_delay"] = (0.2, 0)
    started = time.monotonic()
    d.click(0.5, 0.5)
    assert time.monotonic() - started >= 0.19
    assert fake.last_rpc("click") == [540, 960]

    d.settings["operation_delay_methods"] = ["press"]
    started = time.monotonic()
    d.click(0.5, 0.5)
    assert time.monotonic() - started < 0.2

    d.settings["operation_delay"] = (0, 0)


def test_implicitly_wait_updates_settings(d):
    assert d.implicitly_wait(5) == 5.0
    assert d.settings["wait_timeout"] == 5.0
    assert d.implicitly_wait() == 5.0


def test_push_and_pull(d, tmp_path):
    src = tmp_path / "push.txt"
    src.write_text("12345")
    d.push(src, "/data/local/tmp/push.txt")
    assert d.adb_device.pushed == ["/data/local/tmp/push.txt"]

    dst = tmp_path / "pull.txt"
    d.pull("/data/local/tmp/push.txt", dst)
    assert dst.read_text() == "12345"


def test_unknown_rpc_method_is_an_error(d, fake):
    with pytest.raises(RPCUnknownError):
        d.jsonrpc.doesNotExist()
    assert fake.last_rpc("doesNotExist") == {}


def test_coordinate_operations_default_display_compatibility(d, fake):
    # Legacy calls without display_id and explicit display_id=0 must preserve exact JSON-RPC shapes.
    for display_kwargs in ({}, {"display_id": 0}):
        d.click(0.5, 0.5, **display_kwargs)
        assert fake.last_rpc("click") == [540, 960]

        d.long_click(100, 200, duration=0.4, **display_kwargs)
        assert fake.last_rpc("click") == [100, 200, 400]

        d.long_click(100, 200, duration=0.4, use_swipe=True, **display_kwargs)
        assert fake.last_rpc("swipe") == [100, 200, 100, 200, 120]

        before_len = len(fake.rpc_calls)
        d.double_click(120, 240, duration=0.01, **display_kwargs)
        assert fake.rpc_calls[before_len:] == [
            ("injectInputEvent", [0, 120, 240, 0]),
            ("injectInputEvent", [1, 120, 240, 0]),
            ("click", [120, 240]),
        ]

        d.touch.down(10, 20, **display_kwargs).move(15, 25, **display_kwargs).up(20, 30, **display_kwargs)
        assert fake.rpc_calls_of("injectInputEvent")[-3:] == [
            [0, 10, 20, 0],
            [2, 15, 25, 0],
            [1, 20, 30, 0],
        ]

        d.drag(10, 20, 30, 40, duration=0.25, **display_kwargs)
        assert fake.last_rpc("drag") == [10, 20, 30, 40, 50]

        d.swipe(10, 20, 30, 40, steps=15, **display_kwargs)
        assert fake.last_rpc("swipe") == [10, 20, 30, 40, 15]

        d.swipe_points([(10, 20), (30, 40)], duration=0.1, **display_kwargs)
        assert fake.last_rpc("swipePoints") == [[10, 20, 30, 40], 20]


def test_coordinate_operations_secondary_display_propagation(d, fake):
    # display 2 is 720x1280, so 0.5 is the center of that display, not the
    # 1080x1920 physical screen.
    d.click(0.5, 0.5, display_id=2)
    assert fake.last_rpc("click") == [360, 640, 100, 2]

    d.long_click(100, 200, duration=0.4, display_id=2)
    assert fake.last_rpc("click") == [100, 200, 400, 2]

    d.long_click(100, 200, duration=0.4, display_id=2, use_swipe=True)
    assert fake.last_rpc("swipe") == [100, 200, 100, 200, 120, 2]

    before_len = len(fake.rpc_calls)
    d.double_click(0.25, 0.25, duration=0.01, display_id=3)
    # The first getDisplays() resolves the 720x1280 size of display 3.
    assert fake.rpc_calls[before_len:] == [
        ("getDisplays", {}),
        ("injectInputEvent", [0, 180, 320, 0, 3]),
        ("injectInputEvent", [1, 180, 320, 0, 3]),
        ("click", [180, 320, 100, 3]),
    ]

    d.touch.down(10, 20, display_id=4).move(15, 25, display_id=4).up(20, 30, display_id=4)
    assert fake.rpc_calls_of("injectInputEvent")[-3:] == [
        [0, 10, 20, 0, 4],
        [2, 15, 25, 0, 4],
        [1, 20, 30, 0, 4],
    ]

    d.drag(10, 20, 30, 40, duration=0.25, display_id=2)
    assert fake.last_rpc("drag") == [10, 20, 30, 40, 50, 2]

    d.swipe(10, 20, 30, 40, steps=15, display_id=2)
    assert fake.last_rpc("swipe") == [10, 20, 30, 40, 15, 2]

    d.swipe_points([(10, 20), (30, 40)], duration=0.1, display_id=2)
    assert fake.last_rpc("swipePoints") == [[10, 20, 30, 40], 20, 2]


@pytest.mark.parametrize("bad_display_id", [-1, None, True, False, "2", 1.5])
def test_coordinate_operations_reject_invalid_display_id(d, fake, bad_display_id):
    d.settings["operation_delay"] = (0.5, 0.5)
    before_calls = list(fake.rpc_calls)

    with pytest.raises(ValueError, match="display_id"):
        d.click(0.5, 0.5, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.long_click(10, 20, duration=0.4, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.double_click(10, 20, duration=0.01, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.touch.down(10, 20, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.touch.move(10, 20, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.touch.up(10, 20, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.drag(10, 20, 30, 40, duration=0.25, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.swipe(10, 20, 30, 40, steps=15, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.swipe_points([(10, 20), (30, 40)], duration=0.1, display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.send_text("hi", display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.ime_window(display_id=bad_display_id)
    with pytest.raises(ValueError, match="display_id"):
        d.set_display_ime_policy(bad_display_id, u2.DISPLAY_IME_POLICY_HIDE)
    with pytest.raises(ValueError, match="display_id"):
        d.get_display_ime_policy(display_id=bad_display_id)

    assert fake.rpc_calls == before_calls


def test_displays_and_window_size(d, fake):
    assert d.displays() == [
        {"id": 0, "width": 1080, "height": 1920},
        {"id": 2, "width": 720, "height": 1280},
        {"id": 3, "width": 720, "height": 1280},
        {"id": 4, "width": 720, "height": 1280},
        {"id": 5, "width": 720, "height": 1280},
    ]
    assert fake.last_rpc("getDisplays") == {}
    assert d.window_size(5) == (720, 1280)
    assert d.display(5).window_size() == (720, 1280)

    # The default display keeps using adb and does not query getDisplays().
    before = len(fake.rpc_calls_of("getDisplays"))
    assert d.window_size() == SCREEN_SIZE
    assert len(fake.rpc_calls_of("getDisplays")) == before

    with pytest.raises(ValueError, match="not found"):
        d.window_size(99)


def test_display_zero_handle_keeps_default_rpc_shapes(d, fake):
    disp = d.display(0)
    disp.click(0.5, 0.5)
    assert fake.last_rpc("click") == [540, 960]

    assert disp(text="Settings").exists
    assert "displayId" not in fake.last_rpc("exist")[0]

    disp.dump_hierarchy()
    assert fake.last_rpc("dumpWindowHierarchy") == [False, 50]


def test_display_handle_relative_coordinates_use_target_size(d, fake):
    disp = d.display(5)
    disp.click(0.5, 0.5)
    assert fake.last_rpc("click") == [360, 640, 100, 5]

    disp.swipe(0.5, 0.8, 0.5, 0.2, steps=10)
    assert fake.last_rpc("swipe") == [360, 1024, 360, 256, 10, 5]

    disp.drag(0.1, 0.2, 0.9, 0.8, duration=0.25)
    assert fake.last_rpc("drag") == [72, 256, 648, 1024, 50, 5]

    disp.touch.down(0.5, 0.5).move(0.6, 0.6).up(0.7, 0.7)
    assert fake.rpc_calls_of("injectInputEvent")[-3:] == [
        [0, 360, 640, 0, 5],
        [2, 432, 768, 0, 5],
        [1, 503, 896, 0, 5],
    ]


def _gesture_actions(display_size=(1080, 1920)):
    w, h = display_size
    return [
        {
            "type": "pointer",
            "id": "finger1",
            "parameters": {"pointerType": "touch"},
            "actions": [
                {"type": "pointerMove", "duration": 0, "x": int(w * 0.25), "y": int(h * 0.5)},
                {"type": "pointerDown", "button": 0},
                {"type": "pointerMove", "duration": 5, "x": int(w * 0.5), "y": int(h * 0.5)},
                {"type": "pointerUp", "button": 0},
            ],
        },
        {
            "type": "pointer",
            "id": "finger2",
            "parameters": {"pointerType": "touch"},
            "actions": [
                {"type": "pointerMove", "duration": 0, "x": int(w * 0.75), "y": int(h * 0.5)},
                {"type": "pointerDown", "button": 0},
                {"type": "pointerMove", "duration": 5, "x": int(w * 0.5), "y": int(h * 0.5)},
                {"type": "pointerUp", "button": 0},
            ],
        },
    ]


def test_multi_pointer_gesture_default_and_secondary_display(d, fake):
    gestures = [[(0.25, 0.5), (0.5, 0.5)], [(0.75, 0.5), (0.5, 0.5)]]
    assert d.touch.perform_actions(gestures) is True
    assert fake.last_rpc("performActions") == [_gesture_actions()]

    expected_secondary = [_gesture_actions((720, 1280)), 5]
    assert d.perform_multi_pointer_gesture(gestures, display_id=5) is True
    assert fake.last_rpc("performActions") == expected_secondary

    disp = d.display(5)
    assert disp.touch.perform_actions(gestures) is True
    assert fake.last_rpc("performActions") == expected_secondary
    assert disp.perform_multi_pointer_gesture(gestures) is True
    assert fake.last_rpc("performActions") == expected_secondary


def test_perform_actions_accepts_w3c_actions(d, fake):
    actions = [{
        "type": "pointer",
        "id": "finger1",
        "parameters": {"pointerType": "touch"},
        "actions": [
            {"type": "pointerMove", "duration": 0, "x": 0.5, "y": 0.5},
            {"type": "pointerDown", "button": 0},
            {"type": "pointerMove", "duration": 100, "x": 200, "y": 300},
            {"type": "pointerUp", "button": 0},
        ],
    }]
    expected_actions = [{
        "type": "pointer",
        "id": "finger1",
        "parameters": {"pointerType": "touch"},
        "actions": [
            {"type": "pointerMove", "duration": 0, "x": 540, "y": 960},
            {"type": "pointerDown", "button": 0},
            {"type": "pointerMove", "duration": 100, "x": 200, "y": 300},
            {"type": "pointerUp", "button": 0},
        ],
    }]
    assert d.touch.perform_actions(actions) is True
    assert fake.last_rpc("performActions") == [expected_actions]

    assert d.touch.perform_actions({"actions": actions}) is True
    assert fake.last_rpc("performActions") == [{"actions": expected_actions}]

    disp = d.display(5)
    expected_secondary = [{
        "type": "pointer",
        "id": "finger1",
        "parameters": {"pointerType": "touch"},
        "actions": [
            {"type": "pointerMove", "duration": 0, "x": 360, "y": 640},
            {"type": "pointerDown", "button": 0},
            {"type": "pointerMove", "duration": 100, "x": 200, "y": 300},
            {"type": "pointerUp", "button": 0},
        ],
    }]
    assert disp.touch.perform_actions(actions) is True
    assert fake.last_rpc("performActions") == [expected_secondary, 5]


def test_perform_actions_propagates_server_result(d, monkeypatch):
    class FailingRPC:
        def performActions(self, *args):
            return False

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: FailingRPC()))
    assert d.touch.perform_actions([[(10, 20)], [(30, 40)]]) is False


def test_multi_touch_rpcs_hint_on_old_apk(d, monkeypatch):
    class OldApkRPC:
        def __getattr__(self, name):
            def call(*args):
                raise RPCUnknownError("Unknown RPC error: -32601 Method not found")
            return call

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OldApkRPC()))
    with pytest.raises(RPCUnknownError, match="performActions is not supported"):
        d.touch.perform_actions([[(10, 20)], [(30, 40)]])


@pytest.mark.parametrize("gestures", [
    None,
    [],
    [[(0.5, 0.5)]],
    [[] , [(0.5, 0.5)]],
    [[(0.5, 0.5)], []],
    [[(0.5, 0.5, 0.5)], [(0.5, 0.5)]],
])
def test_multi_pointer_gesture_rejects_invalid_gestures(d, fake, gestures):
    before = list(fake.rpc_calls)
    with pytest.raises(ValueError):
        d.touch.perform_actions(gestures)
    assert fake.rpc_calls == before


@pytest.mark.parametrize("actions", [
    [{"type": "pointer"}],
    [{"type": "pointer", "actions": ["pointerDown"]}],
    {"actions": []},
    {},
])
def test_perform_actions_rejects_invalid_w3c_actions(d, fake, actions):
    before = list(fake.rpc_calls)
    with pytest.raises(ValueError):
        d.touch.perform_actions(actions)
    assert fake.rpc_calls == before


def test_multi_pointer_gesture_rejects_invalid_display_id(d, fake):
    with pytest.raises(ValueError, match="display_id"):
        d.touch.perform_actions([[(10, 20)], [(30, 40)]], display_id=-1)
    with pytest.raises(ValueError, match="display_id"):
        d.touch.perform_actions(_gesture_actions(), display_id=-1)
    assert fake.rpc_calls == []


def test_touch_down_move_up_stays_legacy_rpc(d, fake):
    d.touch.down(10, 20).move(15, 25).up(20, 30)
    assert fake.rpc_calls_of("injectInputEvent")[-3:] == [
        [0, 10, 20, 0],
        [2, 15, 25, 0],
        [1, 20, 30, 0],
    ]


def test_display_handle_hierarchy_selector_and_xpath(d, fake):
    disp = d.display(5)
    xml = disp.dump_hierarchy()
    assert 'text="Secondary"' in xml
    assert "Settings" not in xml
    assert fake.last_rpc("dumpWindowHierarchy") == [False, 50, False, 5]

    assert disp(text="Secondary").exists
    assert not disp(text="Settings").exists
    assert d(text="Settings").exists

    el = disp.xpath("Secondary").get(timeout=0)
    assert el.text == "Secondary"
    disp.xpath("Secondary").click()
    assert fake.last_rpc("click") == [360, 150, 100, 5]


def test_display_selector_actions_inject_on_target_display(d, fake):
    el = d(text="Secondary", displayId=5)
    el.click()
    assert fake.last_rpc("click") == [360, 150, 100, 5]

    el.long_click(duration=0.4)
    assert fake.last_rpc("click") == [360, 150, 400, 5]

    el.long_click(duration=0.4, use_swipe=True)
    assert fake.last_rpc("swipe") == [360, 150, 360, 150, 120, 5]

    el.swipe("left", steps=5)
    assert fake.last_rpc("swipe") == [360, 150, 40, 150, 5, 5]

    el.drag_to(0.5, 0.5, duration=0.01)
    assert fake.last_rpc("dragTo") == [el.selector, 360, 640, 2]
    el.drag_to(text="Secondary", duration=0.01)
    assert fake.last_rpc("dragTo")[1]["displayId"] == 5

    el.gesture((0.5, 0.5), (0.5, 0.5), (0.5, 0.5), (0.5, 0.5))
    assert fake.last_rpc("gesture")[1:3] == [{"x": 360, "y": 640},
                                             {"x": 360, "y": 640}]


def test_display_proxy_forwards_settings_and_caches_xpath(d):
    disp = d.display(5)
    disp.wait_timeout = 7
    assert d.wait_timeout == 7
    assert disp.xpath is disp.xpath
    disp.xpath.global_set("timeout", 3)
    assert d.wait_timeout == 3


def test_displays_only_rewrites_method_not_found(d, monkeypatch):
    class FailingRPC:
        def __init__(self, message):
            self.message = message

        def getDisplays(self):
            raise RPCUnknownError(self.message)

    monkeypatch.setattr(
        u2._Device, "jsonrpc",
        property(lambda self: FailingRPC("Unknown RPC error: -32601 Method not found")))
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.displays()

    monkeypatch.setattr(
        u2._Device, "jsonrpc",
        property(lambda self: FailingRPC("Unknown RPC error: -32603 server failure")))
    with pytest.raises(RPCUnknownError, match="-32603"):
        d.displays()


def test_display_handle_keys_and_text(d, fake):
    disp = d.display(5)
    assert disp.press("back") is True
    assert fake.last_rpc("pressKey") == ["back", 5]

    assert disp.press(4) is True
    assert fake.last_rpc("pressKeyCode") == [4, 0, 5]

    # Keys are injected by the server so they can be targeted at the display's
    # top task, not routed through the main screen's input focus.
    assert disp.keyevent("back") is True
    assert fake.last_rpc("pressKey") == ["back", 5]
    assert disp.keyevent(4) is True
    assert fake.last_rpc("pressKeyCode") == [4, 0, 5]

    assert disp.long_press("back") is True
    assert fake.last_rpc("longPressKey") == ["back", 5]
    assert disp.long_press(4) is True
    assert fake.last_rpc("longPressKeyCode") == [4, 5]

    clear_calls = len(fake.rpc_calls_of("clearTextField"))
    disp.send_keys("hello")
    assert disp(className="android.widget.EditText").get_text() == "hello"
    # Focused ASCII text uses directed key events, not ACTION_SET_TEXT or a
    # click that would steal the main display's IME session.
    assert fake.last_rpc("sendText") == ["hello", 5]
    assert len(fake.rpc_calls_of("clearTextField")) == clear_calls + 1
    assert fake.last_rpc("click") is None
    assert fake.rpc_calls_of("setText") == []

    disp.clear_text()
    assert disp(className="android.widget.EditText").get_text() == ""
    assert fake.last_rpc("click") is None

    # Directed text injection never goes through ACTION_SET_TEXT/IME.
    set_text_calls = len(fake.rpc_calls_of("setText"))
    assert disp.send_text("hello") is True
    assert fake.last_rpc("sendText") == ["hello", 5]
    assert len(fake.rpc_calls_of("setText")) == set_text_calls


def test_ime_window_reports_keyboard_on_default_display_only(d, fake):
    assert d.ime_window() == {
        "left": 0, "top": 1500, "right": 1080, "bottom": 1920,
        "width": 1080, "height": 420,
    }
    assert fake.last_rpc("getImeWindow") == [0]

    # The virtual display has no IME window: the platform puts the keyboard on
    # the default display even when its EditText has focus.
    assert d.ime_window(5) is None
    assert fake.last_rpc("getImeWindow") == [5]
    assert d.display(5).ime_window() is None
    assert fake.last_rpc("getImeWindow") == [5]


def test_set_display_ime_policy_hides_keyboard_on_virtual_display(d, fake):
    assert d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE) is True
    assert fake.last_rpc("setDisplayImePolicy") == [5, 2]
    # The read-back proves the mock accepted the policy, like the server
    # verifies the write before answering.
    assert d.get_display_ime_policy(5) == u2.DISPLAY_IME_POLICY_HIDE
    assert fake.last_rpc("getDisplayImePolicy") == [5]

    assert d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_LOCAL) is True
    assert d.get_display_ime_policy(5) == u2.DISPLAY_IME_POLICY_LOCAL


def test_set_display_ime_policy_rejects_default_display_and_bad_policy(d, fake):
    # The default display's policy is fixed by the platform, the server must
    # refuse instead of hiding every keyboard on the physical screen.
    assert d.set_display_ime_policy(0, u2.DISPLAY_IME_POLICY_HIDE) is False

    with pytest.raises(ValueError, match="display_id"):
        d.set_display_ime_policy(-1, u2.DISPLAY_IME_POLICY_HIDE)
    with pytest.raises(ValueError, match="display_id"):
        d.get_display_ime_policy("2")
    with pytest.raises(ValueError, match="display_id"):
        d.display(-1).set_display_ime_policy(u2.DISPLAY_IME_POLICY_HIDE)


def test_display_handle_ime_policy_targets_own_display(d, fake):
    disp = d.display(5)
    assert disp.set_display_ime_policy(u2.DISPLAY_IME_POLICY_HIDE) is True
    assert fake.last_rpc("setDisplayImePolicy") == [5, 2]
    assert disp.get_display_ime_policy() == u2.DISPLAY_IME_POLICY_HIDE
    assert fake.last_rpc("getDisplayImePolicy") == [5]


def test_display_ime_policy_reports_old_apk(d, monkeypatch):
    class OldRPC:
        def setDisplayImePolicy(self, display_id, policy):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

    monkeypatch.setattr(
        u2._Device, "jsonrpc", property(lambda self: OldRPC()))
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE)


def test_failed_directed_keys_return_false_without_shell_fallback(d, fake, monkeypatch):
    class RecordingRPC:
        def __init__(self):
            self.calls = []

        def pressKey(self, key, display_id):
            self.calls.append(("pressKey", key, display_id))
            return False

        def pressKeyCode(self, key, meta, display_id):
            self.calls.append(("pressKeyCode", key, meta, display_id))
            return False

        def longPressKey(self, key, display_id):
            self.calls.append(("longPressKey", key, display_id))
            return False

        def longPressKeyCode(self, key, display_id):
            self.calls.append(("longPressKeyCode", key, display_id))
            return False

    rpc = RecordingRPC()
    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: rpc))
    disp = d.display(5)
    assert disp.press("back") is False
    assert disp.press(4) is False
    assert disp.keyevent("wakeup") is False
    assert disp.keyevent(4) is False
    assert disp.long_press("back") is False
    assert disp.long_press(4) is False
    assert rpc.calls == [
        ("pressKey", "back", 5),
        ("pressKeyCode", 4, 0, 5),
        ("pressKey", "wakeup", 5),
        ("pressKeyCode", 4, 0, 5),
        ("longPressKey", "back", 5),
        ("longPressKeyCode", 4, 5),
    ]
    # input -d follows the global input focus and can reach the main IME.
    assert not any(
        call and call[0] == "input" and "-d" in call for call in fake.shell_calls
    )


def test_directed_keys_on_old_apk_raise_upgrade_error_without_shell_fallback(
        d, fake, monkeypatch):
    class OldRPC:
        def pressKey(self, *args):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

        def pressKeyCode(self, *args):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

        def longPressKey(self, *args):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

        def longPressKeyCode(self, *args):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OldRPC()))
    disp = d.display(5)
    for call in (
        lambda: disp.press("back"),
        lambda: disp.press(4),
        lambda: disp.keyevent("back"),
        lambda: disp.keyevent(4),
        lambda: disp.long_press("back"),
        lambda: disp.long_press(4),
    ):
        with pytest.raises(RPCUnknownError, match="upgrade"):
            call()
    assert not any(
        call and call[0] == "input" and "-d" in call for call in fake.shell_calls
    )


def test_get_display_flags_and_focus_isolation(d, fake):
    isolated = (u2.DISPLAY_FLAG_TRUSTED | u2.DISPLAY_FLAG_OWN_FOCUS
                | u2.DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED)
    assert d.display(5).get_display_flags() == isolated
    assert fake.last_rpc("getDisplayFlags") == [5]
    assert d.display(5).is_display_focus_isolated() is True
    assert d.is_display_focus_isolated(5) is True

    # OWN_FOCUS without STEAL_TOP_FOCUS_DISABLED is the state that makes a
    # virtual display steal the main screen's IME focus when its app starts.
    fake.display_flags[5] = u2.DISPLAY_FLAG_TRUSTED | u2.DISPLAY_FLAG_OWN_FOCUS
    assert d.display(5).get_display_flags() == (
        u2.DISPLAY_FLAG_TRUSTED | u2.DISPLAY_FLAG_OWN_FOCUS)
    assert d.display(5).is_display_focus_isolated() is False

    # Unknown display or unavailable flags report -1 and are not isolated.
    assert d.get_display_flags(99) == -1
    assert d.is_display_focus_isolated(99) is False

    for bad_display_id in (-1, True, "5", 1.5):
        with pytest.raises(ValueError, match="display_id"):
            d.get_display_flags(bad_display_id)
        with pytest.raises(ValueError, match="display_id"):
            d.is_display_focus_isolated(bad_display_id)


def test_set_display_ime_policy_warns_when_display_is_not_focus_isolated(d, fake):
    fake.display_flags[5] = u2.DISPLAY_FLAG_TRUSTED | u2.DISPLAY_FLAG_OWN_FOCUS
    with pytest.warns(UserWarning, match="FLAG_STEAL_TOP_FOCUS_DISABLED"):
        assert d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE) is True
    # The policy itself was still applied and acknowledged.
    assert d.get_display_ime_policy(5) == u2.DISPLAY_IME_POLICY_HIDE


def test_set_display_ime_policy_does_not_warn_when_display_is_focus_isolated(d, fake):
    import warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE) is True
    assert caught == []


def test_set_display_ime_policy_tolerates_old_apk_without_get_display_flags(
        d, monkeypatch):
    class OlderRPC:
        def setDisplayImePolicy(self, display_id, policy):
            return True

        def getDisplayFlags(self, display_id):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OlderRPC()))
    assert d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE) is True


def test_get_display_flags_reports_old_apk(d, monkeypatch):
    class OldRPC:
        def getDisplayFlags(self, display_id):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OldRPC()))
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.get_display_flags(5)


def test_display_send_keys_falls_back_to_editable_node(d, fake):
    field = next(node for node in fake.nodes(5)
                 if node.get("resource-id") == PACKAGE + ":id/secondary_input")
    field["focused"] = "false"

    d.display(5).send_keys("fallback")
    assert d.display(5)(resourceId=PACKAGE + ":id/secondary_input").get_text() == "fallback"
    # ACTION_SET_TEXT does not need focus; the fallback field is not clicked,
    # which would steal the main display's keyboard.
    assert fake.last_rpc("click") is None
    assert fake.last_rpc("setText")[0]["displayId"] == 5
    assert fake.last_rpc("setText")[1] == "fallback"


def test_display_send_keys_non_ascii_uses_action_set_text_without_click(d, fake):
    disp = d.display(5)
    disp.send_keys("你好")
    assert disp(className="android.widget.EditText").get_text() == "你好"
    assert fake.rpc_calls_of("sendText") == []
    assert fake.last_rpc("click") is None
    selector, text = fake.last_rpc("setText")
    assert selector["displayId"] == 5
    assert text == "你好"


def test_display_send_keys_control_chars_use_action_set_text(d, fake):
    disp = d.display(5)
    disp.send_keys("a\nb")
    assert disp(className="android.widget.EditText").get_text() == "a\nb"
    assert fake.rpc_calls_of("sendText") == []
    assert fake.last_rpc("click") is None
    assert fake.last_rpc("setText")[1] == "a\nb"


def test_display_send_keys_falls_back_to_action_set_text_when_send_text_fails(
        d, fake, monkeypatch):
    disp = d.display(5)
    monkeypatch.setattr(u2._Device, "send_text", lambda self, text, display_id=0: False)

    assert disp.send_keys("hello") is True
    assert disp(className="android.widget.EditText").get_text() == "hello"
    assert fake.last_rpc("setText")[1] == "hello"
    assert fake.last_rpc("click") is None


def test_display_send_keys_falls_back_when_send_text_rpc_is_missing(
        d, fake, monkeypatch):
    disp = d.display(5)

    def missing_send_text(self, text, display_id=0):
        raise RPCUnknownError("sendText is not supported; upgrade u2.apk")

    monkeypatch.setattr(u2._Device, "send_text", missing_send_text)
    assert disp.send_keys("hello") is True
    assert disp(className="android.widget.EditText").get_text() == "hello"
    assert fake.last_rpc("setText")[1] == "hello"
    assert fake.last_rpc("click") is None


def test_display_swipe_ext_targets_its_display(d, fake):
    disp = d.display(5)
    disp.swipe_ext("up")
    assert fake.last_rpc("swipe") == [360, 640, 360, 63, 55, 5]

    disp.swipe_ext("left", box=(0, 0, 720, 1280))
    assert fake.last_rpc("swipe") == [685, 640, 35, 640, 55, 5]


def test_display_xpath_scroll_to_targets_its_display(d, fake):
    disp = d.display(5)
    assert disp.xpath.scroll_to("Missing", max_swipes=1) is None
    assert fake.last_rpc("swipe") == [360, 640, 360, 320, 55, 5]


def test_display_send_action_uses_directed_rpc_without_switching_ime(d, fake):
    disp = d.display(5)
    assert disp.send_action() is True
    assert fake.last_rpc("sendAction") == [0, 5]
    assert disp.send_action(0) is True
    assert fake.last_rpc("sendAction") == [0, 5]
    assert d.send_action(None, display_id=5) is True
    assert fake.last_rpc("sendAction") == [0, 5]

    for code in ("search", "done", "go", 3, 6, True):
        with pytest.raises(ValueError, match="default editor action"):
            disp.send_action(code)
    assert len(fake.rpc_calls_of("sendAction")) == 3

    assert not any(call[:2] == ["ime", "set"] for call in fake.shell_calls)
    assert fake.broadcasts == []


def test_send_action_default_display_keeps_ime_broadcast(d, fake):
    d.send_action("search")
    assert fake.broadcasts[-1] == ("ADB_KEYBOARD_EDITOR_CODE", {"code": "3"})
    assert fake.rpc_calls_of("sendAction") == []


def test_display_send_action_reports_old_apk(d, monkeypatch):
    class OldRPC:
        def sendAction(self, action, display_id):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OldRPC()))
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.display(5).send_action()


def test_virtual_display_flag_constants_match_display_manager():
    expected = {
        "PUBLIC": 0, "PRESENTATION": 1, "SECURE": 2,
        "OWN_CONTENT_ONLY": 3, "AUTO_MIRROR": 4,
        "CAN_SHOW_WITH_INSECURE_KEYGUARD": 5, "SUPPORTS_TOUCH": 6,
        "ROTATES_WITH_CONTENT": 7, "DESTROY_CONTENT_ON_REMOVAL": 8,
        "SHOULD_SHOW_SYSTEM_DECORATIONS": 9, "TRUSTED": 10,
        "OWN_DISPLAY_GROUP": 11, "ALWAYS_UNLOCKED": 12,
        "TOUCH_FEEDBACK_DISABLED": 13, "OWN_FOCUS": 14,
        "DEVICE_DISPLAY_GROUP": 15, "STEAL_TOP_FOCUS_DISABLED": 16,
        "ALLOWS_CONTENT_MODE_SWITCH": 17,
    }
    for name, bit in expected.items():
        assert getattr(u2, "VIRTUAL_DISPLAY_FLAG_" + name) == 1 << bit


def test_create_virtual_display_defaults(d, fake):
    display_id = d.create_virtual_display()
    assert display_id == 6
    default_flags = (
        u2.VIRTUAL_DISPLAY_FLAG_PUBLIC
        | u2.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY
        | u2.VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH
        | u2.VIRTUAL_DISPLAY_FLAG_ROTATES_WITH_CONTENT
        | u2.VIRTUAL_DISPLAY_FLAG_TRUSTED
        | u2.VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP
        | u2.VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED
        | u2.VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED
        | u2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS
        | u2.VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP
        | u2.VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED
    )
    assert fake.last_rpc("createVirtualDisplay") == [
        "u2", SCREEN_SIZE[0], SCREEN_SIZE[1], 0, default_flags,
        True, False, u2.DISPLAY_IME_POLICY_LOCAL,
    ]
    assert {"id": display_id, "width": SCREEN_SIZE[0],
            "height": SCREEN_SIZE[1]} in d.displays()
    assert d.window_size(display_id) == SCREEN_SIZE
    assert d.get_display_ime_policy(display_id) == u2.DISPLAY_IME_POLICY_LOCAL
    assert d.is_display_focus_isolated(display_id) is True
    assert d.display(display_id).is_display_focus_isolated() is True


def test_create_virtual_display_passes_configuration(d, fake):
    flags = (u2.VIRTUAL_DISPLAY_FLAG_TRUSTED
             | u2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS
             | u2.VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH)
    with pytest.warns(UserWarning, match="STEAL_TOP_FOCUS_DISABLED"):
        display_id = d.create_virtual_display(
            name="test-vd", width=1220, height=2712, dpi=320, flags=flags,
            destroy_content=False, system_decorations=True,
            ime_policy=u2.DISPLAY_IME_POLICY_HIDE)
    assert display_id == 6
    assert fake.last_rpc("createVirtualDisplay") == [
        "test-vd", 1220, 2712, 320, flags, False, True,
        u2.DISPLAY_IME_POLICY_HIDE,
    ]
    assert fake.virtual_displays[display_id]["flags"] == (
        flags | u2.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS)
    assert d.get_display_ime_policy(display_id) == u2.DISPLAY_IME_POLICY_HIDE
    # OWN_FOCUS without STEAL_TOP_FOCUS_DISABLED steals the main focus.
    assert d.is_display_focus_isolated(display_id) is False


def test_create_virtual_display_warns_when_flags_not_focus_isolated(d, fake):
    import warnings
    for flags in (0, u2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS,
                  u2.VIRTUAL_DISPLAY_FLAG_TRUSTED | u2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS):
        with pytest.warns(UserWarning, match="not focus-isolated"):
            d.create_virtual_display(width=100, height=100, flags=flags)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        d.create_virtual_display(width=100, height=100)
    assert caught == []


def test_create_virtual_display_can_skip_ime_policy(d, fake):
    with pytest.warns(UserWarning, match="not focus-isolated"):
        d.create_virtual_display(width=720, height=1280, flags=0, ime_policy=None)
    assert fake.last_rpc("createVirtualDisplay") == [
        "u2", 720, 1280, 0, 0, True, False, -1,
    ]
    # Platform default (FALLBACK_DISPLAY) stays untouched.
    assert d.get_display_ime_policy(6) == u2.DISPLAY_IME_POLICY_FALLBACK_DISPLAY


def test_create_virtual_display_failure_raises(d, monkeypatch):
    class RefusingRPC:
        def createVirtualDisplay(self, *args):
            return -1

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: RefusingRPC()))
    with pytest.raises(RuntimeError, match="create_virtual_display"):
        d.create_virtual_display(width=100, height=100)


def test_create_virtual_display_rejects_invalid_configuration(d, fake):
    with pytest.raises(ValueError, match="name"):
        d.create_virtual_display(name="")
    with pytest.raises(ValueError, match="name"):
        d.create_virtual_display(name="  ")
    with pytest.raises(ValueError, match="name"):
        d.create_virtual_display(name=123)
    for bad in (0, -1, True, "100", 1.5):
        with pytest.raises(ValueError, match="width"):
            d.create_virtual_display(width=bad, height=100)
        with pytest.raises(ValueError, match="height"):
            d.create_virtual_display(width=100, height=bad)
    for bad in (-1, True, "0", 1.5):
        with pytest.raises(ValueError, match="dpi"):
            d.create_virtual_display(width=100, height=100, dpi=bad)
        with pytest.raises(ValueError, match="flags"):
            d.create_virtual_display(width=100, height=100, flags=bad)
    with pytest.raises(ValueError, match="destroy_content"):
        d.create_virtual_display(width=100, height=100, destroy_content=1)
    with pytest.raises(ValueError, match="system_decorations"):
        d.create_virtual_display(width=100, height=100, system_decorations="no")
    for bad in (-1, 3, True, "0"):
        with pytest.raises(ValueError, match="ime_policy"):
            d.create_virtual_display(width=100, height=100, ime_policy=bad)
    assert fake.rpc_calls_of("createVirtualDisplay") == []


def test_resize_virtual_display(d, fake):
    display_id = d.create_virtual_display(width=1220, height=2712)
    assert d.resize_virtual_display(display_id, 720, 1280, 320) is True
    assert fake.last_rpc("resizeVirtualDisplay") == [display_id, 720, 1280, 320]
    assert d.window_size(display_id) == (720, 1280)
    assert d.resize_virtual_display(display_id, 640, 960, 0) is True
    assert fake.last_rpc("resizeVirtualDisplay") == [display_id, 640, 960, 0]
    assert d.resize_virtual_display(99, 100, 100) is False

    for bad in (0, -1, True, "100"):
        with pytest.raises(ValueError, match="width"):
            d.resize_virtual_display(display_id, bad, 100)
        with pytest.raises(ValueError, match="height"):
            d.resize_virtual_display(display_id, 100, bad)
    for bad in (-1, True, "0", 1.5):
        with pytest.raises(ValueError, match="dpi"):
            d.resize_virtual_display(display_id, 100, 100, bad)
    with pytest.raises(ValueError, match="display_id"):
        d.resize_virtual_display(-1, 100, 100)


def test_set_virtual_display_rotation(d, fake):
    display_id = d.create_virtual_display(width=720, height=1280)
    for rotation in (0, 1, 2, 3):
        assert d.set_virtual_display_rotation(display_id, rotation) is True
        assert fake.last_rpc("setVirtualDisplayRotation") == [display_id, rotation]
        assert fake.virtual_displays[display_id]["rotation"] == rotation
    assert d.set_virtual_display_rotation(99, 1) is False

    for bad in (-1, 4, True, "1", 1.0):
        with pytest.raises(ValueError, match="rotation"):
            d.set_virtual_display_rotation(display_id, bad)
    with pytest.raises(ValueError, match="display_id"):
        d.set_virtual_display_rotation(-1, 0)


def test_release_virtual_display(d, fake):
    display_id = d.create_virtual_display(width=720, height=1280)
    assert display_id in [display["id"] for display in d.displays()]
    assert d.release_virtual_display(display_id) is True
    assert fake.last_rpc("releaseVirtualDisplay") == [display_id]
    assert display_id not in [display["id"] for display in d.displays()]
    assert d.release_virtual_display(display_id) is False
    with pytest.raises(ValueError, match="display_id"):
        d.release_virtual_display(-1)


def test_created_virtual_display_works_with_display_handle(d, fake):
    display_id = d.create_virtual_display(width=720, height=1280)
    screen = d.display(display_id)
    screen.click(0.5, 0.5)
    assert fake.last_rpc("click") == [360, 640, 100, display_id]
    screen.app_start(PACKAGE, activity=MAIN_ACTIVITY)
    assert [
        "am", "start", "-a", "android.intent.action.MAIN", "-c",
        "android.intent.category.LAUNCHER", "--display", str(display_id), "-n",
        "%s/%s" % (PACKAGE, MAIN_ACTIVITY),
    ] in fake.shell_calls


def test_virtual_display_rpcs_report_old_apk(d, monkeypatch):
    class OldRPC:
        def _missing(self, *args):
            raise RPCUnknownError("Unknown RPC error: -32601 Method not found")

        createVirtualDisplay = _missing
        resizeVirtualDisplay = _missing
        setVirtualDisplayRotation = _missing
        releaseVirtualDisplay = _missing

    monkeypatch.setattr(u2._Device, "jsonrpc", property(lambda self: OldRPC()))
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.create_virtual_display(width=100, height=100)
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.resize_virtual_display(6, 100, 100)
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.set_virtual_display_rotation(6, 1)
    with pytest.raises(RPCUnknownError, match="upgrade"):
        d.release_virtual_display(6)


def test_display_handle_app_start_adds_display_option(d, fake):
    d.display(5).app_start(PACKAGE, activity=MAIN_ACTIVITY)
    assert [
        "am", "start", "-a", "android.intent.action.MAIN", "-c",
        "android.intent.category.LAUNCHER", "--display", "5", "-n",
        "%s/%s" % (PACKAGE, MAIN_ACTIVITY),
    ] in fake.shell_calls


def test_display_handle_app_start_avoids_monkey_without_activity(d, fake):
    d.display(5).app_start(PACKAGE, use_monkey=True)
    assert not any(call and call[0] == "monkey" for call in fake.shell_calls)
    assert [
        "am", "start", "-a", "android.intent.action.MAIN", "-c",
        "android.intent.category.LAUNCHER", "--display", "5", PACKAGE,
    ] in fake.shell_calls

    d.display(5).app_start(PACKAGE, activity=MAIN_ACTIVITY, use_monkey=True)
    assert not any(call and call[0] == "monkey" for call in fake.shell_calls)
    assert [
        "am", "start", "-a", "android.intent.action.MAIN", "-c",
        "android.intent.category.LAUNCHER", "--display", "5", "-n",
        "%s/%s" % (PACKAGE, MAIN_ACTIVITY),
    ] in fake.shell_calls


@pytest.mark.parametrize("bad_display_id", [-1, True, "5", 1.5])
def test_display_handle_rejects_invalid_display_id(d, bad_display_id):
    with pytest.raises(ValueError, match="display_id"):
        d.display(bad_display_id)
