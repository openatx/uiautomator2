#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import importlib
import importlib.metadata

import pytest

from uiautomator2 import version as version_module
from uiautomator2.version import __version__


def test_version_matches_installed_metadata():
    """The CLI reports the version uv derives from the git tag."""
    try:
        installed = importlib.metadata.version("uiautomator2")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("uiautomator2 is not installed")
    assert __version__ == installed
    assert __version__ != "0.0.0"


def test_version_falls_back_when_not_installed(monkeypatch):
    """A bare source checkout without an installed distribution reports 0.0.0."""

    def missing(_name):
        raise importlib.metadata.PackageNotFoundError("uiautomator2")

    monkeypatch.setattr(importlib.metadata, "version", missing)
    try:
        importlib.reload(version_module)
        assert version_module.__version__ == "0.0.0"
    finally:
        monkeypatch.undo()
        importlib.reload(version_module)
