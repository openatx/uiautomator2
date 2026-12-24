#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import importlib
import importlib.metadata
import re
from pathlib import Path

import pytest

from uiautomator2 import version as version_module
from uiautomator2.version import __u2_version__, __version__

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"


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


def test_device_server_version_matches_version_file():
    """server/VERSION feeds the apk and the client, they must agree"""
    assert re.fullmatch(r"\d+\.\d+\.\d+", __u2_version__)
    assert (SERVER_DIR / "VERSION").read_text().strip() == __u2_version__


def test_server_version_does_not_follow_git_tags():
    """The apk version comes from server/VERSION, never from this repo's tags"""
    build_gradle = (SERVER_DIR / "app" / "build.gradle").read_text()
    assert "com.gladed.androidgitversion" not in build_gradle
    assert "androidGitVersion.code()" not in build_gradle
    assert "rootProject.file('VERSION')" in build_gradle
