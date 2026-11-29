import io

import pytest
from PIL import Image

from backend.app import to_png


def image_bytes(fmt):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_jpeg_et_png_acceptes(fmt):
    assert to_png(image_bytes(fmt))[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("fmt", ["BMP", "GIF"])
def test_autres_formats_refuses(fmt):
    with pytest.raises(ValueError, match="non accepté"):
        to_png(image_bytes(fmt))


def test_fichier_non_image_message_clair():
    with pytest.raises(ValueError) as e:
        to_png(b"pas une image")
    assert "non reconnu" in str(e.value)
    assert "BytesIO" not in str(e.value)
