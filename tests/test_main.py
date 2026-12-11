# coding: utf-8

import sys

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
