"""Takes a screenshot in memory. Nothing is written to disk."""
import base64
import io

from PIL import ImageGrab

# Smaller images are much faster for a local model to read.
MAX_SIZE = (1280, 1280)


class ScreenshotError(Exception):
    pass


def capture():
    """Return the primary screen as a base64 PNG."""
    try:
        image = ImageGrab.grab()
        image.thumbnail(MAX_SIZE)  # shrinks only, keeps the shape
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
    except Exception as error:  # Pillow raises different errors per system
        raise ScreenshotError(
            "Could not capture the screen. Make sure Windows is unlocked and try again."
        ) from error
    return base64.b64encode(buffer.getvalue()).decode("ascii")
