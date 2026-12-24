# coding: utf-8

import sys
from unittest.mock import Mock

import pytest

import uiautomator2.__main__ as cli


@pytest.fixture
def init_args(monkeypatch):
    calls = []
    for command in cli._commands:
        if command["command"] == "init":
            monkeypatch.setitem(command, "action", calls.append)
    monkeypatch.setattr(cli, "enable_pretty_logging", lambda: None)
    return calls


@pytest.mark.parametrize("argv", [
    ["--serial", "bff1234", "init"],
    ["-s", "bff1234", "init"],
    ["init", "--serial", "bff1234"],
    ["init", "-s", "bff1234"],
])
def test_init_uses_the_given_serial(monkeypatch, init_args, argv):
    # the README passes --serial before the subcommand, and init also accepts it after
    monkeypatch.setattr(sys, "argv", ["uiautomator2"] + argv)
    cli.main()
    assert init_args[0].serial == "bff1234"


def test_init_without_serial(monkeypatch, init_args):
    monkeypatch.setattr(sys, "argv", ["uiautomator2", "init"])
    cli.main()
    assert init_args[0].serial is None
    assert init_args[0].serial_optional is None


def test_init_accepts_the_positional_serial(monkeypatch, init_args):
    # `uiautomator2 init <serial>` is the older form and must keep working
    monkeypatch.setattr(sys, "argv", ["uiautomator2", "init", "bff1234"])
    cli.main()
    assert init_args[0].serial is None
    assert init_args[0].serial_optional == "bff1234"


@pytest.mark.parametrize("argv", [
    ["--serial", "bff1234", "init", "other"],
    ["init", "--serial", "bff1234", "other"],
])
def test_init_prefers_the_serial_flag_over_the_positional_serial(monkeypatch, init_args, argv):
    # the explicit flag wins when both forms are given
    monkeypatch.setattr(sys, "argv", ["uiautomator2"] + argv)
    cli.main()
    assert init_args[0].serial == "bff1234"
    assert init_args[0].serial_optional == "other"


def test_purge_removes_only_fallback_apk_file(monkeypatch):
    dev = Mock()
    monkeypatch.setattr(cli.adbutils.adb, "device", lambda serial: dev)
    cli.cmd_purge(Mock(serial="bff1234"))
    commands = [c[0][0] for c in dev.shell.call_args_list]
    assert ["rm", "-f", "/data/local/tmp/u2dir/u2.apk"] in commands
    assert ["rmdir", "/data/local/tmp/u2dir"] in commands
    assert ["rm", "-rf", "/data/local/tmp/u2dir"] not in commands
