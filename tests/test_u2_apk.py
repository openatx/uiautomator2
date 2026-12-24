# coding: utf-8
#

import contextlib
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import adbutils
import pytest
from adbutils import FileInfo

from uiautomator2.core import (
    DEFAULT_APK_PATH, FALLBACK_APK_PATH, BasicUiautomatorServer, get_apk_path, launch_uiautomator)

DEVICE_DIR_MODE = 0o040755
DEVICE_FILE_MODE = 0o100644

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"


def file_info(mode: int, size: int, path: str) -> FileInfo:
    exists = mode != 0
    return FileInfo(mode=mode, size=size, mtime=datetime.now() if exists else None, path=path)


@pytest.fixture
def local_apk(tmp_path):
    """Stand-in for the packaged assets/u2.apk, which is not in the repo"""
    path = tmp_path / "u2.apk"
    path.write_bytes(b"apk")

    @contextlib.contextmanager
    def fake_resource(filename):
        assert filename == "assets/u2.apk"
        yield path

    with patch("uiautomator2.core.with_package_resource", fake_resource):
        yield path


@pytest.fixture
def mock_server(local_apk):
    """BasicUiautomatorServer that never talks to a device"""
    mock_dev = Mock()
    with patch.object(BasicUiautomatorServer, "__init__", return_value=None):
        server = BasicUiautomatorServer(None)
    server._dev = mock_dev
    server._device_server_port = 9008
    server._apk_path = DEFAULT_APK_PATH
    return server, mock_dev


class TestGetApkPath:

    def test_default(self, monkeypatch):
        monkeypatch.delenv("U2_APK_PATH", raising=False)
        assert get_apk_path() == "/data/local/tmp/u2.apk"

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("U2_APK_PATH", "/data/local/tmp/u2dir/u2.apk")
        assert get_apk_path() == "/data/local/tmp/u2dir/u2.apk"

    def test_empty_env_falls_back(self, monkeypatch):
        monkeypatch.setenv("U2_APK_PATH", "")
        assert get_apk_path() == DEFAULT_APK_PATH

    def test_init_stores_apk_path(self, monkeypatch):
        """The path is resolved once, before the server starts"""
        monkeypatch.setenv("U2_APK_PATH", "/data/local/tmp/custom/u2.apk")
        with patch.object(BasicUiautomatorServer, "start_uiautomator"):
            server = BasicUiautomatorServer(Mock())
        assert server._apk_path == "/data/local/tmp/custom/u2.apk"


