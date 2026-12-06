#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from unittest.mock import Mock, call, patch

import pytest

from uiautomator2._selector import Selector, UiObject
from uiautomator2.exceptions import RPCUnknownError, UiObjectNotFoundError


def make_ui_object(wait_timeout):
    session = Mock()
    session.wait_timeout = wait_timeout
    session.jsonrpc.waitUntilGone.return_value = True
    return UiObject(session, Selector(text="Settings")), session.jsonrpc


def make_not_found_error():
    return UiObjectNotFoundError({
        "code": -32002,
        "message": "uiautomator.UiObjectNotFoundException",
    })


def test_info_retries_stale_object_exception():
    obj, jsonrpc = make_ui_object(20.0)
    error = RPCUnknownError("Unknown RPC error: -32001 StaleObjectException")
    info = {"bounds": {"left": 0, "top": 0, "right": 10, "bottom": 10}}
    jsonrpc.objInfo.side_effect = [error, info]

    with patch("uiautomator2._selector.time.sleep") as sleep:
        assert obj.info == info

    assert jsonrpc.objInfo.call_count == 2
    sleep.assert_called_once_with(0.1)


def test_info_does_not_retry_other_rpc_errors():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.objInfo.side_effect = RPCUnknownError("Unknown RPC error: other")

    with patch("uiautomator2._selector.time.sleep") as sleep:
        with pytest.raises(RPCUnknownError, match="other"):
            obj.info

    assert jsonrpc.objInfo.call_count == 1
    sleep.assert_not_called()


def test_info_reraises_stale_object_after_three_attempts():
    obj, jsonrpc = make_ui_object(20.0)
    error = RPCUnknownError("Unknown RPC error: -32001 StaleObjectException")
    jsonrpc.objInfo.side_effect = [error, error, error]

    with patch("uiautomator2._selector.time.sleep") as sleep:
        with pytest.raises(RPCUnknownError, match="StaleObjectException"):
            obj.info

    assert jsonrpc.objInfo.call_count == 3
    assert sleep.call_count == 2


def test_wait_gone_zero_timeout_does_not_use_device_default():
    # timeout=0 must mean "check once", not "block for the device default"
    obj, jsonrpc = make_ui_object(20.0)
    assert obj.wait_gone(timeout=0) is True
    assert jsonrpc.waitUntilGone.call_args == call(obj.selector,
                                                  0,
                                                  http_timeout=10)
    assert jsonrpc.waitUntilGone.call_count == 1


def test_wait_gone_none_uses_device_default():
    obj, jsonrpc = make_ui_object(20.0)
    assert obj.wait_gone() is True
    assert jsonrpc.waitUntilGone.call_args == call(obj.selector,
                                                  20000,
                                                  http_timeout=30)


def test_wait_gone_positive_timeout_overrides_device_default():
    obj, jsonrpc = make_ui_object(20.0)
    assert obj.wait_gone(timeout=2.5) is True
    assert jsonrpc.waitUntilGone.call_args == call(obj.selector,
                                                  2500,
                                                  http_timeout=12.5)


def test_fling_forwards_by_default():
    obj, jsonrpc = make_ui_object(20.0)
    assert obj.fling() is jsonrpc.flingForward.return_value
    assert jsonrpc.flingForward.call_args == call(obj.selector, True)


def test_fling_horizontal_and_to_end():
    obj, jsonrpc = make_ui_object(20.0)
    obj.fling.horiz.toEnd(max_swipes=3)
    assert jsonrpc.flingToEnd.call_args == call(obj.selector, False, 3)


def test_scroll_forwards_and_backwards():
    obj, jsonrpc = make_ui_object(20.0)
    obj.scroll.vert.forward(steps=10)
    obj.scroll.vertically.backward(steps=20)
    assert jsonrpc.scrollForward.call_args == call(obj.selector, True, 10)
    assert jsonrpc.scrollBackward.call_args == call(obj.selector, True, 20)


def test_scroll_to_selector():
    obj, jsonrpc = make_ui_object(20.0)
    obj.scroll.horizental.to(text="Target")
    selector = jsonrpc.scrollTo.call_args.args[1]
    assert isinstance(selector, Selector)
    assert selector["text"] == "Target"
    assert jsonrpc.scrollTo.call_args.args[0] == obj.selector
    assert jsonrpc.scrollTo.call_args.args[2] is False


def test_action_proxy_rejects_unknown_prop():
    obj, _ = make_ui_object(20.0)
    with pytest.raises(ValueError):
        obj.fling.diagonal


def test_child_by_text_scroll_search_missing_exists_is_false():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.childByText.side_effect = make_not_found_error()

    child = obj.child_by_text("Missing", allow_scroll_search=True)

    assert not child.exists
    assert child.exists(timeout=1) is False
    assert jsonrpc.childByText.call_args.args[3] is True


def test_child_by_description_scroll_search_missing_exists_is_false():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.childByDescription.side_effect = make_not_found_error()

    child = obj.child_by_description("Missing", allow_scroll_search=True)

    assert not child.exists


def test_child_by_text_without_scroll_search_still_raises():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.childByText.side_effect = make_not_found_error()

    with pytest.raises(UiObjectNotFoundError):
        obj.child_by_text("Missing")


def test_child_by_text_scroll_search_disabled_still_raises():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.childByText.side_effect = make_not_found_error()

    with pytest.raises(UiObjectNotFoundError):
        obj.child_by_text("Missing", allow_scroll_search=False)


def test_child_by_text_scroll_search_found_uses_returned_selector():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.childByText.return_value = "ui-object-handle"
    jsonrpc.exist.return_value = True

    child = obj.child_by_text("Settings", allow_scroll_search=True)

    assert child.exists
    assert child.selector == "ui-object-handle"
