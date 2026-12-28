import time
import warnings
from typing import Dict, List, Optional, Tuple

from PIL import Image

from uiautomator2._proto import SCROLL_STEPS
from uiautomator2.exceptions import HTTPError, UiObjectNotFoundError
from uiautomator2.utils import Exists, intersect

# Stand-in for a failed optional scroll search. The text is very unlikely to
# exist and the instance stays inside the Java int range the device expects, so
# a UiObject built from it never matches a real node.
_MISSING_TEXT = "__uiautomator2_not_found__"
_MISSING_INSTANCE = 2**31 - 1


class Selector(dict):
    """The class is to build parameters for UiSelector passed to Android device.
    """
    __fields = {
        "text": (0x01, None),  # MASK_TEXT,
        "textContains": (0x02, None),  # MASK_TEXTCONTAINS,
        "textMatches": (0x04, None),  # MASK_TEXTMATCHES,
        "textStartsWith": (0x08, None),  # MASK_TEXTSTARTSWITH,
        "className": (0x10, None),  # MASK_CLASSNAME
        "classNameMatches": (0x20, None),  # MASK_CLASSNAMEMATCHES
        "description": (0x40, None),  # MASK_DESCRIPTION
        "descriptionContains": (0x80, None),  # MASK_DESCRIPTIONCONTAINS
        "descriptionMatches": (0x0100, None),  # MASK_DESCRIPTIONMATCHES
        "descriptionStartsWith": (0x0200, None),  # MASK_DESCRIPTIONSTARTSWITH
        "checkable": (0x0400, False),  # MASK_CHECKABLE
        "checked": (0x0800, False),  # MASK_CHECKED
        "clickable": (0x1000, False),  # MASK_CLICKABLE
        "longClickable": (0x2000, False),  # MASK_LONGCLICKABLE,
        "scrollable": (0x4000, False),  # MASK_SCROLLABLE,
        "enabled": (0x8000, False),  # MASK_ENABLED,
        "focusable": (0x010000, False),  # MASK_FOCUSABLE,
        "focused": (0x020000, False),  # MASK_FOCUSED,
        "selected": (0x040000, False),  # MASK_SELECTED,
        "packageName": (0x080000, None),  # MASK_PACKAGENAME,
        "packageNameMatches": (0x100000, None),  # MASK_PACKAGENAMEMATCHES,
        "resourceId": (0x200000, None),  # MASK_RESOURCEID,
        "resourceIdMatches": (0x400000, None),  # MASK_RESOURCEIDMATCHES,
        "index": (0x800000, 0),  # MASK_INDEX,
        "instance": (0x01000000, 0),  # MASK_INSTANCE,
        # Not a UiSelector field: the server uses it to search the hierarchy of
        # a secondary display. Mask 0 keeps the UiSelector payload unchanged.
        "displayId": (0, None),
    }
    __mask, __childOrSibling, __childOrSiblingSelector = "mask", "childOrSibling", "childOrSiblingSelector"

    def __init__(self, selector=None, **kwargs):
        super().__init__()

        # Initialize internal fields (bypass __setitem__ to avoid mask update)
        dict.__setitem__(self, self.__mask, 0)
        dict.__setitem__(self, self.__childOrSibling, [])
        dict.__setitem__(self, self.__childOrSiblingSelector, [])

        # Extract source selector (support both positional and kwarg)
        if selector is not None:
            if not isinstance(selector, Selector):
                raise TypeError(f"selector must be Selector instance, got {type(selector).__name__}")
            self._copy_from(selector)

        # Apply remaining kwargs (triggers __setitem__ + mask update)
        for k, v in kwargs.items():
            self[k] = v

    def _copy_from(self, other):
        """Internal: deep copy from another Selector (shared by __init__ and clone)."""
        # Copy mask directly
        dict.__setitem__(self, self.__mask, other[self.__mask])

        # Shallow copy of child/sibling list
        dict.__setitem__(self, self.__childOrSibling, other[self.__childOrSibling][:])

        # Deep copy of nested selectors
        dict.__setitem__(self, self.__childOrSiblingSelector,
                         [s.clone() for s in other[self.__childOrSiblingSelector]])

        # Copy normal fields (triggers __setitem__ to update mask)
        for key, value in other.items():
            if key not in {self.__mask, self.__childOrSibling, self.__childOrSiblingSelector}:
                self[key] = value

    def __str__(self):
        """ remove useless part for easily debugger """
        selector = self.copy()
        selector.pop('mask')
        for key in ('childOrSibling', 'childOrSiblingSelector'):
            if not selector.get(key):
                selector.pop(key)
        args = []
        for (k, v) in selector.items():
            args.append(k + '=' + repr(v))
        return 'Selector [' + ', '.join(args) + ']'

    def __setitem__(self, k, v):
        if k in self.__fields:
            super(Selector, self).__setitem__(k, v)
            super(Selector,
                  self).__setitem__(self.__mask,
                                    self[self.__mask] | self.__fields[k][0])
        else:
            raise ReferenceError("%s is not allowed." % k)

    def __delitem__(self, k):
        if k in self.__fields:
            super(Selector, self).__delitem__(k)
            super(Selector,
                  self).__setitem__(self.__mask,
                                    self[self.__mask] & ~self.__fields[k][0])

    def __deepcopy__(self, memo):
        """Support copy.deepcopy() - delegates to our clean clone logic."""
        return self.clone()

    def clone(self):
        """Return a deep clone of this Selector."""
        new_selector = Selector()
        new_selector._copy_from(self)
        return new_selector

    def child(self, selector=None, **kwargs):
        self[self.__childOrSibling].append("child")
        self[self.__childOrSiblingSelector].append(Selector(selector, **kwargs))
        return self

    def sibling(self, selector=None, **kwargs):
        self[self.__childOrSibling].append("sibling")
        self[self.__childOrSiblingSelector].append(Selector(selector, **kwargs))
        return self

    def update_instance(self, i):
        # update inside child instance
        if self[self.__childOrSiblingSelector]:
            self[self.__childOrSiblingSelector][-1]['instance'] = i
        else:
            self['instance'] = i

    def clear_instance(self):
        # Remove the instance that update_instance would overwrite, so counting
        # sees every match of the selector that is being indexed.
        if self[self.__childOrSiblingSelector]:
            target = self[self.__childOrSiblingSelector][-1]
        else:
            target = self
        if 'instance' in target:
            del target['instance']


