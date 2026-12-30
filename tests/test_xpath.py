#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Created on Thu Apr 04 2024 16:41:25 by codeskyblue
"""

from unittest.mock import Mock

import pytest
from PIL import Image

from uiautomator2.xpath import PageSource, XMLElement, XPath, XPathElementNotFoundError, XPathEntry, XPathSelector, \
    convert_to_camel_case, is_xpath_syntax_ok, safe_xmlstr, str2bytes, strict_xpath

mock = Mock()
mock.screenshot.return_value = Image.new("RGB", (1080, 1920), "white")
mock.dump_hierarchy.return_value = """<?xml version="1.0" encoding="UTF-8"?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="android:id/content" class="FrameLayout" content-desc="" bounds="[0,0][1080,1920]">
    <node index="0" text="n1" resource-id="android:id/text1" class="TextView" content-desc="" editable="true" bounds="[0,0][1080,100]" />
    <node index="1" text="n2" resource-id="android:id/text2" class="TextView" content-desc="" bounds="[0,100][1080,200]" />
  </node>
  <node index="1" text="" resource-id="android:id/statusBarBackground" class="android.view.View" package="com.android.systemui" content-desc="" bounds="[0,0][1080,24]" />
</hierarchy>
"""

x = XPathEntry(mock)


def test_safe_xmlstr():
    for input, expect in [
        ('android.widget.TextView', 'android.widget.TextView'),
        ('test$123', 'test.123'),
        ('$@#&123.456$', '123.456'),
    ]:
        assert safe_xmlstr(input) == expect


def test_str2bytes():
    assert str2bytes(b'123') == b'123'
    assert str2bytes('123') == b'123'


def test_is_xpath_syntax_ok():
    assert is_xpath_syntax_ok("/a")
    assert is_xpath_syntax_ok("//a")
    assert is_xpath_syntax_ok("//a[@text='b]") is False
    assert is_xpath_syntax_ok("//a[") is False


def test_convert_to_camel_case():
    assert convert_to_camel_case("hello-world") == "helloWorld"


def test_strict_xpath():
    for (input, expect) in [
        ("@n1", "//*[@resource-id='n1']"),
        ("//TextView", "//TextView"),
        ("//TextView[@text='n1']", "//TextView[@text='n1']"),
        ("(//TextView)[2]", "(//TextView)[2]"),
        ("//TextView/", "//TextView"), # test rstrip /
    ]:
        assert strict_xpath(input) == expect


def test_XPath():
    xp = XPath("//TextView")
    assert xp == "//TextView"
    assert xp.joinpath("/n1") == "//TextView/n1"



def test_xpath_selector():
    assert isinstance(x("n1"), XPathSelector)
    assert isinstance(x("//TextView"), XPathSelector)
    xp1 = x("n1")
    xp2 = xp1.child("n2")
    # xp1 should not be changed
    assert xp1.get(timeout=0).text == "n1"
    assert xp1.get_text() == "n1"

    # match return None or XMLElement
    assert xp1.match() is not None
    assert xp2.match() is None


def test_xpath_with_instance():
    # issue: https://github.com/openatx/uiautomator2/issues/941
    el = x('(//TextView)[2]').get(0)
    assert el.text == "n2"


def test_xpath_click():
    x("n1").click()
    assert mock.click.called
    assert mock.click.call_args[0] == (540, 50)

    mock.click.reset_mock()
    assert x("n1").click_exists() == True
    assert mock.click.call_args[0] == (540, 50)
    
    mock.click.reset_mock()
    assert x("n3").click_exists(timeout=.1) == False
    assert not mock.click.called


def test_xpath_exists():
    assert x("n1").exists
    assert not x("n3").exists


def test_xpath_wait_and_wait_gone():
    assert x("n1").wait() is True
    assert x("n3").wait(timeout=.1) is False

    assert x("n3").wait_gone(timeout=.1) is True
    assert x("n1").wait_gone(timeout=.1) is False


def test_xpath_get():
    assert x("n1").get().text == "n1"
    assert x("n2").get().text == "n2"

    with pytest.raises(XPathElementNotFoundError):
        x("n3").get(timeout=.1)


def test_xpath_all():
    assert len(x("//TextView").all()) == 2
    assert len(x("n3").all()) == 0

    assert len(x("n1").all()) == 1
    el = x("n1").all()[0]
    assert isinstance(el, XMLElement)
    assert el.text == "n1"


@pytest.mark.parametrize("query,present", [("n1", True), ("missing", False)])
@pytest.mark.parametrize("operation", ["wait", "get", "wait_gone"])
def test_explicit_zero_timeout_checks_once(monkeypatch, query, present, operation):
    import uiautomator2.xpath as xpath_module

    device = Mock()
    device.wait_timeout = 30
    device.dump_hierarchy.return_value = mock.dump_hierarchy.return_value
    entry = XPathEntry(device)

    class Clock:
        @staticmethod
        def time():
            return 100.0

        @staticmethod
        def sleep(seconds):
            pytest.fail("timeout=0 must not sleep")

    monkeypatch.setattr(xpath_module, "time", Clock)
    selector = entry(query)
    if operation == "get" and not present:
        with pytest.raises(XPathElementNotFoundError):
            selector.get(timeout=0)
    else:
        result = getattr(selector, operation)(timeout=0)
        if operation == "wait":
            assert result is present
        elif operation == "wait_gone":
            assert result is not present
        else:
            assert result.text == "n1"
    assert device.dump_hierarchy.call_count == 1


@pytest.mark.parametrize("timeout", [None, 0.25])
@pytest.mark.parametrize("operation", ["wait", "get", "wait_gone"])
def test_xpath_waits_preserve_positive_and_default_timeouts(monkeypatch, timeout, operation):
    import uiautomator2.xpath as xpath_module

    device = Mock()
    # The None case must exercise the device default; the explicit case uses a
    # very different default so an implementation falling back to it (instead of
    # honouring 0.25) cannot pass with the same sleep pattern.
    device.wait_timeout = 0.25 if timeout is None else 30
    device.dump_hierarchy.return_value = mock.dump_hierarchy.return_value

    class Clock:
        now = 100.0
        sleeps = []

        @classmethod
        def time(cls):
            return cls.now

        @classmethod
        def sleep(cls, seconds):
            cls.sleeps.append(seconds)
            cls.now += seconds

    monkeypatch.setattr(xpath_module, "time", Clock)
    selector = XPathEntry(device)("n1" if operation == "wait_gone" else "missing")
    if operation == "get":
        with pytest.raises(XPathElementNotFoundError):
            selector.get(timeout=timeout)
    else:
        assert getattr(selector, operation)(timeout=timeout) is False
    assert Clock.sleeps == [0.2, 0.2]


def test_xpath_element():
    el = x("n1").get(timeout=0)
    assert el.text == "n1"
    assert el.center() == (540, 50)
    assert el.offset(0, 0) == (0, 0)
    assert el.offset(1, 1) == (1080, 100)
    assert el.screenshot().size == (1080, 100)
    assert el.bounds == (0, 0, 1080, 100)
    assert el.rect == (0, 0, 1080, 100)
    assert isinstance(el.info, dict)
    assert el.info["editable"] is True
    assert el.get_xpath(strip_index=True) == "/hierarchy/FrameLayout/TextView"
    
    mock.click.reset_mock()
    el.click()
    assert mock.click.called
    assert mock.click.call_args[0] == (540, 50)

    mock.long_click.reset_mock()
    el.long_click()
    assert mock.long_click.called
    assert mock.long_click.call_args[0] == (540, 50)

    mock.swipe.reset_mock()
    el.swipe("up")
    assert mock.swipe.called

    with pytest.raises(ValueError, match=r"^Unknown direction: 'bottom'$"):
        el.swipe("bottom")


@pytest.mark.parametrize("offset,expected", [
    (None, (540, 50)),
    ((0, 0), (0, 0)),
    ((1, 1), (1080, 100)),
    ((0.5, 0.25), (540, 25)),
])
def test_xpath_element_center_offset(offset, expected):
    el = x("n1").get(timeout=0)
    assert el.center(offset=offset) == expected


def test_xpath_preserves_negative_window_bounds():
    source = PageSource.parse('<display><window bounds="[-20,-10][100,50]" /></display>')
    window = source.find_elements("//window")[0]

    assert window.bounds == (-20, -10, 100, 50)
    assert window.rect == (-20, -10, 120, 60)
    assert window.center() == (40, 20)


def test_xpath_element_center_truncates_fractional_pixels():
    source = PageSource.parse('<hierarchy><node class="TextView" bounds="[11,23][112,74]" /></hierarchy>')
    el = source.find_elements("//TextView")[0]

    assert el.center() == (61, 48)
    assert el.offset(0.5, 0.25) == (61, 35)
    assert el.center(offset=(0.5, 0.25)) == (61, 35)


def test_scroll_to_unknown_direction():
    with pytest.raises(ValueError, match=r"^Invalid direction: 'bottom'$"):
        x.scroll_to("n1", direction="bottom")


class ScrollingDevice:
    """A list with one row per 100px, where every swipe moves the rows up"""

    wait_timeout = 0

    def __init__(self, rows, shown=3):
        self.rows = rows
        self.shown = shown
        self.top = 0
        self.swipes = 0

    def window_size(self):
        return 1080, 100 * self.shown

    def dump_hierarchy(self):
        nodes = "".join(
            '<node class="TextView" text="{}" bounds="[0,{}][1080,{}]" />'.format(row, 100 * i, 100 * i + 100)
            for i, row in enumerate(self.rows[self.top:self.top + self.shown]))
        return '<hierarchy><node class="ListView" resource-id="list" bounds="[0,0][1080,{}]">{}</node></hierarchy>'.format(
            100 * self.shown, nodes)

    def swipe(self, *args, **kwargs):
        self.swipes += 1
        self.top = min(self.top + 1, len(self.rows) - self.shown)

    def swipe_ext(self, direction, scale):
        self.swipe()


def test_xpath_scroll_to_checks_the_screen_after_the_last_swipe():
    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    assert XPathEntry(d).scroll_to("d", max_swipes=1).text == "d"

    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    assert XPathEntry(d).scroll_to("e", max_swipes=1) is None
    assert d.swipes == 1


def test_xpath_scroll_to_returns_the_element_where_it_is_now():
    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    entry = XPathEntry(d)
    # Found in the third row, then moved to the second one by the swipe that takes it off the edge
    el = entry.scroll_to("e")
    assert el.bounds == entry("e").get().bounds == (0, 100, 1080, 200)


def test_xpath_scroll_to_keeps_an_element_that_leaves_the_screen():
    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    assert XPathEntry(d).scroll_to("a").text == "a"


def test_xpath_element_scroll_to_checks_the_screen_after_the_last_swipe():
    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    assert XPathEntry(d)("@list").scroll_to("d", max_swipes=1).text == "d"

    d = ScrollingDevice(["a", "b", "c", "d", "e", "f"])
    assert XPathEntry(d)("@list").scroll_to("e", max_swipes=1) is None
    assert d.swipes == 1


def test_strict_xpath_endswith_matches_content_desc():
    # "%foo" means ends-with on @text or @content-desc. The @content-desc side
    # sliced from string-length(@text), so a node with empty text and a matching
    # content-desc (e.g. an icon button) was never found. See strict_xpath.
    m = Mock()
    m.screenshot.return_value = Image.new("RGB", (1080, 1920), "white")
    m.dump_hierarchy.return_value = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hierarchy rotation="0">'
        '<node index="0" text="" resource-id="" class="android.widget.ImageButton"'
        ' content-desc="foobar" bounds="[0,0][100,100]" />'
        '</hierarchy>'
    )
    assert len(XPathEntry(m)("%bar").all()) == 1




def test_xml_element_parent_returns_nearest_matching_ancestor():
    # parent(xpath) walked the ancestors from the root down and returned the
    # outermost match, and it also looked at the element itself.
    source = PageSource.parse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hierarchy rotation="0">'
        '<node index="0" class="android.widget.FrameLayout" resource-id="row" bounds="[0,0][100,100]">'
        '<node index="0" class="android.widget.LinearLayout" resource-id="row" bounds="[0,0][100,50]">'
        '<node index="0" class="android.widget.TextView" text="Item" resource-id="row" bounds="[0,0][50,20]" />'
        '</node>'
        '</node>'
        '</hierarchy>'
    )
    el = source.find_elements("//*[@text='Item']")[0]

    assert el.parent("@row").bounds == (0, 0, 100, 50)
    assert el.parent("//*").bounds == (0, 0, 100, 50)
    assert el.parent("//android.widget.FrameLayout").bounds == (0, 0, 100, 100)
    assert el.parent("//android.widget.TextView") is None
    assert el.parent("//*[@resource-id='missing']") is None
    assert el.parent().bounds == (0, 0, 100, 50)


def _rows_source(count: int) -> PageSource:
    rows = "".join(
        f'<node index="{i}" text="row{i}" resource-id="android:id/row" class="TextView" content-desc="" '
        f'bounds="[0,{i * 10}][100,{i * 10 + 10}]" />'
        for i in range(count)
    )
    return PageSource.parse(
        '<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0">'
        f'<node index="0" text="" class="FrameLayout" content-desc="" bounds="[0,0][100,{count * 10}]">{rows}</node>'
        '</hierarchy>'
    )


def test_xpath_or_keeps_document_order():
    source = _rows_source(30)
    selector = XPathSelector("row29") | XPathSelector("@android:id/row")
    texts = [el.text for el in selector.all(source)]
    assert texts == ["row%d" % i for i in range(30)]

    entry = XPathEntry(mock)
    assert (entry("row29", source) | entry("row3", source) | entry("row7", source)).get(timeout=0).text == "row3"


def test_xpath_and_keeps_document_order():
    source = _rows_source(30)
    selector = XPathSelector("@android:id/row") & XPathSelector("//TextView")
    texts = [el.text for el in selector.all(source)]
    assert texts == ["row%d" % i for i in range(30)]


def test_xpath_and_keeps_only_the_matches_of_both_sides():
    source = _rows_source(30)
    selector = XPathSelector("@android:id/row") & XPathSelector("row7")
    assert [el.text for el in selector.all(source)] == ["row7"]

    selector = XPathSelector("//TextView") & (XPathSelector("row9") | XPathSelector("row2"))
    assert [el.text for el in selector.all(source)] == ["row2", "row9"]


def test_xpath_and_or_of_attribute_values():
    # an xpath that ends in an attribute gives strings instead of nodes: AND and OR
    # still return each value once, now in the order of the nodes they come from
    source = _rows_source(30)
    selector = XPathSelector("//*[@text='row4']/@text") | XPathSelector("//*[@text='row1']/@text")
    assert [str(el.elem) for el in selector.all(source)] == ["row1", "row4"]

    selector = XPathSelector("//TextView/@resource-id") | XPathSelector("//*[@text='row1']/@resource-id")
    assert [str(el.elem) for el in selector.all(source)] == ["android:id/row"]

    selector = XPathSelector("//TextView/@text") & XPathSelector("//*[@text='row4' or @text='row1']/@text")
    assert [str(el.elem) for el in selector.all(source)] == ["row1", "row4"]

    selector = XPathSelector("//TextView/@resource-id") & XPathSelector("//TextView/@resource-id")
    assert [str(el.elem) for el in selector.all(source)] == ["android:id/row"]


def test_xpath_or_document_order_uses_the_given_source():
    # the node positions are cached on the PageSource, two dumps must not share them
    small, large = _rows_source(3), _rows_source(30)
    selector = XPathSelector("row2") | XPathSelector("row0")
    assert [el.text for el in selector.all(small)] == ["row0", "row2"]
    assert [el.text for el in selector.all(large)] == ["row0", "row2"]
