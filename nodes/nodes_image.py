"""Qwen-Image 3.5 generation node.

One node covers text-to-image and reference-to-image: the API's only difference
is whether the request content carries an ``{"image": ...}`` item, so an
Autogrow reference slot with a minimum of zero decides the mode. No reference
connected means text-to-image; one or more means reference-to-image.
"""

import logging
import math

from comfy_api.latest import io

from . import client, config, image_utils

LOGGER = logging.getLogger("happywan")

MODEL_ID = "qwen-image-3.5"

ASPECT_RATIOS = ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "21:9", "9:21"]

# The API accepts a total pixel count from 512*512 to 2048*2048 and an aspect
# ratio from 1:8 to 8:1.
MIN_TOTAL_PIXELS = 512 * 512
MAX_TOTAL_PIXELS = 2048 * 2048
MAX_RATIO = 8.0

# Qwen-Image 3.5 reference image limits, which differ from the video API's.
REF_IMAGE_MAX_BYTES = 10 * 1024 * 1024
REF_IMAGE_MIN_EDGE = 1
REF_IMAGE_MAX_EDGE = 8000
REF_IMAGE_MAX_RATIO = 10.0

MAX_REFERENCES = 10


def _snap(value: float, multiple: int) -> int:
    """Round ``value`` to the nearest multiple of ``multiple``."""
    return max(multiple, int(round(value / multiple)) * multiple)


def compute_size(aspect_ratio: str, megapixels: float, multiple: int) -> tuple[int, int]:
    """Return the ``(width, height)`` for the API's ``size`` string.

    The pair is snapped to ``multiple`` and clamped so the total pixel count
    stays within 512*512-2048*2048 and the ratio within 1:8-8:1. ``21:9`` and
    ``9:21`` exceed 8:1, so they are clamped and the clamp is logged.
    """
    rw, rh = (int(part) for part in aspect_ratio.split(":"))
    total = megapixels * 1_000_000
    width = math.sqrt(total * rw / rh)
    height = width * rh / rw

    width = _snap(width, multiple)
    height = _snap(height, multiple)

    ratio = width / height
    if ratio > MAX_RATIO:
        width = _snap(height * MAX_RATIO, multiple)
        LOGGER.info(
            "[HappyWan] aspect ratio %s exceeds %s:1; clamped to %dx%d",
            aspect_ratio,
            int(MAX_RATIO),
            width,
            height,
        )
    elif ratio < 1 / MAX_RATIO:
        height = _snap(width * MAX_RATIO, multiple)
        LOGGER.info(
            "[HappyWan] aspect ratio %s is below 1:%s; clamped to %dx%d",
            aspect_ratio,
            int(MAX_RATIO),
            width,
            height,
        )

    pixels = width * height
    if pixels > MAX_TOTAL_PIXELS:
        scale = math.sqrt(MAX_TOTAL_PIXELS / pixels)
        width = _snap(width * scale, multiple)
        height = _snap(height * scale, multiple)
        LOGGER.info(
            "[HappyWan] %d megapixels exceeds the 2048*2048 limit; clamped to %dx%d",
            int(megapixels),
            width,
            height,
        )
    elif pixels < MIN_TOTAL_PIXELS:
        scale = math.sqrt(MIN_TOTAL_PIXELS / pixels)
        width = _snap(width * scale, multiple)
        height = _snap(height * scale, multiple)
        LOGGER.info(
            "[HappyWan] %s megapixels is below the 512*512 limit; clamped to %dx%d",
            megapixels,
            width,
            height,
        )

    return width, height