class _ActionProxy(object):
    """Base for ``UiObject.fling``/``UiObject.scroll``.

    Attribute access selects the dimension and the action, so
    ``d(text="x").scroll.vert.toEnd()`` reads as one expression.
    """

    _ACTIONS = ("forward", "backward", "toBeginning", "toEnd", "to")

    def __init__(self, jsonrpc, selector):
        self.jsonrpc = jsonrpc
        self.selector = selector
        self._vertical = True
        self.action = 'forward'

    def __getattr__(self, key):
        if key in ["horizontal", "horiz", "horizental", "horizentally"]:
            self._vertical = False
            return self
        if key in ['vert', 'vertically', 'vertical']:
            self._vertical = True
            return self
        if key in self._ACTIONS:
            self.action = key
            return self
        raise ValueError("invalid prop %s" % key)


class _Fling(_ActionProxy):
    _ACTIONS = ("forward", "backward", "toBeginning", "toEnd")

    def __getattr__(self, key):
        if key == "to":
            raise ValueError("fling does not support 'to'; use scroll.to instead")
        return super().__getattr__(key)

    def __call__(self, max_swipes=500, **kwargs):
        if self.action == "forward":
            return self.jsonrpc.flingForward(self.selector, self._vertical)
        elif self.action == "backward":
            return self.jsonrpc.flingBackward(self.selector, self._vertical)
        elif self.action == "toBeginning":
            return self.jsonrpc.flingToBeginning(self.selector,
                                                 self._vertical, max_swipes)
        elif self.action == "toEnd":
            return self.jsonrpc.flingToEnd(self.selector, self._vertical,
                                           max_swipes)
        else:
            raise ValueError("unsupported fling action %r" % self.action)


