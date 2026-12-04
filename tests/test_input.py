#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Tests for input method functionality"""

import logging
from unittest.mock import Mock, patch

import pytest

from uiautomator2._input import InputMethodMixIn
from uiautomator2.exceptions import AdbBroadcastError
from uiautomator2.version import __u2_version__

IME_ID = 'com.github.uiautomator2/.AdbKeyboard'


class MockInputMethodMixIn(InputMethodMixIn):
    """Mock implementation for testing"""
    
    def __init__(self, *, ime_installed=True, ime_version=__u2_version__):
        self._adb_device = Mock()
        self._jsonrpc = Mock()
        self._broadcast_calls = []
        self._shell_calls = []
        self._ime_installed = ime_installed
        self._current_ime = 'com.android.internal/.LatinIME'
        self._adb_device.app_info.return_value = Mock(version_name=ime_version)
    
    @property
    def adb_device(self):
        return self._adb_device
    
    @property 
    def jsonrpc(self):
        return self._jsonrpc
    
    def shell(self, args):
        """Mock shell method"""
        self._shell_calls.append(args)
        result = Mock()
        if args[:2] == ['ime', 'list']:
            result.output = IME_ID if self._ime_installed else ''
        elif args[:2] == ['settings', 'get']:
            result.output = self._current_ime
        else:
            result.output = ''
        if args[:2] == ['ime', 'set']:
            self._current_ime = IME_ID
        return result
    
    def _broadcast(self, action, extras=None):
        """Mock broadcast method"""
        from uiautomator2._input import BORADCAST_RESULT_OK, BroadcastResult
        self._broadcast_calls.append((action, extras or {}))
        return BroadcastResult(BORADCAST_RESULT_OK, "success")
    
    def __call__(self, **kwargs):
        """Mock selector call for fallback"""
        if not hasattr(self, '_mock_element'):
            self._mock_element = Mock()
            self._mock_element.set_text = Mock(return_value=True)
        return self._mock_element


def test_set_input_ime_installs_missing_ime():
    """Test that a missing IME is installed before enabling it"""
    mock_input = MockInputMethodMixIn(ime_installed=False)
    setup_calls = []

    def fake_setup_ime():
        setup_calls.append(True)
        mock_input._ime_installed = True

    mock_input._setup_ime = fake_setup_ime

    mock_input.set_input_ime()

    assert setup_calls == [True]
    assert ['ime', 'enable', IME_ID] in mock_input._shell_calls
    assert ['ime', 'set', IME_ID] in mock_input._shell_calls


def test_set_input_ime_reinstalls_on_version_mismatch():
    """Test that a stale installed APK is replaced when its version differs"""
    mock_input = MockInputMethodMixIn(ime_version='0.4.0')
    setup_calls = []

    mock_input._setup_ime = lambda: setup_calls.append(True)

    mock_input.set_input_ime()

    assert setup_calls == [True]
    assert ['ime', 'set', IME_ID] in mock_input._shell_calls


def test_send_keys_hides_keyboard_when_using_custom_ime():
    """Test that send_keys hides keyboard after successful input with custom IME"""
    mock_input = MockInputMethodMixIn()
    
    # Test successful send_keys with custom IME
    result = mock_input.send_keys("hello world")
    
    # Should return True for successful operation
    assert result is True
    
    # Check broadcast calls - should have both input and hide calls
    broadcast_calls = mock_input._broadcast_calls
    assert len(broadcast_calls) >= 2
    
    # First call should be for input
    assert broadcast_calls[0][0] == "ADB_KEYBOARD_INPUT_TEXT"
    assert "text" in broadcast_calls[0][1]
    
    # Last call should be for hiding keyboard
    assert broadcast_calls[-1][0] == "ADB_KEYBOARD_HIDE"
    assert broadcast_calls[-1][1] == {}


