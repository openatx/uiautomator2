# coding: utf-8
#

import sys
import threading
import time

import pytest
from PIL import Image

from uiautomator2 import utils


def test_list2cmdline():
    testdata = [
        [("echo", "hello"), "echo hello"],
        [("echo", "hello&world"), "echo 'hello&world'"],
        [("What's", "your", "name?"), """'What'"'"'s' your 'name?'"""],
        ["echo hello", "echo hello"],
    ]
    for args, expect in testdata:
        cmdline = utils.list2cmdline(args)
        assert cmdline == expect, "Args: %s, Expect: %s, Got: %s" % (args, expect, cmdline)


def test_inject_call():
    def foo(a, b, c=2):
        return a*100+b*10+c
    
    ret = utils.inject_call(foo, a=2, b=4)
    assert ret == 242

    with pytest.raises(TypeError):
        utils.inject_call(foo, 2)


def test_threadsafe_wrapper():
    class A:
        n = 0

        @utils.thread_safe_wrapper
        def call(self):
            v = self.n
            time.sleep(.5)
            self.n = v + 1
    
    a = A()
    th1 = threading.Thread(name="th1", target=a.call)
    th2 = threading.Thread(name="th2", target=a.call)
    th1.start()
    th2.start()
    th1.join()
    th2.join()
    
    assert 2 == a.n


def test_is_version_compatiable():
    assert utils.is_version_compatiable("1.0.0", "1.0.0")
    assert utils.is_version_compatiable("1.0.0", "1.0.1")
    assert utils.is_version_compatiable("1.0.0", "1.2.0")
    assert utils.is_version_compatiable("1.0.1", "1.1.0")

    assert not utils.is_version_compatiable("1.0.1", "2.1.0")
    assert not utils.is_version_compatiable("1.3.1", "1.3.0")
    assert not utils.is_version_compatiable("1.3.1", "1.2.0")
    assert not utils.is_version_compatiable("1.3.1", "1.2.2")


def test_naturalsize():
    assert utils.natualsize(1) == "0.0 KB"
    assert utils.natualsize(1024) == "1.0 KB"
    assert utils.natualsize(1<<20) == "1.0 MB"
    assert utils.natualsize(1<<30) == "1.0 GB"


def test_image_convert():
    im = Image.new("RGB", (100, 100))
    im2 = utils.image_convert(im, "pillow")
    assert isinstance(im2, Image.Image)
    
    with pytest.raises(ValueError):
        utils.image_convert(im, "unknown")


def test_depreacated():
    @utils.deprecated("use bar instead")
    def foo():
        pass

    with pytest.warns(DeprecationWarning):
        foo()


def test_with_package_resource():
    with utils.with_package_resource("assets/sync.sh") as asset_path:
        assert asset_path.exists()
        assert asset_path.is_file()
        assert asset_path.name == "sync.sh"
    
    # Test that the context manager works properly
    with pytest.raises(FileNotFoundError):
        with utils.with_package_resource("nonexistent_file.xyz") as _:
            pass


def test_with_package_resource_next_to_the_program(tmp_path, monkeypatch):
    # a pyinstaller or nuitka build ships the assets/ folder made by copy-assets
    # next to its executable, and may be started from any directory
    program_dir = tmp_path / "dist"
    (program_dir / "assets").mkdir(parents=True)
    program = program_dir / "myapp"
    program.write_bytes(b"")
    asset = program_dir / "assets" / "only-next-to-the-program.bin"
    asset.write_bytes(b"asset")
    monkeypatch.setattr(sys, "argv", [str(program)])
    monkeypatch.chdir(tmp_path)

    with utils.with_package_resource("assets/only-next-to-the-program.bin") as asset_path:
        assert asset_path == asset


def test_with_package_resource_in_the_program_directory(tmp_path, monkeypatch):
    # `python <directory>` runs its __main__.py with the directory as sys.argv[0]
    program_dir = tmp_path / "app"
    (program_dir / "assets").mkdir(parents=True)
    asset = program_dir / "assets" / "only-in-the-program-directory.bin"
    asset.write_bytes(b"asset")
    monkeypatch.setattr(sys, "argv", [str(program_dir)])
    monkeypatch.chdir(tmp_path)

    with utils.with_package_resource("assets/only-in-the-program-directory.bin") as asset_path:
        assert asset_path == asset


def test_with_package_resource_next_to_a_frozen_program_started_by_name(tmp_path, monkeypatch):
    # started through PATH, sys.argv[0] is only the name of the program,
    # while a frozen program's sys.executable is the path of its executable
    program_dir = tmp_path / "dist"
    (program_dir / "assets").mkdir(parents=True)
    program = program_dir / "myapp"
    program.write_bytes(b"")
    asset = program_dir / "assets" / "next-to-the-frozen-program.bin"
    asset.write_bytes(b"asset")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(program))
    monkeypatch.setattr(sys, "argv", ["myapp"])
    monkeypatch.chdir(tmp_path)

    with utils.with_package_resource("assets/next-to-the-frozen-program.bin") as asset_path:
        assert asset_path == asset


def test_with_package_resource_prefers_the_program_directory_to_the_current_directory(tmp_path, monkeypatch):
    program_dir = tmp_path / "dist"
    (program_dir / "assets").mkdir(parents=True)
    program = program_dir / "myapp"
    program.write_bytes(b"")
    asset = program_dir / "assets" / "in-both-directories.bin"
    asset.write_bytes(b"program")
    work_dir = tmp_path / "work"
    (work_dir / "assets").mkdir(parents=True)
    (work_dir / "assets" / "in-both-directories.bin").write_bytes(b"cwd")
    monkeypatch.setattr(sys, "argv", [str(program)])
    monkeypatch.chdir(work_dir)

    with utils.with_package_resource("assets/in-both-directories.bin") as asset_path:
        assert asset_path == asset


def test_with_package_resource_in_the_current_directory(tmp_path, monkeypatch):
    program_dir = tmp_path / "dist"
    program_dir.mkdir()
    program = program_dir / "myapp"
    program.write_bytes(b"")
    work_dir = tmp_path / "work"
    (work_dir / "assets").mkdir(parents=True)
    asset = work_dir / "assets" / "only-in-the-current-directory.bin"
    asset.write_bytes(b"cwd")
    monkeypatch.setattr(sys, "argv", [str(program)])
    monkeypatch.chdir(work_dir)

    with utils.with_package_resource("assets/only-in-the-current-directory.bin") as asset_path:
        assert asset_path.resolve() == asset.resolve()
