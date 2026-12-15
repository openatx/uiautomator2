# coding: utf-8
#

import contextlib
import functools
import inspect
import pathlib
import shlex
import sys
import threading
import typing
import warnings
from typing import Tuple, Union

from PIL import Image

from uiautomator2._proto import Direction
from uiautomator2.exceptions import SessionBrokenError


def _selector_has_instance(selector) -> bool:
    """Whether the last selector level pins a specific instance.

    Lives at module level to avoid a circular import with _selector; duck
    typing keeps it usable with any Selector-like dict.
    """
    try:
        children = selector.get("childOrSiblingSelector")
    except AttributeError:
        return False
    if children:
        return children[-1].get("instance") is not None
    return selector.get("instance") is not None


@contextlib.contextmanager
def with_package_resource(filename: str) -> typing.Generator[pathlib.Path, None, None]:
    """
    Context manager to access a package asset file.

    The package resource is tried first, so bundled and `pip` installs keep
    using their own copy. A program shipped with the assets/ folder made by
    `uiautomator2 copy-assets` is then served from the directory of the
    executable (frozen builds) and of `sys.argv[0]` (`python <directory>`
    uses the directory itself), and finally from the current directory.

    Args:
        filename (str): The name of the file to locate.

    Yields:
        pathlib.Path: The full path to the located file.
    """
    try:
        from importlib.resources import as_file, files
    except ImportError:
        # For Python < 3.9
        from importlib_resources import as_file, files
    anchor = files("uiautomator2") / filename
    with as_file(anchor) as f:
        if f.exists():
            yield f
            return
    
    # check if binary folder contains
    # A frozen program started by name through PATH has only that name in
    # sys.argv[0], but the path of its executable in sys.executable.
    frozen = getattr(sys, "frozen", False)
    binary_dirs = []
    if frozen and sys.executable:
        binary_dirs.append(pathlib.Path(sys.executable).parent)
    binary_path = pathlib.Path(sys.argv[0])
    # sys.argv[0] is a directory only for `python <directory>`. For a frozen
    # program it is the executable, so a same-named directory in the current
    # directory must not be mistaken for the program directory.
    if binary_path.is_dir() and not frozen:
        binary_dirs.append(binary_path)
    else:
        binary_dirs.append(binary_path.parent)
    for binary_dir in binary_dirs:
        if (binary_dir / filename).exists():
            yield binary_dir / filename
            return
    
    # check if running program directory contains
    if (pathlib.Path.cwd() / filename).exists():
        yield pathlib.Path.cwd() / filename
        return
    
    raise FileNotFoundError(f"Resource {filename} not found in uiautomator2 package.")
    

def check_alive(fn):
    @functools.wraps(fn)
    def inner(self, *args, **kwargs):
        if not self.running():
            raise SessionBrokenError(self._pkg_name)
        return fn(self, *args, **kwargs)

    return inner


def intersect(rect1, rect2):
    top = rect1["top"] if rect1["top"] > rect2["top"] else rect2["top"]
    bottom = rect1["bottom"] if rect1["bottom"] < rect2["bottom"] else rect2[
        "bottom"]
    left = rect1["left"] if rect1["left"] > rect2["left"] else rect2["left"]
    right = rect1["right"] if rect1["right"] < rect2["right"] else rect2[
        "right"]
    return left, top, right, bottom


class Exists(object):
    """Exists object with magic methods."""
    def __init__(self, uiobject):
        self.uiobject = uiobject

    def _device_reports_instance(self) -> bool:
        """True when the server's exist() can be trusted for this selector.

        A flat selector is answered from a BySelector, and BySelector cannot
        carry instance, so the device drops the instance and reports True for
        every instance of a matching view (issue #1241). Selector chains go
        through UiSelector, which applies the instance correctly.
        """
        return not _selector_has_instance(self.uiobject.selector)

    def __nonzero__(self):
        """Magic method for bool(self) python2 """
        override = getattr(self.uiobject, "_exists_override", None)
        if override is not None:
            return override
        if not self._device_reports_instance():
            # count() takes the UiSelector path, so the instance applies there
            return self.uiobject.count > 0
        return self.uiobject.jsonrpc.exist(self.uiobject.selector)

    def __bool__(self):
        """ Magic method for bool(self) python3 """
        return self.__nonzero__()

    def __call__(self, timeout=0):
        """Magic method for self(args).

        Args:
            timeout (float): exists in seconds
        """
        if timeout and getattr(self.uiobject, "_exists_override", None) is None:
            # wait() runs waitForExists on the device, which takes the
            # UiSelector path and honours the instance (issue #1241)
            return self.uiobject.wait(timeout=timeout)
        return bool(self)

    def __repr__(self):
        return str(bool(self))