class _Scroll(_ActionProxy):
    def __call__(self, steps=SCROLL_STEPS, max_swipes=500, *, http_timeout: Optional[float] = None, **kwargs):
        # Keep the client timeout out of the target selector and the device RPC arguments.
        rpc_kwargs = {}
        if http_timeout is not None:
            if isinstance(http_timeout, bool) or not isinstance(http_timeout, (int, float)):
                raise TypeError("http_timeout must be an int or float")
            # Windows socket timeouts must fit in a signed 32-bit millisecond count.
            max_timeout = (2**31 - 1) / 1000
            if not 0 < http_timeout <= max_timeout:
                raise ValueError(f"http_timeout must be positive and at most {max_timeout} seconds")
            rpc_kwargs["http_timeout"] = http_timeout

        # More steps slows the swipe and prevents contents from being flung too far
        if self.action in ["forward", "backward"]:
            method = self.jsonrpc.scrollForward if self.action == "forward" else self.jsonrpc.scrollBackward
            return method(self.selector, self._vertical, steps, **rpc_kwargs)
        elif self.action == "toBeginning":
            return self.jsonrpc.scrollToBeginning(self.selector,
                                                  self._vertical, max_swipes,
                                                  steps, **rpc_kwargs)
        elif self.action == "toEnd":
            return self.jsonrpc.scrollToEnd(self.selector, self._vertical,
                                            max_swipes, steps, **rpc_kwargs)
        elif self.action == "to":
            return self.jsonrpc.scrollTo(self.selector, Selector(**kwargs),
                                         self._vertical, **rpc_kwargs)


