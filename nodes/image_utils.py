"""Reference image normalization for the Model Studio API.

The API accepts a reference image as a public URL, an ``oss://`` reference, or
a base64 data URL. A ComfyUI ``IMAGE`` tensor has to become the last of those,
and it has to satisfy the API's limits:

* single image <= 30 MB
* aspect ratio (w/h) <= 8:1
* single edge in [240, 8000] px

A ``LoadImage`` output can easily break those, so instead of rejecting the
workflow the image is scaled and re-encoded until it fits. Every adjustment is
logged so the user can see what happened.
"""

import base64
import io
import logging

import torch
from PIL import Image

from .constants import (
    IMAGE_MAX_BYTES,
    IMAGE_MAX_EDGE,
    IMAGE_MAX_RATIO,
    IMAGE_MIN_EDGE,
)

LOGGER = logging.getLogger("happywan")


def tensor_to_pil(tensor) -> Image.Image:
    """Convert a ComfyUI ``[1, H, W, 3]`` float tensor in 0-1 to a PIL image."""
    frame = tensor[0] if tensor.dim() == 4 else tensor
    frame = frame.clamp(0.0, 1.0).mul(255.0).round().to("cpu", torch.uint8)
    return Image.fromarray(frame.numpy(), mode="RGB")


def _scale_to_limits(width: int, height: int, min_edge: int, max_edge: int, max_ratio: float) -> tuple[int, int]:
    """Return the largest size within the API's edge and aspect ratio limits."""
    scale = 1.0
    longest = max(width, height)
    shortest = min(width, height)
    if longest > max_edge:
        scale = min(scale, max_edge / longest)
    if shortest * scale < min_edge:
        scale = max(scale, min_edge / shortest)
    ratio = width / height
    if ratio > max_ratio:
        scale = min(scale, max_ratio / ratio)
    elif ratio < 1 / max_ratio:
        scale = min(scale, ratio * max_ratio)
    new_w = max(min_edge, min(max_edge, int(round(width * scale))))
    new_h = max(min_edge, min(max_edge, int(round(height * scale))))
    return new_w, new_h


def _encode(image: Image.Image, fmt: str) -> bytes:
    buffer = io.BytesIO()
    if fmt == "PNG":
        image.save(buffer, format="PNG", optimize=True)
    else:
        image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def normalize_image(
    tensor,
    label: str,
    max_bytes: int = IMAGE_MAX_BYTES,
    min_edge: int = IMAGE_MIN_EDGE,
    max_edge: int = IMAGE_MAX_EDGE,
    max_ratio: float = IMAGE_MAX_RATIO,
) -> str:
    """Return a ``data:image/...;base64,...`` string the API will accept."""
    image = tensor_to_pil(tensor)
    width, height = image.size

    new_w, new_h = _scale_to_limits(width, height, min_edge, max_edge, max_ratio)
    if (new_w, new_h) != (width, height):
        image = image.resize((new_w, new_h), Image.LANCZOS)
        LOGGER.info(
            "[HappyWan] %s resized %dx%d -> %dx%d (edge/ratio limit)",
            label,
            width,
            height,
            new_w,
            new_h,
        )

    fmt = "PNG"
    payload = _encode(image, fmt)
    if len(payload) > max_bytes:
        fmt = "JPEG"
        payload = _encode(image, fmt)
        LOGGER.info("[HappyWan] %s re-encoded as JPEG (size limit)", label)

    # Keep halving until the payload fits, in case JPEG is still too large.
    while len(payload) > max_bytes:
        width, height = image.size
        new_w = max(min_edge, width // 2)
        new_h = max(min_edge, height // 2)
        if (new_w, new_h) == (width, height):
            break
        image = image.resize((new_w, new_h), Image.LANCZOS)
        payload = _encode(image, fmt)
        LOGGER.info("[HappyWan] %s downscaled to %dx%d (size limit)", label, new_w, new_h)

    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:{mime};base64,{encoded}"
