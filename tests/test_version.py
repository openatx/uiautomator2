#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import importlib.metadata

import pytest

from uiautomator2.version import __version__


def test_version_matches_installed_metadata():
    """The CLI reports the version uv derives from the git tag."""
    try:
        installed = importlib.metadata.version("uiautomator2")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("uiautomator2 is not installed")
    assert __version__ == installed
    assert __version__ != "0.0.0"
