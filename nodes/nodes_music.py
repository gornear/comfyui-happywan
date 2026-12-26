"""The HappyShrimp music generation node.

HappyShrimp 2.0 generates a song from a prompt, from custom lyrics, or by
referencing up to three audio clips (cover, lyric edit, segment edit). The
async flow is the same as HappyWan's: create a task, then poll it. The song
comes back as a ComfyUI ``AUDIO`` value, alongside the lyrics, the API's
per-line timings, and an SRT rendering of those timings.

The API is only available in cn-beijing, so the credential's region is checked
before the request is sent.
"""

import io as _io
import json
import logging

import av
import numpy as np
import torch

from comfy_api.latest import io

from . import audio_utils, client, config
from .constants import (
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TIMEOUT,
    MAX_REF_AUDIOS,
    MUSIC_MODEL,
    MUSIC_REGION,
    MUSIC_SAMPLE_RATE,
)

LOGGER = logging.getLogger("happywan")


def build_music_body(
    prompt: str, lyrics: str, title: str, ref_audios: list[str], enable_aigc_watermark: bool
) -> dict:
    """Assemble a music create-task request body.

    ``lyrics``, ``title``, and ``ref_audios`` are omitted when empty, matching
    the API's optional fields.
    """
    music_input: dict = {"prompt": prompt}
    if lyrics:
        music_input["lyrics"] = lyrics
    if title:
        music_input["title"] = title
    if ref_audios:
        music_input["ref_audios"] = [{"url": url} for url in ref_audios]
    return {
        "model": MUSIC_MODEL,
        "input": music_input,
        "parameters": {"enable_aigc_watermark": bool(enable_aigc_watermark)},
    }


def decode_audio(data: bytes) -> dict:
    """Decode downloaded MP3 or WAV bytes into a ComfyUI AUDIO value."""
    buffer = av.open(_io.BytesIO(data))
    stream = buffer.streams.audio[0]
    sample_rate = stream.rate
    frames = []
    for frame in buffer.decode(stream):
        frames.append(frame.to_ndarray())
    buffer.close()
    if not frames:
        raise client.HappyWanError("EmptyAudio", "The downloaded audio had no frames")

    # PyAV returns planar or packed float arrays; reshape to [channels, frames].
    samples = np.concatenate(frames, axis=-1)
    if samples.ndim == 1:
        samples = samples[None, :]
    waveform = torch.from_numpy(samples).float()
    if sample_rate != MUSIC_SAMPLE_RATE:
        waveform = torch.nn.functional.interpolate(
            waveform[None], size=int(waveform.shape[-1] * MUSIC_SAMPLE_RATE / sample_rate)
        )[0]
        sample_rate = MUSIC_SAMPLE_RATE
    return {"waveform": waveform[None], "sample_rate": sample_rate}


def _collect_ref_audios(slots: dict | None) -> list:
    """Return connected autogrow slot values, ordered by the numeric key suffix."""
    if not slots:
        return []
    ordered = sorted(
        slots.items(),
        key=lambda item: int(item[0].rsplit("_", 1)[-1]) if item[0].rsplit("_", 1)[-1].isdigit() else 0,
    )
    return [value for _, value in ordered if value is not None]


def _autogrow_ref_audios() -> io.Autogrow.Input:
    return io.Autogrow.Input(
        "ref_audios",
        optional=True,
        template=io.Autogrow.TemplatePrefix(
            input=io.MultiType.Input("ref_audio", [io.Audio, io.String]),
            prefix="ref_audio_",
            min=0,
            max=MAX_REF_AUDIOS,
        ),
        tooltip=(
            "Reference audio: a ComfyUI AUDIO (inlined as WAV, or MP3 when the "
            "WAV exceeds the size limit) or a URL/oss:// string. Up to 3 clips; "
            "refer to them as 'audio 1', 'audio 2' in the prompt."
        ),
    )


