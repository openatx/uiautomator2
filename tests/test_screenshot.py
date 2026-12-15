# coding: utf-8

import base64
import io
from unittest.mock import Mock

import pytest
from PIL import Image

from uiautomator2 import _Device
from uiautomator2._proto import HTTP_TIMEOUT
from uiautomator2.core import HTTPResponse


def make_device(jsonrpc_result=None):
    """Build a _Device without a real adb connection."""
    dev = object.__new__(_Device)
    dev._dev = Mock()
    dev._dev.screenshot.return_value = Image.new("RGB", (8, 8), (10, 20, 30))
    dev.jsonrpc_call = Mock(return_value=jsonrpc_result)
    dev.http_get = Mock(return_value=HTTPResponse(make_png_bytes()))
    return dev


def make_jpeg_base64():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def make_png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


def test_screenshot_default_quality_is_80():
    dev = make_device(make_jpeg_base64())

    image = dev.screenshot()

    assert image.size == (8, 8)
    dev.jsonrpc_call.assert_called_once_with("takeScreenshot", (1, 80),
                                             HTTP_TIMEOUT)
    dev.http_get.assert_not_called()
    dev._dev.screenshot.assert_not_called()


def test_screenshot_quality_is_forwarded():
    dev = make_device(make_jpeg_base64())

    dev.screenshot(quality=100)

    dev.jsonrpc_call.assert_called_once_with("takeScreenshot", (1, 100),
                                             HTTP_TIMEOUT)
    dev.http_get.assert_not_called()


def test_screenshot_quality_none_uses_server_png():
    dev = make_device()

    image = dev.screenshot(quality=None)

    assert image.size == (8, 8)
    dev.http_get.assert_called_once_with("/screenshot/0", timeout=HTTP_TIMEOUT)
    # no JPEG request and no adb screencap
    dev.jsonrpc_call.assert_not_called()
    dev._dev.screenshot.assert_not_called()


def test_screenshot_explicit_display_uses_adb_even_with_quality():
    dev = make_device()

    dev.screenshot(display_id=2, quality=90)

    dev.jsonrpc_call.assert_not_called()
    dev.http_get.assert_not_called()
    dev._dev.screenshot.assert_called_once_with(display_id=2)


def test_screenshot_explicit_display_uses_adb_without_quality():
    dev = make_device()

    dev.screenshot(display_id=0, quality=None)

    dev.jsonrpc_call.assert_not_called()
    dev.http_get.assert_not_called()
    dev._dev.screenshot.assert_called_once_with(display_id=0)


def test_screenshot_falls_back_to_adb_when_server_returns_none():
    dev = make_device(None)

    image = dev.screenshot()

    assert image.size == (8, 8)
    dev._dev.screenshot.assert_called_once_with(display_id=0)


@pytest.mark.parametrize("quality", [0, -1, 101])
def test_screenshot_rejects_quality_out_of_range(quality):
    dev = make_device()

    with pytest.raises(ValueError, match="quality must be between 1 and 100"):
        dev.screenshot(quality=quality)

    dev.jsonrpc_call.assert_not_called()
    dev.http_get.assert_not_called()
    dev._dev.screenshot.assert_not_called()
