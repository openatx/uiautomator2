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


def test_fling_and_scroll_accept_horizontal():
    # Covers all four `horizontal` calls shown in README.md.
    obj, jsonrpc = make_ui_object(20.0)
    obj.fling.horizontal.forward()
    obj.fling.horizontal.toBeginning(max_swipes=1000)
    obj.scroll.horizontal.forward(steps=100)
    obj.scroll.horizontal.toBeginning(steps=100, max_swipes=1000)
    assert jsonrpc.flingForward.call_args == call(obj.selector, False)
    assert jsonrpc.flingToBeginning.call_args == call(
        obj.selector, False, 1000)
    assert jsonrpc.scrollForward.call_args == call(obj.selector, False, 100)
    assert jsonrpc.scrollToBeginning.call_args == call(
        obj.selector, False, 1000, 100)


def test_action_proxy_rejects_unknown_prop():
    obj, _ = make_ui_object(20.0)
    with pytest.raises(ValueError):
        obj.fling.diagonal


def test_fling_to_rejects_unsupported_action():
    obj, jsonrpc = make_ui_object(20.0)
    with pytest.raises(ValueError, match="use scroll.to instead"):
        obj.fling.to(text="Target")
    jsonrpc.flingForward.assert_not_called()
    jsonrpc.flingBackward.assert_not_called()
    jsonrpc.flingToBeginning.assert_not_called()
    jsonrpc.flingToEnd.assert_not_called()


def test_fling_rejects_unsupported_action_on_call():
    obj, jsonrpc = make_ui_object(20.0)
    fling = obj.fling
    fling.action = "to"
    with pytest.raises(ValueError, match="unsupported fling action 'to'"):
        fling()
    jsonrpc.flingForward.assert_not_called()
    jsonrpc.flingBackward.assert_not_called()
    jsonrpc.flingToBeginning.assert_not_called()
    jsonrpc.flingToEnd.assert_not_called()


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


def test_exists_with_instance_uses_count_not_exist():
    """exist() drops the instance for flat selectors, count() keeps it (#1241).

    The device answers exist() from a BySelector, which cannot carry
    instance, so instance=1 of a single match came back True. count() goes
    through UiSelector and respects the instance, so it decides instead.
    """
    session = Mock()
    session.wait_timeout = 0
    obj = UiObject(session, Selector(resourceId="app:id/row", instance=1))
    jsonrpc = session.jsonrpc
    jsonrpc.exist.return_value = True  # the lie the device tells
    jsonrpc.count.return_value = 1

    assert bool(obj.exists) is True
    jsonrpc.count.assert_called_once_with(obj.selector)

    jsonrpc.count.reset_mock()
    jsonrpc.count.return_value = 0
    assert bool(obj.exists) is False
    # exist() must never be consulted while the selector has an instance,
    # even though the device would have answered True both times
    jsonrpc.exist.assert_not_called()


def test_exists_without_instance_still_uses_exist():
    obj, jsonrpc = make_ui_object(20.0)
    jsonrpc.exist.return_value = True

    assert bool(obj.exists) is True
    jsonrpc.exist.assert_called_once_with(obj.selector)
    jsonrpc.count.assert_not_called()


def test_exists_child_selector_with_instance_uses_count():
    """instance inside a chain: the child level pins the instance."""
    session = Mock()
    session.wait_timeout = 0
    obj = UiObject(session, Selector(text="Parent").child(text="Cell", instance=2))
    jsonrpc = session.jsonrpc
    jsonrpc.exist.return_value = True
    jsonrpc.count.return_value = 0

    assert bool(obj.exists) is False
    jsonrpc.count.assert_called_once_with(obj.selector)


def test_exists_string_selector_from_child_by_xxx_falls_back_to_exist():
    """child_by_xxx returns a handle string; there is nothing to re-check."""
    obj, jsonrpc = make_ui_object(20.0)
    obj.selector = "ui-object-handle"
    jsonrpc.exist.return_value = True

    assert bool(obj.exists) is True
    jsonrpc.exist.assert_called_once_with("ui-object-handle")


def make_counted_ui_object(count):
    session = Mock()
    session.jsonrpc.count.return_value = count
    return UiObject(session, Selector(text="OK")), session.jsonrpc


def test_getitem_negative_index_counts_from_the_end():
    obj, _ = make_counted_ui_object(3)
    assert obj[-1].selector["instance"] == 2
    assert obj[-3].selector["instance"] == 0


def test_getitem_negative_index_past_the_count_raises_index_error():
    # obj[-4] with 3 matches must fail like a list, and also under python -O
    obj, _ = make_counted_ui_object(3)
    with pytest.raises(IndexError, match="index -4 is out of range, 3 elements match"):
        obj[-4]


def test_getitem_negative_index_without_matches_raises_index_error():
    obj, _ = make_counted_ui_object(0)
    with pytest.raises(IndexError):
        obj[-1]


def test_getitem_negative_index_counts_child_matches_without_pinned_instance():
    # d(text="Parent").child(text="Cell", instance=1)[-1] must count every
    # matching child, not only the ones from instance=1 on.
    session = Mock()
    session.jsonrpc.count.side_effect = lambda selector: (
        0 if selector["childOrSiblingSelector"][-1].get("instance") is not None
        else 3)
    obj = UiObject(session,
                   Selector(text="Parent").child(text="Cell", instance=1))

    assert obj[-1].selector["childOrSiblingSelector"][-1]["instance"] == 2
