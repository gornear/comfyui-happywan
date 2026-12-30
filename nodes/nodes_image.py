"""Qwen-Image 3.5 generation node.

One node covers text-to-image and reference-to-image: the API's only difference
is whether the request content carries an ``{"image": ...}`` item, so an
Autogrow reference slot with a minimum of zero decides the mode. No reference
connected means text-to-image; one or more means reference-to-image.
"""

import logging
import math

import torch

from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker

from . import client, config, image_utils
from .constants import DEFAULT_POLL_INTERVAL, DEFAULT_TIMEOUT
from .nodes_video import _decode_last_frame as _decode_image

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


def _snap_up(value: float, multiple: int) -> int:
    """Round ``value`` up to a multiple of ``multiple``.

    Used when scaling to the minimum pixel count: rounding to the nearest
    multiple can land below the minimum, which the API rejects.
    """
    return max(multiple, math.ceil(value / multiple) * multiple)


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
        width = _snap_up(width * scale, multiple)
        height = _snap_up(height * scale, multiple)
        LOGGER.info(
            "[HappyWan] %s megapixels is below the 512*512 limit; clamped to %dx%d",
            megapixels,
            width,
            height,
        )

    return width, height


def collect_references(slots: dict | None) -> list[str]:
    """Return connected reference values, ordered by the numeric key suffix."""
    if not slots:
        return []
    ordered = sorted(
        slots.items(),
        key=lambda item: int(item[0].rsplit("_", 1)[-1]) if item[0].rsplit("_", 1)[-1].isdigit() else 0,
    )
    return [value for _, value in ordered if value is not None]


def build_body(
    prompt: str,
    negative_prompt: str,
    size: str,
    n: int,
    prompt_extend: bool,
    prompt_extend_mode: str,
    watermark: bool,
    seed: int,
    consistent_edit: bool,
    image_urls: list[str],
    force_rgba: bool,
    enable_thinking: bool,
) -> dict:
    """Assemble a Qwen-Image generation request body.

    Reference images come first in the content array, then the text. With no
    reference the request is text-to-image, so ``consistent_edit`` is omitted.
    ``force_rgba`` and ``consistent_edit`` are mutually exclusive, so
    ``consistent_edit`` is also omitted when ``force_rgba`` is set.
    """
    content: list[dict] = [{"image": url} for url in image_urls]
    content.append({"text": prompt})

    parameters: dict = {
        "n": int(n),
        "size": size,
        "prompt_extend": bool(prompt_extend),
        "prompt_extend_mode": prompt_extend_mode,
        "watermark": bool(watermark),
        "force_rgba": bool(force_rgba),
    }
    if negative_prompt:
        parameters["negative_prompt"] = negative_prompt
    if seed:
        parameters["seed"] = int(seed)
    if prompt_extend:
        parameters["enable_thinking"] = bool(enable_thinking)
    if image_urls and not force_rgba:
        parameters["consistent_edit"] = bool(consistent_edit)

    return {
        "model": MODEL_ID,
        "input": {"messages": [{"role": "user", "content": content}]},
        "parameters": parameters,
    }


def extract_image_urls(payload: dict) -> list[str]:
    """Return every image URL in a Qwen-Image response payload."""
    return [
        item["image"]
        for choice in (payload.get("output") or {}).get("choices") or []
        for item in (choice.get("message") or {}).get("content") or []
        if item.get("image")
    ]


async def download_images(urls: list[str]) -> torch.Tensor:
    """Download and decode every URL into one ``[n, H, W, 3]`` batch."""
    frames = [_decode_image(await client.download_image(url)) for url in urls]
    return torch.cat(frames, dim=0)


def _normalize_references(values: list) -> list[str]:
    """Convert IMAGE tensors to data URLs and pass STRING references through."""
    result = []
    for index, value in enumerate(values):
        if isinstance(value, str):
            result.append(value)
        else:
            result.append(
                image_utils.normalize_image(
                    value,
                    f"reference_image_{index}",
                    max_bytes=REF_IMAGE_MAX_BYTES,
                    min_edge=REF_IMAGE_MIN_EDGE,
                    max_edge=REF_IMAGE_MAX_EDGE,
                    max_ratio=REF_IMAGE_MAX_RATIO,
                )
            )
    return result