class TestSetupApk:

    def test_directory_is_removed_before_push(self, mock_server):
        """A directory at the apk path makes adb push write into it, so remove it first"""
        server, mock_dev = mock_server
        calls = []
        mock_dev.shell.side_effect = lambda args, **kwargs: calls.append(("shell", list(args)))
        mock_dev.sync.push.side_effect = lambda src, dst, **kwargs: calls.append(("push", dst))
        mock_dev.sync.stat.side_effect = [
            file_info(DEVICE_DIR_MODE, 4096, server._apk_path),
            file_info(0, 0, server._apk_path),
        ]

        server._setup_apk()

        assert calls == [
            ("shell", ["rm", "-rf", "/data/local/tmp/u2.apk"]),
            ("shell", ["mkdir", "-p", "/data/local/tmp"]),
            ("push", "/data/local/tmp/u2.apk"),
        ]

    def test_regular_file_is_not_removed(self, mock_server):
        """Only a directory triggers rm -rf"""
        server, mock_dev = mock_server
        mock_dev.sync.stat.side_effect = [
            file_info(DEVICE_FILE_MODE, 1, server._apk_path),
            file_info(DEVICE_FILE_MODE, 1, server._apk_path),
        ]

        server._setup_apk()

        # only mkdir for the parent, never rm -rf
        assert [c[0][0][0] for c in mock_dev.shell.call_args_list] == ["mkdir"]
        mock_dev.sync.push.assert_called_once()

    def test_up_to_date_file_is_not_pushed(self, mock_server):
        """Same size means the apk is already there, no rm and no push"""
        server, mock_dev = mock_server
        size = 3
        mock_dev.sync.stat.return_value = file_info(DEVICE_FILE_MODE, size, server._apk_path)

        server._setup_apk()

        mock_dev.sync.push.assert_not_called()

    def test_custom_path_used_for_push(self, mock_server, monkeypatch):
        """U2_APK_PATH is honoured by _setup_apk, its parent is created"""
        monkeypatch.setenv("U2_APK_PATH", "/data/local/tmp/other/u2.apk")
        server, mock_dev = mock_server
        server._apk_path = get_apk_path()
        mock_dev.sync.stat.side_effect = [
            file_info(0, 0, server._apk_path),
            file_info(0, 0, server._apk_path),
        ]

        server._setup_apk()

        mock_dev.shell.assert_called_once_with(["mkdir", "-p", "/data/local/tmp/other"])
        assert mock_dev.sync.push.call_args[0][1] == "/data/local/tmp/other/u2.apk"

    def test_failed_push_removes_target_and_retries(self, mock_server):
        """A device-side FAIL is retried once after removing the stale target"""
        server, mock_dev = mock_server
        mock_dev.sync.stat.return_value = file_info(0, 0, server._apk_path)
        mock_dev.sync.push.side_effect = [adbutils.AdbError("FAIL"), None]

        server._setup_apk()

        assert [c[0][1] for c in mock_dev.sync.push.call_args_list] == [
            DEFAULT_APK_PATH, DEFAULT_APK_PATH]
        assert ["rm", "-rf", DEFAULT_APK_PATH] in [
            c[0][0] for c in mock_dev.shell.call_args_list]
        assert server._apk_path == DEFAULT_APK_PATH

    def test_failed_push_falls_back_to_second_path(self, mock_server):
        """When the default path keeps failing, push somewhere else"""
        server, mock_dev = mock_server
        mock_dev.sync.stat.return_value = file_info(0, 0, server._apk_path)
        mock_dev.sync.push.side_effect = [
            adbutils.AdbError("FAIL"), adbutils.AdbError("FAIL"), None]

        server._setup_apk()

        assert server._apk_path == FALLBACK_APK_PATH
        assert [c[0][1] for c in mock_dev.sync.push.call_args_list] == [
            DEFAULT_APK_PATH, DEFAULT_APK_PATH, FALLBACK_APK_PATH]
        assert ["mkdir", "-p", "/data/local/tmp/u2dir"] in [
            c[0][0] for c in mock_dev.shell.call_args_list]

    def test_fallback_path_reuses_existing_apk(self, mock_server):
        """An up-to-date apk at the fallback path does not need pushing"""
        server, mock_dev = mock_server
        size = 3

        def stat(path):
            if path == FALLBACK_APK_PATH:
                return file_info(DEVICE_FILE_MODE, size, path)
            return file_info(0, 0, path)

        mock_dev.sync.stat.side_effect = stat
        mock_dev.sync.push.side_effect = [adbutils.AdbError("FAIL"), adbutils.AdbError("FAIL")]

        server._setup_apk()

        assert server._apk_path == FALLBACK_APK_PATH
        assert mock_dev.sync.push.call_count == 2

    def test_custom_path_failure_is_raised_without_fallback(self, mock_server):
        """An explicit U2_APK_PATH is not silently replaced"""
        server, mock_dev = mock_server
        server._apk_path = "/data/local/tmp/other/u2.apk"
        mock_dev.sync.stat.return_value = file_info(0, 0, server._apk_path)
        mock_dev.sync.push.side_effect = adbutils.AdbError("FAIL")

        with pytest.raises(adbutils.AdbError, match="U2_APK_PATH"):
            server._setup_apk()

        assert server._apk_path == "/data/local/tmp/other/u2.apk"
        assert mock_dev.sync.push.call_count == 2

    def test_transport_error_is_not_retried_as_push_failure(self, mock_server):
        """A missing device surfaces immediately so the caller can reconnect"""
        server, mock_dev = mock_server
        mock_dev.sync.stat.return_value = file_info(0, 0, server._apk_path)
        mock_dev.sync.push.side_effect = adbutils.AdbTimeout("device 'abc' not found")

        with pytest.raises(adbutils.AdbTimeout) as exc_info:
            server._setup_apk()

        assert str(exc_info.value) == "device 'abc' not found"
        assert "U2_APK_PATH" not in str(exc_info.value)
        assert mock_dev.sync.push.call_count == 1
        assert server._apk_path == DEFAULT_APK_PATH

    def test_fallback_transport_error_is_not_wrapped(self, mock_server):
        """A transport failure while pushing the fallback keeps its type"""
        server, mock_dev = mock_server
        mock_dev.sync.stat.return_value = file_info(0, 0, server._apk_path)
        mock_dev.sync.push.side_effect = [
            adbutils.AdbError("FAIL"), adbutils.AdbError("FAIL"), adbutils.AdbTimeout("closed")]

        with pytest.raises(adbutils.AdbTimeout) as exc_info:
            server._setup_apk()

        assert str(exc_info.value) == "closed"
        assert "U2_APK_PATH" not in str(exc_info.value)
        assert server._apk_path == DEFAULT_APK_PATH


class TestLaunchUiautomator:

    def test_default_classpath(self):
        mock_dev = Mock()
        mock_dev.shell.return_value = Mock()
        launch_uiautomator(mock_dev, 9008)
        cmd = mock_dev.shell.call_args[0][0]
        assert "CLASSPATH='/data/local/tmp/u2.apk'" in cmd
        assert "-p 9008" in cmd

    def test_custom_classpath(self):
        """The same custom path that was pushed is used in CLASSPATH"""
        mock_dev = Mock()
        mock_dev.shell.return_value = Mock()
        launch_uiautomator(mock_dev, 9009, "/data/local/tmp/u2 dir/u2.apk")
        cmd = mock_dev.shell.call_args[0][0]
        assert "CLASSPATH='/data/local/tmp/u2 dir/u2.apk'" in cmd
        assert "-p 9009" in cmd


class TestDeviceServerPackage:
    """The client starts the server class by name, the sources must match"""

    def test_launch_class_exists_in_server_sources(self):
        mock_dev = Mock()
        mock_dev.shell.return_value = Mock()
        launch_uiautomator(mock_dev, 9008)
        cmd = mock_dev.shell.call_args[0][0]
        class_name = cmd.split("app_process / ")[1].split(" -p ")[0]
        package, _, cls = class_name.rpartition(".")
        assert package and cls, class_name

        source = SERVER_DIR / "app/src/main/java" / package.replace(".", "/") / (cls + ".java")
        assert source.is_file(), "%s does not exist, update core.launch_uiautomator" % source
        assert "package %s;" % package in source.read_text()

    def test_no_legacy_wetest_package(self):
        """com.wetest.uia2 was renamed to com.github.uiautomator2, keep it that way"""
        offenders = [
            str(path.relative_to(SERVER_DIR))
            for path in SERVER_DIR.rglob("*")
            if path.suffix in (".java", ".gradle", ".xml")
            and "com.wetest" in path.read_text(errors="ignore")
        ]
        assert offenders == []