class UiObject(object):
    def __init__(self, session, selector: Selector):
        self.session = session
        self.selector = selector
        self.jsonrpc = session.jsonrpc
        # Set by an optional scroll search that already failed: .exists can
        # answer without another lookup on the sentinel selector.
        self._exists_override = None

    @property
    def wait_timeout(self):
        return self.session.wait_timeout

    @property
    def _display_id(self):
        # Legacy childBy* handles are bound to the default display. Keep it
        # implicit for older servers and the normal screenshot RPC.
        if isinstance(self.selector, str):
            return None
        return self.selector.get("displayId")

    def _session_call(self, name, *args, **kwargs):
        # A selector can carry displayId while the session is the unscoped
        # device, so coordinate actions need the same display as the lookup.
        if self._display_id is not None:
            kwargs["display_id"] = self._display_id
        return getattr(self.session, name)(*args, **kwargs)

    @property
    def exists(self):
        '''check if the object exists in current window.'''
        return Exists(self)

    @property
    def info(self):
        '''ui object info.'''
        return self.jsonrpc.objInfo(self.selector)

    def info_list(self) -> List[Dict]:
        '''all matched ui objects info list.'''
        return self.jsonrpc.objInfoOfAllInstances(self.selector)

    def screenshot(self, display_id: Optional[int] = None) -> Image.Image:
        if display_id is None:
            display_id = self._display_id
        im = self.session.screenshot(display_id=display_id)
        return im.crop(self.bounds())

    def click(self, timeout=None, offset=None):
        """
        Click UI element. 

        Args:
            timeout: seconds wait element show up
            offset: (xoff, yoff) default (0.5, 0.5) -> center

        The click method does the same logic as java uiautomator does.
        1. waitForExists 2. get VisibleBounds center 3. send click event

        Raises:
            UiObjectNotFoundError
        """
        # self.jsonrpc.click(self.selector)
        self.must_wait(timeout=timeout)
        x, y = self.center(offset=offset)
        self._session_call("click", x, y)

    def bounds(self) -> Tuple[int, int, int, int]:
        """
        Returns:
            left_top_x, left_top_y, right_bottom_x, right_bottom_y
        """
        info = self.info
        bounds = info.get('visibleBounds') or info.get("bounds")
        lx, ly, rx, ry = bounds['left'], bounds['top'], bounds['right'], bounds['bottom'] # yapf: disable
        return (lx, ly, rx, ry)

    def center(self, offset=(0.5, 0.5)):
        """
        Args:
            offset: optional, (x_off, y_off)
                (0, 0) means left-top, (0.5, 0.5) means middle(Default)
        Return:
            center point (x, y)
        """
        lx, ly, rx, ry = self.bounds()
        if offset is None:
            offset = (0.5, 0.5)  # default center
        xoff, yoff = offset
        width, height = rx - lx, ry - ly
        x = lx + width * xoff
        y = ly + height * yoff
        return (x, y)

    def click_gone(self, maxretry=10, interval=1.0):
        """
        Click until element is gone

        Args:
            maxretry (int): max click times
            interval (float): sleep time between clicks

        Return:
            Bool if element is gone
        """
        self.click_exists()
        while maxretry > 0:
            time.sleep(interval)
            if not self.exists:
                return True
            self.click_exists()
            maxretry -= 1
        return False

    def click_exists(self, timeout=0) -> bool:
        try:
            self.click(timeout=timeout)
            return True
        except UiObjectNotFoundError:
            return False

    def long_click(self, duration: float = 0.5, timeout=None, use_swipe: bool = False):
        """
        Args:
            duration (float): seconds of pressed (a lower bound when use_swipe=True)
            timeout (float): seconds wait element show up
            use_swipe (bool): send a zero-length swipe instead of a timed click
        """

        # if info['longClickable'] and not duration:
        #     return self.jsonrpc.longClick(self.selector)
        self.must_wait(timeout=timeout)
        x, y = self.center()
        return self._session_call("long_click", x, y, duration, use_swipe=use_swipe)

    def drag_to(self, *args, **kwargs) -> bool:
        duration = kwargs.pop('duration', 0.5)
        timeout = kwargs.pop('timeout', None)
        self.must_wait(timeout=timeout)

        steps = int(duration * 200)
        display_id = self._display_id
        if len(args) >= 2 or "x" in kwargs or "y" in kwargs:

            def drag2xy(x, y):
                x, y = self.session.pos_rel2abs(
                    x, y, display_id=display_id)  # convert percent position
                return self.jsonrpc.dragTo(self.selector, x, y, steps)

            return drag2xy(*args, **kwargs)
        if len(args) == 1 and isinstance(args[0], Selector):
            dest_selector = args[0].clone()
        else:
            dest_selector = Selector(*args, **kwargs)
        if display_id is not None and "displayId" not in dest_selector:
            dest_selector["displayId"] = display_id
        return self.jsonrpc.dragTo(self.selector, dest_selector, steps)

    def swipe(self, direction, steps=10):
        """
        Performs the swipe action on the UiObject.
        Swipe from center

        Args:
            direction (str): one of ("left", "right", "up", "down")
            steps (int): move steps, one step is about 5ms
            percent: float between [0, 1]

        Note: percent require API >= 18
        # assert 0 <= percent <= 1
        """
        assert direction in ("left", "right", "up", "down")

        self.must_wait()
        info = self.info
        bounds = info.get('visibleBounds') or info.get("bounds")
        lx, ly, rx, ry = bounds['left'], bounds['top'], bounds['right'], bounds['bottom'] # yapf: disable
        cx, cy = (lx + rx) // 2, (ly + ry) // 2
        if direction == 'up':
            self._session_call("swipe", cx, cy, cx, ly, steps=steps)
        elif direction == 'down':
            self._session_call("swipe", cx, cy, cx, ry - 1, steps=steps)
        elif direction == 'left':
            self._session_call("swipe", cx, cy, lx, cy, steps=steps)
        elif direction == 'right':
            self._session_call("swipe", cx, cy, rx - 1, cy, steps=steps)

        # return self.jsonrpc.swipe(self.selector, direction, percent, steps)

    def gesture(self, start1, start2, end1, end2, steps=100):
        '''
        perform two point gesture.
        Usage:
        d().gesture(startPoint1, startPoint2, endPoint1, endPoint2, steps)
        '''
        display_id = self._display_id

        def point(x=0, y=0):
            x, y = self.session.pos_rel2abs(x, y, display_id=display_id)
            return {"x": x, "y": y}

        def ctp(pt):
            return point(*pt) if type(pt) == tuple else pt

        s1, s2, e1, e2 = ctp(start1), ctp(start2), ctp(end1), ctp(end2)
        return self.jsonrpc.gesture(self.selector, s1, s2, e1, e2, steps)

    def pinch_in(self, percent=100, steps=50):
        return self.jsonrpc.pinchIn(self.selector, percent, steps)

    def pinch_out(self, percent=100, steps=50):
        return self.jsonrpc.pinchOut(self.selector, percent, steps)

    def wait(self, exists=True, timeout=None):
        """
        Wait until UI Element exists or gone

        Args:
            timeout (float): wait element timeout. None uses the device
                wait_timeout, 0 checks once without waiting

        Example:
            d(text="Clock").wait()
            d(text="Settings").wait(exists=False) # wait until it's gone
        """
        if timeout is None:
            timeout = self.wait_timeout
        http_wait = timeout + 10
        if exists:
            try:
                return self.jsonrpc.waitForExists(self.selector,
                                                  int(timeout * 1000),
                                                  http_timeout=http_wait)
            except HTTPError as e:
                warnings.warn("waitForExists readTimeout: %s" % e,
                              RuntimeWarning)
                return self.exists()
        else:
            try:
                return self.jsonrpc.waitUntilGone(self.selector,
                                                  int(timeout * 1000),
                                                  http_timeout=http_wait)
            except HTTPError as e:
                warnings.warn("waitForExists readTimeout: %s" % e,
                              RuntimeWarning)
                return not self.exists()

    def wait_gone(self, timeout=None):
        """ wait until ui gone
        Args:
            timeout (float): wait element gone timeout. None uses the device
                wait_timeout, 0 checks once without waiting

        Returns:
            bool if element gone
        """
        if timeout is None:
            timeout = self.wait_timeout
        return self.wait(exists=False, timeout=timeout)

    def must_wait(self, exists=True, timeout=None):
        """ wait and if not found raise UiObjectNotFoundError """
        if not self.wait(exists, timeout):
            raise UiObjectNotFoundError({'code': -32002, 'data': str(self.selector), 'method': 'wait'})

    def send_keys(self, text):
        """ alias of set_text """
        return self.set_text(text)

    def set_text(self, text, timeout=None):
        """Set the field text with ACTION_SET_TEXT.

        ACTION_SET_TEXT does not need focus; for a secondary-display selector
        the server skips the focus click, so an active IME session on the main
        display is not interrupted. Use ``Device.send_text`` /
        ``DisplayProxy.send_text`` when typing ASCII text that must not touch
        IME state at all.
        """
        self.must_wait(timeout=timeout)
        if not text:
            return self.jsonrpc.clearTextField(self.selector)
        else:
            return self.jsonrpc.setText(self.selector, text)

    def get_text(self, timeout=None):
        """ get text from field """
        self.must_wait(timeout=timeout)
        return self.jsonrpc.getText(self.selector)

    @property
    def text(self):
        """Read the current element text using the default wait timeout."""
        return self.get_text()

    def clear_text(self, timeout=None):
        """Clear the field text without clicking/focusing the field."""
        self.must_wait(timeout=timeout)
        return self.set_text(None)

    def child(self, selector: Optional[Selector] = None, **kwargs) -> 'UiObject':
        return UiObject(self.session, self.selector.clone().child(selector, **kwargs))

    def sibling(self, selector: Optional[Selector] = None, **kwargs) -> 'UiObject':
        return UiObject(self.session, self.selector.clone().sibling(selector, **kwargs))

    child_selector, from_parent = child, sibling

    @classmethod
    def _not_found(cls, session):
        obj = cls(session,
                  Selector(text=_MISSING_TEXT, instance=_MISSING_INSTANCE))
        obj._exists_override = False
        return obj

    def _check_child_display(self, kwargs):
        # Reject the lookup before it can scroll or act on the wrong display.
        scope = getattr(self.session, "display_id", None)
        if self._display_id or kwargs.get("displayId") or (isinstance(scope, int) and scope != 0):
            raise NotImplementedError("child_by_* only supports the default display")

    def child_by_text(self, txt, **kwargs):
        self._check_child_display(kwargs)
        if "allow_scroll_search" in kwargs:
            allow_scroll_search = kwargs.pop("allow_scroll_search")
            try:
                name = self.jsonrpc.childByText(self.selector,
                                                Selector(**kwargs), txt,
                                                allow_scroll_search)
            except UiObjectNotFoundError:
                if not allow_scroll_search:
                    raise
                return self._not_found(self.session)
        else:
            name = self.jsonrpc.childByText(self.selector, Selector(**kwargs),
                                            txt)
        return UiObject(self.session, name)

    def child_by_description(self, txt, **kwargs):
        self._check_child_display(kwargs)
        # need test
        if "allow_scroll_search" in kwargs:
            allow_scroll_search = kwargs.pop("allow_scroll_search")
            try:
                name = self.jsonrpc.childByDescription(self.selector,
                                                       Selector(**kwargs), txt,
                                                       allow_scroll_search)
            except UiObjectNotFoundError:
                if not allow_scroll_search:
                    raise
                return self._not_found(self.session)
        else:
            name = self.jsonrpc.childByDescription(self.selector,
                                                   Selector(**kwargs), txt)
        return UiObject(self.session, name)

    def child_by_instance(self, inst, **kwargs):
        self._check_child_display(kwargs)
        # need test
        return UiObject(
            self.session,
            self.jsonrpc.childByInstance(self.selector, Selector(**kwargs),
                                         inst))

    def parent(self):
        # android-uiautomator-server not implemented
        # In UIAutomator, UIObject2 has getParent() method
        # https://developer.android.com/reference/android/support/test/uiautomator/UiObject2.html
        raise NotImplementedError()
        # return UiObject(self.session, self.jsonrpc.getParent(self.selector))

    def __getitem__(self, instance: int):
        """
        Raises:
            IndexError
        """
        if isinstance(self.selector, str):
            raise IndexError(
                "Index is not supported when UiObject returned by child_by_xxx"
            )
        selector = self.selector.clone()
        if instance < 0:
            selector.clear_instance()
            count = self.jsonrpc.count(selector)
            if instance + count < 0:
                raise IndexError(
                    f"index {instance} is out of range, {count} elements match")
            instance += count

        selector.update_instance(instance)
        return UiObject(self.session, selector)

    @property
    def count(self):
        return self.jsonrpc.count(self.selector)

    def __len__(self):
        return self.count

    def __iter__(self):
        obj, length = self, self.count

        class Iter(object):
            def __init__(self):
                self.index = -1

            def next(self):
                self.index += 1
                if self.index < length:
                    return obj[self.index]
                else:
                    raise StopIteration()

            __next__ = next

        return Iter()

    def right(self, selector: Optional[Selector] = None, **kwargs) -> Optional['UiObject']:
        def onrightof(rect1, rect2):
            left, top, right, bottom = intersect(rect1, rect2)
            return rect2["left"] - rect1["right"] if top < bottom else -1

        return self.__view_beside(onrightof, selector, **kwargs)

    def left(self, selector: Optional[Selector] = None, **kwargs) -> Optional['UiObject']:
        def onleftof(rect1, rect2):
            left, top, right, bottom = intersect(rect1, rect2)
            return rect1["left"] - rect2["right"] if top < bottom else -1

        return self.__view_beside(onleftof, selector, **kwargs)

    def up(self, selector: Optional[Selector] = None, **kwargs) -> Optional['UiObject']:
        def above(rect1, rect2):
            left, top, right, bottom = intersect(rect1, rect2)
            return rect1["top"] - rect2["bottom"] if left < right else -1

        return self.__view_beside(above, selector, **kwargs)

    def down(self, selector: Optional[Selector] = None, **kwargs) -> Optional['UiObject']:
        def under(rect1, rect2):
            left, top, right, bottom = intersect(rect1, rect2)
            return rect2["top"] - rect1["bottom"] if left < right else -1

        return self.__view_beside(under, selector, **kwargs)

    def __view_beside(self, onsideof, selector: Optional[Selector] = None, **kwargs):
        bounds = self.info["bounds"]
        if "displayId" in self.selector:
            kwargs.setdefault("displayId", self.selector["displayId"])
        min_dist, found = -1, None
        info_list = UiObject(self.session, Selector(selector, **kwargs)).info_list()
        for index, info in enumerate(info_list):
            dist = onsideof(bounds, info["bounds"])
            if dist >= 0 and (min_dist < 0 or dist < min_dist):
                ui_selector = Selector(selector, **kwargs)
                ui_selector.update_instance(index)
                min_dist, found = dist, UiObject(self.session, ui_selector)
        return found

    @property
    def fling(self):
        """
        Args:
            dimension (str): one of "vert", "vertically", "vertical", "horizontal", "horiz", "horizental", "horizentally"
            action (str): one of "forward", "backward", "toBeginning", "toEnd"
        """
        return _Fling(self.jsonrpc, self.selector)

    @property
    def scroll(self):
        """
        Args:
            dimension (str): one of "vert", "vertically", "vertical", "horizontal", "horiz", "horizental", "horizentally"
            action (str): one of "forward", "backward", "toBeginning", "toEnd", "to"
            http_timeout (float): positive timeout per HTTP request attempt, up to 2147483.647 seconds.
                On timeout the client attempts a server restart and retries once.
                The element wait timeout is unchanged.
        """
        return _Scroll(self.jsonrpc, self.selector)

