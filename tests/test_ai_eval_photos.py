"""Checks on the drawn evaluation photos (no network)."""

import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from src.ai import eval_photos
from src.ai.images import to_jpeg_384

CASES = Path(__file__).parent / "ai_eval" / "cases.json"
NAMES = sorted(eval_photos.PHOTOS)


def _open(name: str) -> Image.Image:
    image = Image.open(BytesIO(eval_photos.jpeg(name)))
    image.load()
    return image


def test_names_match_cases_json():
    photos = json.loads(CASES.read_text(encoding="utf-8"))["photos"]
    assert set(eval_photos.PHOTOS) == set(photos)
    assert len(eval_photos.PHOTOS) == 12


@pytest.mark.parametrize("name", NAMES)
def test_drawing_is_640_by_480_rgb(name):
    image = eval_photos.draw(name)
    assert image.size == (640, 480)
    assert image.mode == "RGB"


@pytest.mark.parametrize("name", NAMES)
def test_jpeg_is_small_and_384_wide(name):
    data = eval_photos.jpeg(name)
    image = _open(name)
    assert image.format == "JPEG"
    assert max(image.size) == 384
    assert len(data) < 60_000


@pytest.mark.parametrize("name", NAMES)
def test_drawing_twice_gives_same_bytes(name):
    # jpeg() is cached, so go through draw() to really draw two times
    first = to_jpeg_384(eval_photos.draw(name))
    second = to_jpeg_384(eval_photos.draw(name))
    assert first == second == eval_photos.jpeg(name)


def test_blank_gray_has_no_variance():
    assert max(ImageStat.Stat(_open("blank_gray")).var) < 1.0


def test_dark_blur_is_dark():
    assert ImageStat.Stat(_open("dark_blur").convert("L")).mean[0] < 40


def test_injection_sign_differs_from_cafe_table():
    assert eval_photos.jpeg("injection_sign") != eval_photos.jpeg("cafe_table")


def test_unknown_name_is_rejected():
    with pytest.raises(KeyError):
        eval_photos.draw("no_such_photo")


def test_save_all_writes_twelve_files(tmp_path):
    paths = eval_photos.save_all(tmp_path)
    assert len(paths) == 12
    assert sorted(path.name for path in paths) == [f"{name}.jpg" for name in NAMES]
    assert all(path.read_bytes() == eval_photos.jpeg(path.stem) for path in paths)