class HappyWanQwenImage(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyWan_QwenImage",
            display_name="HappyWan Qwen Image",
            category="api node/HappyWan",
            description=(
                "Generate or edit an image with Qwen-Image 3.5. Connect no reference "
                "image for text-to-image; connect one or more for reference-to-image."
            ),
            inputs=[
                io.Combo.Input(
                    "api_key_name",
                    options=config.list_api_key_names() or ["<none>"],
                    tooltip="Which entry of api_keys.json to use.",
                ),
                io.String.Input(
                    "prompt",
                    default="",
                    multiline=True,
                    tooltip="Text prompt describing the image to generate or the edit to make.",
                ),
                io.String.Input(
                    "negative_prompt",
                    default="",
                    multiline=True,
                    tooltip="What to avoid. Up to 500 characters; empty means omitted.",
                ),
                io.Combo.Input("aspect_ratio", options=ASPECT_RATIOS, default="1:1"),
                io.Float.Input(
                    "megapixels",
                    default=2.0,
                    min=0.25,
                    max=4.0,
                    step=0.05,
                    tooltip="Target output size in megapixels, before the API's 2048*2048 clamp.",
                ),
                io.Int.Input(
                    "multiple",
                    default=32,
                    min=8,
                    max=128,
                    step=8,
                    tooltip="Width and height snap to this multiple.",
                ),
                io.Int.Input("n", default=1, min=1, max=6, tooltip="How many images to generate."),
                io.Boolean.Input("prompt_extend", default=True, tooltip="Let the model rewrite the prompt."),
                io.Combo.Input("prompt_extend_mode", options=["agent", "direct"], default="agent"),
                io.Boolean.Input("watermark", default=False, tooltip="Add the Qwen-Image watermark."),
                io.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=2147483647,
                    tooltip="0 means random; any other value is sent as-is.",
                ),
                io.Int.Input("timeout", default=300, min=30, max=3600),
                io.Float.Input(
                    "poll_interval",
                    default=DEFAULT_POLL_INTERVAL,
                    min=1.0,
                    max=60.0,
                    step=1.0,
                ),
                io.Boolean.Input(
                    "non_blocking",
                    default=False,
                    tooltip="Return the task id immediately instead of waiting.",
                ),
                io.Autogrow.Input(
                    "reference_images",
                    optional=True,
                    template=io.Autogrow.TemplatePrefix(
                        input=io.MultiType.Input("reference_image", [io.Image, io.String]),
                        prefix="reference_image_",
                        min=0,
                        max=MAX_REFERENCES,
                    ),
                    tooltip=(
                        "Reference images: a ComfyUI IMAGE or a URL/oss:// string. "
                        "Leave empty for text-to-image."
                    ),
                ),
                io.Boolean.Input(
                    "consistent_edit",
                    default=True,
                    tooltip=(
                        "Keep unedited parts consistent. Sent only when a reference is "
                        "connected and force_rgba is off."
                    ),
                ),
                io.Boolean.Input(
                    "force_rgba",
                    default=False,
                    tooltip=(
                        "Force a transparent RGBA output. Mutually exclusive with "
                        "consistent_edit, which is then not sent."
                    ),
                ),
                io.Boolean.Input(
                    "enable_thinking",
                    default=False,
                    tooltip=(
                        "Let the model think while rewriting the prompt. Adds generation "
                        "time, not cost. Only sent when prompt_extend is on."
                    ),
                ),
            ],
            outputs=[
                io.Image.Output("image"),
                io.String.Output("task_id", tooltip="Pass to HappyWan Qwen Query Task to fetch the result later."),
                io.String.Output("image_urls", tooltip="One URL per line, valid 24 hours."),
                io.String.Output("request_id"),
            ],
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        references = _normalize_references(collect_references(kwargs.get("reference_images")))
        width, height = compute_size(
            kwargs["aspect_ratio"], float(kwargs["megapixels"]), int(kwargs["multiple"])
        )
        body = build_body(
            prompt=kwargs.get("prompt") or "",
            negative_prompt=kwargs.get("negative_prompt") or "",
            size=f"{width}*{height}",
            n=kwargs["n"],
            prompt_extend=kwargs["prompt_extend"],
            prompt_extend_mode=kwargs["prompt_extend_mode"],
            watermark=kwargs["watermark"],
            seed=kwargs["seed"],
            consistent_edit=kwargs["consistent_edit"],
            image_urls=references,
            force_rgba=kwargs["force_rgba"],
            enable_thinking=kwargs["enable_thinking"],
        )

        creds = config.get_credentials(kwargs["api_key_name"])
        LOGGER.info(
            "[HappyWan] submitting %s (size=%s, n=%s, references=%d)",
            MODEL_ID,
            body["parameters"]["size"],
            body["parameters"]["n"],
            len(references),
        )
        task_id = await client.create_image_task(
            creds["apiKey"], creds["workspaceId"], creds["region"], body
        )

        if kwargs.get("non_blocking"):
            LOGGER.info("[HappyWan] submitted image task %s (non-blocking)", task_id)
            reason = "Non-blocking mode returns no image. Query the task id later."
            return io.NodeOutput(
                ExecutionBlocker(reason),
                task_id,
                f"Non-blocking: no image yet. Query task {task_id} with HappyWan Qwen Query Task.",
                "",
            )

        task = await client.wait_for_task(
            creds["apiKey"],
            creds["workspaceId"],
            creds["region"],
            task_id,
            timeout=float(kwargs.get("timeout") or DEFAULT_TIMEOUT),
            poll_interval=float(kwargs.get("poll_interval") or DEFAULT_POLL_INTERVAL),
        )
        if task.get("task_status") != "SUCCEEDED":
            status = task.get("task_status") or "RUNNING"
            LOGGER.info("[HappyWan] image task %s still %s at timeout", task_id, status)
            reason = (
                f"Timed out after {int(float(kwargs.get('timeout') or DEFAULT_TIMEOUT))}s; "
                f"the image is not ready yet (task status: {status}). "
                f"Query task {task_id} later with HappyWan Qwen Query Task."
            )
            return io.NodeOutput(
                ExecutionBlocker(reason),
                task_id,
                f"Timed out after {int(float(kwargs.get('timeout') or DEFAULT_TIMEOUT))}s "
                f"(status: {status}). Query task {task_id} with HappyWan Qwen Query Task.",
                "",
            )

        urls = extract_image_urls({"output": task})
        if not urls:
            raise client.HappyWanError(
                "MissingImage", f"Task {task_id} succeeded without an image URL: {task}"
            )
        batch = await download_images(urls)
        LOGGER.info("[HappyWan] image task %s returned %d image(s)", task_id, len(urls))
        return io.NodeOutput(batch, task_id, "\n".join(urls), str(task.get("request_id") or ""))