class HappyShrimpMusic(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="HappyShrimp_Music",
            display_name="HappyShrimp Music",
            category="api node/HappyWan",
            description=(
                "Generate a song with HappyShrimp 2.0 from a prompt, from custom "
                "lyrics, or by referencing up to 3 audio clips. Returns the song "
                "as AUDIO, plus the lyrics, the per-line timings, and an SRT "
                "rendering. cn-beijing only."
            ),
            inputs=[
                io.Combo.Input(
                    "api_key_name",
                    options=config.list_api_key_names() or ["<none>"],
                    tooltip="Which entry of api_keys.json to use. Must be a cn-beijing credential.",
                ),
                io.String.Input(
                    "prompt",
                    default="",
                    multiline=True,
                    tooltip=(
                        "Required. Describes the style, mood, instruments, vocals, "
                        "structure, and duration (10 s to 10 min)."
                    ),
                ),
                io.String.Input(
                    "lyrics",
                    default="",
                    multiline=True,
                    tooltip=(
                        "Optional custom lyrics, sung verbatim. Supports [Verse], "
                        "[Chorus] section tags. Leave empty to let the model write them."
                    ),
                ),
                io.String.Input(
                    "title",
                    default="",
                    tooltip="Optional song title. Leave empty to let the model choose one.",
                ),
                _autogrow_ref_audios(),
                io.Boolean.Input(
                    "enable_aigc_watermark",
                    default=False,
                    tooltip="Add an audible 'AI generated' watermark at the end of the song.",
                ),
                io.Boolean.Input(
                    "non_blocking",
                    default=False,
                    tooltip="Return the task id immediately instead of waiting for the song.",
                ),
                io.Int.Input("timeout", default=DEFAULT_TIMEOUT, min=300, max=86400),
                io.Float.Input("poll_interval", default=DEFAULT_POLL_INTERVAL, min=1.0, max=60.0, step=1.0),
            ],
            outputs=[
                io.Audio.Output("audio"),
                io.String.Output("task_id"),
                io.String.Output("status"),
                io.String.Output("title"),
                io.String.Output("lyrics", tooltip="Final lyrics; empty for an instrumental song."),
                io.String.Output(
                    "timed_lyrics",
                    tooltip="The API's per-line timings as JSON; empty for an instrumental song.",
                ),
                io.String.Output(
                    "srt",
                    tooltip="SRT rendered from timed_lyrics; empty for an instrumental song.",
                ),
            ],
        )

    @classmethod
    async def execute(cls, **kwargs) -> io.NodeOutput:
        prompt = (kwargs.get("prompt") or "").strip()
        if not prompt:
            raise ValueError(
                "HappyShrimp Music: a prompt is required. Describe the song you want, "
                "for example 'a 60 second upbeat Chinese folk song with acoustic guitar'."
            )

        creds = config.get_credentials(kwargs["api_key_name"])
        if creds["region"] != MUSIC_REGION:
            raise ValueError(
                f"HappyShrimp Music: HappyShrimp is only available in {MUSIC_REGION}, "
                f"but this credential uses region '{creds['region']}'. Use a "
                f"{MUSIC_REGION} credential."
            )

        ref_audios = [
            audio_utils.normalize_ref_audio(value, index)
            for index, value in enumerate(_collect_ref_audios(kwargs.get("ref_audios")))
        ]
        body = build_music_body(
            prompt,
            (kwargs.get("lyrics") or "").strip(),
            (kwargs.get("title") or "").strip(),
            ref_audios,
            bool(kwargs.get("enable_aigc_watermark")),
        )
        LOGGER.info(
            "[HappyWan] submitting %s (ref_audios=%d, lyrics=%s)",
            MUSIC_MODEL,
            len(ref_audios),
            "yes" if body["input"].get("lyrics") else "no",
        )
        task_id = await client.create_music_task(
            creds["apiKey"], creds["workspaceId"], creds["region"], body
        )

        if kwargs.get("non_blocking"):
            LOGGER.info("[HappyWan] submitted music task %s (non-blocking)", task_id)
            return io.NodeOutput(None, task_id, "PENDING", "", "", "", "")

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
            LOGGER.info("[HappyWan] music task %s still %s at timeout", task_id, status)
            return io.NodeOutput(None, task_id, status, "", "", "", "")

        audio_url = task.get("audio_url")
        if not audio_url:
            raise client.HappyWanError("MissingAudio", f"Task {task_id} succeeded without an audio_url")
        data = await client.download_audio(audio_url)
        audio = decode_audio(data)

        timed_lyrics = task.get("timed_lyrics")
        timed_json = json.dumps(timed_lyrics, ensure_ascii=False, indent=2) if timed_lyrics else ""
        srt = audio_utils.timed_lyrics_to_srt(timed_lyrics)
        LOGGER.info(
            "[HappyWan] music task %s finished (%d bytes, lyrics=%s)",
            task_id,
            len(data),
            "yes" if task.get("lyrics") else "no",
        )
        return io.NodeOutput(
            audio,
            task_id,
            task.get("task_status") or "SUCCEEDED",
            task.get("title") or "",
            task.get("lyrics") or "",
            timed_json,
            srt,
        )
