#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from unittest.mock import Mock, call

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
