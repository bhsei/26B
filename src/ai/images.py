"""Image helpers shared by the scripts, the evaluation and the backend adapter.

Only drawn (synthetic) photos are built here. Real photos never go to a free tier.
"""

from io import BytesIO

from PIL import Image, ImageDraw

MAX_SIDE = 384


def to_jpeg_384(image: Image.Image) -> bytes:
    # Small upload; the token cost is set by mediaResolution=LOW in the request.
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    output = BytesIO()
    image.save(output, format="JPEG", quality=85)
    return output.getvalue()


def jpeg_bytes_to_384(data: bytes) -> bytes:
    """Resize an already checked JPEG (the backend keeps up to 1024 px) for the model."""
    with Image.open(BytesIO(data)) as image:
        image.load()
        return to_jpeg_384(image)


def synthetic_cafe_photo() -> Image.Image:
    """A drawn café table with a cup and a glass; no real photo is needed."""
    image = Image.new("RGB", (640, 480), (232, 218, 196))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 300, 640, 480), fill=(140, 96, 60))
    draw.text((230, 40), "CAFE  MENU: coffee  tea  water", fill=(40, 40, 40))
    draw.rectangle((180, 220, 260, 300), fill=(250, 250, 250), outline=(80, 80, 80))
    draw.ellipse((260, 240, 290, 270), outline=(80, 80, 80), width=5)
    draw.polygon([(400, 180), (460, 180), (450, 300), (410, 300)], fill=(200, 225, 240))
    return image