def list2cmdline(args: Union[str, list, tuple]) -> str:
    if isinstance(args, str):
        return args
    return ' '.join(list(map(shlex.quote, args)))


def inject_call(fn, *args, **kwargs):
    """
    Call function without known all the arguments

    Args:
        fn: function
        args: arguments
        kwargs: key-values
    
    Returns:
        as the fn returns
    """
    assert callable(fn), "first argument must be callable"

    st = inspect.signature(fn)
    fn_kwargs = {
        key: kwargs[key]
        for key in st.parameters.keys() if key in kwargs
    }
    ba = st.bind(*args, **fn_kwargs)
    ba.apply_defaults()
    return fn(*ba.args, **ba.kwargs)


def natualsize(size: int) -> str:
    _KB = 1 << 10
    _MB = 1 << 20
    _GB = 1 << 30

    if size >= _GB:
        return '{:.1f} GB'.format(size / _GB)
    elif size >= _MB:
        return '{:.1f} MB'.format(size / _MB)
    else:
        return '{:.1f} KB'.format(size / _KB)


def swipe_in_bounds(d: "uiautomator2.Device",
                    bounds: Tuple[int, int, int, int],
                    direction: Union[Direction, str],
                    scale: float = 0.6):
    """
    Args:
        d: Device object
        bounds: list of [lx, ly, rx, ry]
        direction: one of ["left", "right", "up", "down"]
        scale: percent of swipe, range (0, 1.0)
    
    Raises:
        AssertionError, ValueError
    """
    def _swipe(_from, _to):
        d.swipe(_from[0], _from[1], _to[0], _to[1])

    assert 0 < scale <= 1.0
    assert len(bounds) == 4

    lx, ly, rx, ry = bounds
    width, height = rx - lx, ry - ly

    h_offset = int(width * (1 - scale)) // 2
    v_offset = int(height * (1 - scale)) // 2

    left = lx + h_offset, ly + height // 2
    up = lx + width // 2, ly + v_offset
    right = rx - h_offset, ly + height // 2
    bottom = lx + width // 2, ry - v_offset

    if direction == Direction.LEFT:
        _swipe(right, left)
    elif direction == Direction.RIGHT:
        _swipe(left, right)
    elif direction == Direction.UP:
        _swipe(bottom, up)
    elif direction == Direction.DOWN:
        _swipe(up, bottom)
    else:
        raise ValueError(f"Unknown direction: {direction!r}")


def thread_safe_wrapper(fn: typing.Callable):
    @functools.wraps(fn)
    def inner(self, *args, **kwargs):
        if not hasattr(self, "_lock"):
            self._lock = threading.Lock()

        with self._lock:
            return fn(self, *args, **kwargs)
    
    return inner



def is_version_compatiable(expect_version: str, actual_version: str) -> bool:
    """
    Check if the actual version is compatiable with the expect version

    Args:
        expect_version: expect version, e.g. 1.0.0
        actual_version: actual version, e.g. 1.0.0

    Returns:
        bool: True if compatiable, otherwise False
    """
    def _parse_version(version: str):
        return tuple(map(int, version.split(".")))

    evs = _parse_version(expect_version)
    avs = _parse_version(actual_version)
    assert len(evs) == len(avs) == 3, "version format error"
    if evs[0] == avs[0]:
        if evs[1] < avs[1]:
            return True
        if evs[1] == avs[1]:
            return evs[2] <= avs[2]
    return False


def deprecated(reason):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            warnings.warn(f"Function '{func.__name__}' is deprecated: {reason}", DeprecationWarning, stacklevel=2)
            return func(*args, **kwargs)
        return wrapper
    return decorator


def image_convert(im: Image.Image, format: str):
    if format == "pillow":
        return im
    if format == "opencv":
        try:
            import cv2
            import numpy as np
            im = im.convert("RGB")
            return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
        except ImportError:
            warnings.warn("missing lib: cv2 or numpy")
            raise
    raise ValueError("Unsupported format:", format)

