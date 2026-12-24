# coding: utf-8
#

import base64
import io

import pytest
from PIL import Image

# uiautomator2.image needs packages that are not installed with uiautomator2
for _name in ("cv2", "findit", "imutils", "skimage"):
    pytest.importorskip(_name)

from uiautomator2 import image


def test_imread_data_url():
    buf = io.BytesIO()
    Image.new("RGB", (4, 3), (255, 0, 0)).save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    im = image.imread(data_url)

    assert im.shape == (3, 4, 3)
    assert im[0, 0].tolist() == [0, 0, 255]  # opencv uses BGR
