#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from unittest.mock import Mock, call

import pytest

from uiautomator2._selector import Selector, UiObject


def make_ui_object(wait_timeout):
    session = Mock()
    session.wait_timeout = wait_timeout
    session.jsonrpc.waitUntilGone.return_value = True
    return UiObject(session, Selector(text="Settings")), session.jsonrpc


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
