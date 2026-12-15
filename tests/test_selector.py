# coding: utf-8
#

from copy import deepcopy
from unittest.mock import Mock

import pytest

from uiautomator2 import Selector
from uiautomator2._selector import UiObject


def make_ui_object(jsonrpc=None, selector=None):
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
    obj = make_ui_object()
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
    jsonrpc.count.return_value = 1
    jsonrpc.objInfo.side_effect = [
        {"bounds": {"left": 0, "top": 0, "right": 100, "bottom": 100}},
        {"bounds": {"left": 200, "top": 0, "right": 300, "bottom": 100}},
    ]
    obj = make_ui_object(jsonrpc=jsonrpc)
    target = Selector(text="Target")

    result = obj.right(target)
    assert isinstance(result, UiObject)
    assert obj.selector["text"] == "Parent"
    assert target == Selector(text="Target")

    jsonrpc.objInfo.side_effect = [
        {"bounds": {"left": 0, "top": 0, "right": 100, "bottom": 100}},
        {"bounds": {"left": 200, "top": 200, "right": 300, "bottom": 300}},
    ]
    assert obj.right(Selector(text="Missing")) is None


def test_uiobject_drag_to_accepts_selector():
    jsonrpc = Mock()
    jsonrpc.waitForExists.return_value = True
    jsonrpc.dragTo.return_value = True
    obj = make_ui_object(jsonrpc=jsonrpc, selector=Selector(text="Source"))
    target = Selector(text="Target")

    assert obj.drag_to(target) is True
    jsonrpc.dragTo.assert_called_once_with(obj.selector, target, 100)
    assert obj.selector["text"] == "Source"
    assert target["text"] == "Target"
