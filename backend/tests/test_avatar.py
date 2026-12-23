from io import BytesIO
from pathlib import Path

import pytest
import pyvips

from tests.conftest import account, change, sign_in


def upload(client, data):
    return change(client, "POST", "/me/avatar", data={"file": (BytesIO(data), "avatar.png")})


@pytest.mark.parametrize("format", ["png", "jpeg", "webp"])
def test_avatar_reencodes_only_the_pixels_and_checks_ownership(app, format):
    account(app, "owner", "teacher")
    account(app, "other", "teacher")
    client = sign_in(app, "owner")
    image = pyvips.Image.black(768, 256, bands=3)
    image.set_type(pyvips.GValue.gstr_type, "exif-ifd0-Artist", "private-artist")
    data = image.write_to_buffer(f".{format}")
    assert b"private-artist" in data
    result = upload(client, data)
    assert result.status_code == 200
    url = result.json["avatarUrl"]
    response = client.get(url)
    assert response.mimetype == "image/webp"
    thumbnail = pyvips.Image.webpload_buffer(response.data)
    assert (thumbnail.width, thumbnail.height) == (384, 128)
    assert "exif-data" not in thumbnail.get_fields()
    assert b"private-artist" not in response.data
    assert sign_in(app, "other").get(url).status_code == 404


def test_avatar_validates_before_replacing_file(app):
    account(app, "teacher", "teacher")
    client = sign_in(app, "teacher")
    image = pyvips.Image.black(12, 8, bands=4)
    original = upload(client, image.pngsave_buffer()).json["avatarUrl"]
    small = pyvips.Image.webpload_buffer(client.get(original).data)
    assert (small.width, small.height, small.bands) == (12, 8, 4)
    for data in (
        b"<svg/>",
        image.tiffsave_buffer(),
        b"RIFFxxxxWEBPbad",
        b"\xff\xd8invalid",
        b"\x89PNG\r\n\x1a\ntruncated",
        pyvips.Image.black(4097, 1).pngsave_buffer(),
    ):
        result = upload(client, data)
        assert result.status_code == 422
    assert upload(client, b"x" * (app.config["MAX_AVATAR_BYTES"] + 1)).status_code == 413
    assert client.get(original).status_code == 200
    updated = upload(client, image.pngsave_buffer()).json["avatarUrl"]
    assert updated != original
    assert client.get(original).status_code == 404
    folder = Path(app.config["DATA_DIR"], "avatars")
    assert [p.name for p in folder.iterdir()] == [updated.rsplit("/", 1)[1] + ".webp"]
