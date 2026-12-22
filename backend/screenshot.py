"""Takes a screenshot in memory. Nothing is written to disk."""
import base64
import io

from PIL import ImageGrab

# Smaller images are much faster for a local model to read.
MAX_SIZE = (1280, 1280)


class ScreenshotError(Exception):
    pass


def _grab():
    try:
        return ImageGrab.grab()
    except Exception as error:  # Pillow raises different errors per system
        raise ScreenshotError(
            "Could not capture the screen. Make sure Windows is unlocked and try again."
        ) from error


def _encode(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def capture():
    """Return the primary screen as a base64 PNG."""
    image = _grab()
    image.thumbnail(MAX_SIZE)  # shrinks only, keeps the shape
    return _encode(image)


def capture_for_agent():
    """Return (base64 PNG, image size, real screen size).

    Sides are multiples of 28 and the area is under 1 million pixels, so the
    model should not resize the image again and its coordinates stay accurate.
    """
    image = _grab()
    width, height = image.size
    scale = min(1, (1_000_000 / (width * height)) ** 0.5)
    size = (int(width * scale) // 28 * 28, int(height * scale) // 28 * 28)
    return _encode(image.resize(size)), size, (width, height)
