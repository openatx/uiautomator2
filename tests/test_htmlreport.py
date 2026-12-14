import uiautomator2
from uiautomator2.ext.htmlreport import HTMLReport


class _StubSession:
    def __init__(self):
        self.long_click_calls = []
        self.click_calls = []

    def pos_rel2abs(self, x, y, display_id=None):
        return x, y

    def click(self, x, y, display_id=0):
        self.click_calls.append((x, y, display_id))

    def long_click(self, x, y, duration=.5, display_id=0, use_swipe=False):
        self.long_click_calls.append((x, y, duration, display_id, use_swipe))


def test_htmlreport_forwards_long_click_options(monkeypatch):
    report = HTMLReport.__new__(HTMLReport)
    monkeypatch.setattr(report, "_record_screenshot", lambda pos=None: None)
    monkeypatch.setattr(uiautomator2, "Session", _StubSession)

    report.patch_click()
    try:
        session = _StubSession()
        session.long_click(10, 20, duration=.4, display_id=2, use_swipe=True)
    finally:
        report.unpatch_click()

    assert session.long_click_calls == [(10, 20, .4, 2, True)]


def test_htmlreport_forwards_positional_long_click_args(monkeypatch):
    """_selector.py calls long_click(x, y, duration) positionally."""
    report = HTMLReport.__new__(HTMLReport)
    monkeypatch.setattr(report, "_record_screenshot", lambda pos=None: None)
    monkeypatch.setattr(uiautomator2, "Session", _StubSession)

    report.patch_click()
    try:
        session = _StubSession()
        session.long_click(10, 20, .4)
        session.long_click(10, 20, .4, use_swipe=True)
        session.long_click(10, 20, .4, 2, True)
    finally:
        report.unpatch_click()

    assert session.long_click_calls == [
        (10, 20, .4, 0, False),
        (10, 20, .4, 0, True),
        (10, 20, .4, 2, True),
    ]
