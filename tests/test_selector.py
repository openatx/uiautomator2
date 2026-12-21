#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from copy import deepcopy
from unittest.mock import Mock, call

import pytest

from uiautomator2._selector import Selector, UiObject
from uiautomator2.exceptions import UiObjectNotFoundError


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


def test_scroll_http_timeout_is_per_call():
    obj, jsonrpc = make_ui_object(20.0)
    scroll = obj.scroll.horizontal
    scroll.forward(steps=10, http_timeout=12.5)
    scroll.backward(steps=20, http_timeout=15)
    scroll.toBeginning(steps=30, max_swipes=3, http_timeout=60)
    scroll.toEnd(steps=40, max_swipes=4, http_timeout=600)
    scroll.forward(steps=10)
    assert jsonrpc.method_calls == [
        call.scrollForward(obj.selector, False, 10, http_timeout=12.5),
        call.scrollBackward(obj.selector, False, 20, http_timeout=15),
        call.scrollToBeginning(obj.selector, False, 3, 30, http_timeout=60),
        call.scrollToEnd(obj.selector, False, 4, 40, http_timeout=600),
        call.scrollForward(obj.selector, False, 10),
    ]


def test_scroll_accepts_max_socket_timeout():
    obj, jsonrpc = make_ui_object(20.0)
    obj.scroll(http_timeout=2_147_483.647)
    assert jsonrpc.scrollForward.call_args.kwargs == {"http_timeout": 2_147_483.647}


@pytest.mark.parametrize("http_timeout, error", [
    (True, TypeError),
    (False, TypeError),
    (0, ValueError),
    (-1, ValueError),
    (float("nan"), ValueError),
    (float("inf"), ValueError),
    (2_147_483.648, ValueError),
    (1e12, ValueError),
    ("10", TypeError),
])
def test_scroll_rejects_invalid_http_timeout(http_timeout, error):
    obj, jsonrpc = make_ui_object(20.0)
    with pytest.raises(error, match="http_timeout"):
        obj.scroll(http_timeout=http_timeout)
    jsonrpc.scrollForward.assert_not_called()


def test_scroll_to_still_validates_selector_fields():
    obj, jsonrpc = make_ui_object(20.0)
    with pytest.raises(ReferenceError, match="unknown"):
        obj.scroll.to(unknown="Target", http_timeout=30)
    jsonrpc.scrollTo.assert_not_called()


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


def make_selector_ui_object(jsonrpc=None, selector=None):
    session = Mock()
    session.wait_timeout = 10
    session.jsonrpc = jsonrpc or Mock()
    return UiObject(session, selector or Selector(text="Parent"))


def test_selector_copy_independence():
    s1 = Selector(text="Login", clickable=True, instance=1)
    s1.child(text="Nested")
    s1.sibling(text="Sibling")
    original_mask = s1["mask"]

    copies = [
        Selector(s1),
        Selector(selector=s1),
        s1.clone(),
        deepcopy(s1),
    ]
    for copied in copies:
        assert copied["text"] == "Login"
        assert copied["clickable"] is True
        assert copied["instance"] == 1
        assert copied["mask"] == original_mask
        copied["text"] = "Logout"
        copied.child(text="Button")
        assert copied["text"] == "Logout"
        assert copied["childOrSiblingSelector"][-1]["text"] == "Button"

    assert s1["text"] == "Login"
    assert s1["mask"] == original_mask
    assert s1["childOrSibling"] == ["child", "sibling"]
    assert [s["text"] for s in s1["childOrSiblingSelector"]] == ["Nested", "Sibling"]


def test_selector_copy_kwargs_override():
    s1 = Selector(text="Login", clickable=True)
    s2 = Selector(s1, text="Logout")
    s3 = Selector(selector=s1, className="android.widget.Button")
    assert s2["text"] == "Logout"
    assert s2["clickable"] is True
    assert s3["text"] == "Login"
    assert s3["className"] == "android.widget.Button"
    assert s1["text"] == "Login"
    assert "className" not in s1


def test_selector_child_and_sibling_accept_selector():
    parent = Selector(text="Parent")
    child = Selector(text="Child")
    sibling = Selector(text="Sibling")

    parent.child(child).sibling(sibling)
    assert parent["childOrSibling"] == ["child", "sibling"]
    assert [s["text"] for s in parent["childOrSiblingSelector"]] == ["Child", "Sibling"]

    # Nested selector copies must not be aliased
    child["text"] = "Changed"
    sibling["text"] = "Changed"
    assert parent["childOrSiblingSelector"][0]["text"] == "Child"
    assert parent["childOrSiblingSelector"][1]["text"] == "Sibling"


def test_selector_rejects_non_selector():
    with pytest.raises(TypeError):
        Selector("invalid")
    with pytest.raises(TypeError):
        Selector(selector="invalid")
    with pytest.raises(TypeError):
        Selector(text="Parent").child("invalid")
    with pytest.raises(TypeError):
        Selector(text="Parent").sibling("invalid")


def test_uiobject_child_accepts_selector_without_mutating_input():
    obj = make_selector_ui_object()
    child = Selector(text="Child", clickable=True)
    original_mask = child["mask"]

    result = obj.child(child)
    assert result.selector["text"] == "Parent"
    assert result.selector["childOrSiblingSelector"][0]["text"] == "Child"
    assert obj.selector["childOrSiblingSelector"] == []
    assert child["mask"] == original_mask
    assert child["childOrSibling"] == []


def test_uiobject_right_accepts_selector():
    jsonrpc = Mock()
    jsonrpc.objInfo.return_value = {
        "bounds": {"left": 0, "top": 0, "right": 100, "bottom": 100}
    }
    jsonrpc.objInfoOfAllInstances.return_value = [
        {"bounds": {"left": 200, "top": 0, "right": 300, "bottom": 100}},
    ]
    obj = make_selector_ui_object(jsonrpc=jsonrpc)
    target = Selector(text="Target")

    result = obj.right(target)
    assert isinstance(result, UiObject)
    assert obj.selector["text"] == "Parent"
    assert target == Selector(text="Target")
    assert result.selector["text"] == "Target"
    assert result.selector["instance"] == 0
    jsonrpc.objInfoOfAllInstances.assert_called_once_with(target)

    jsonrpc.objInfoOfAllInstances.return_value = [
        {"bounds": {"left": 200, "top": 200, "right": 300, "bottom": 300}},
    ]
    assert obj.right(Selector(text="Missing")) is None


def test_uiobject_drag_to_accepts_selector():
    jsonrpc = Mock()
    jsonrpc.waitForExists.return_value = True
    jsonrpc.dragTo.return_value = True
    obj = make_selector_ui_object(jsonrpc=jsonrpc, selector=Selector(text="Source"))
    target = Selector(text="Target")

    assert obj.drag_to(target) is True
    jsonrpc.dragTo.assert_called_once_with(obj.selector, target, 100)
    assert obj.selector["text"] == "Source"
    assert target["text"] == "Target"