def test_send_keys_fallback_does_not_hide_keyboard():
    """Test that send_keys fallback to set_text does not hide keyboard"""
    mock_input = MockInputMethodMixIn()
    
    # Mock the _must_broadcast to raise AdbBroadcastError for input text
    def failing_must_broadcast(action, extras=None):
        if action == "ADB_KEYBOARD_INPUT_TEXT":
            raise AdbBroadcastError("Simulated failure for input text")
        # Should not reach here (keyboard hide) in fallback mode
        raise AdbBroadcastError(f"Unexpected broadcast call: {action}")
    
    mock_input._must_broadcast = failing_must_broadcast
    
    # Test fallback behavior
    with patch('warnings.warn'):  # Suppress warning output
        result = mock_input.send_keys("hello world")
    
    # Should return the result from set_text (True in our mock)
    assert result is True
    
    # The element's set_text should have been called
    mock_element = mock_input(focused=True)
    assert mock_element.set_text.called
    mock_element.set_text.assert_called_with("hello world")


def test_hide_keyboard_method():
    """Test the hide_keyboard method directly"""
    mock_input = MockInputMethodMixIn()
    
    mock_input.hide_keyboard()
    
    # Should have made broadcast call for hiding
    broadcast_calls = mock_input._broadcast_calls
    assert len(broadcast_calls) >= 1
    assert broadcast_calls[-1][0] == "ADB_KEYBOARD_HIDE"
    assert broadcast_calls[-1][1] == {}

class ClipboardDevice:
    """Mock device whose clipboard goes through the jsonrpc calls"""

    def __init__(self, clipboard):
        self._clipboard = clipboard
        self.field_text = ""
        self.pasted = []
        self.jsonrpc = Mock()
        self.jsonrpc.getClipboard.side_effect = lambda: self._clipboard
        self.jsonrpc.setClipboard.side_effect = self._set_clipboard
        self.jsonrpc.getText.side_effect = lambda selector: self.field_text
        self.jsonrpc.pasteClipboard.side_effect = self._paste

    def _set_clipboard(self, label, text):
        self._clipboard = text

    def _paste(self):
        self.pasted.append(self._clipboard)
        self.field_text += self._clipboard or ""

    @property
    def clipboard(self):
        return self.jsonrpc.getClipboard()

    @clipboard.setter
    def clipboard(self, text):
        self.jsonrpc.setClipboard(None, text)


@pytest.mark.parametrize("previous", ["copied before", None])
def test_send_keys_restores_clipboard(previous):
    from uiautomator2 import _Device
    d = ClipboardDevice(previous)
    _Device.send_keys(d, "secret 1234")
    assert d.pasted == ["secret 1234"]
    assert d.clipboard == (previous or "")


def test_send_keys_restores_clipboard_when_paste_fails():
    from uiautomator2 import _Device
    d = ClipboardDevice("copied before")
    d.jsonrpc.pasteClipboard.side_effect = RuntimeError("paste failed")
    with pytest.raises(RuntimeError):
        _Device.send_keys(d, "secret 1234")
    assert d.clipboard == "copied before"


def test_send_keys_waits_for_paste_to_reach_the_field():
    from uiautomator2 import _Device
    d = ClipboardDevice("copied before")
    reads = 0

    def get_text(selector):
        nonlocal reads
        reads += 1
        return "" if reads == 1 else d.field_text

    d.jsonrpc.getText.side_effect = get_text
    _Device.send_keys(d, "secret 1234")
    assert reads >= 2
    assert d.clipboard == "copied before"


def test_send_keys_does_not_raise_when_clipboard_restore_fails(caplog):
    from uiautomator2 import _Device
    d = ClipboardDevice("copied before")

    def set_clipboard(label, text):
        if text == "copied before":
            raise RuntimeError("restore failed")
        d._clipboard = text

    d.jsonrpc.setClipboard.side_effect = set_clipboard
    with caplog.at_level(logging.WARNING, logger="uiautomator2"):
        _Device.send_keys(d, "secret 1234")
    assert d.pasted == ["secret 1234"]
    assert d.clipboard == "secret 1234"
    assert "restore clipboard failed" in caplog.text
