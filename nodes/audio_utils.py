"""Reference audio encoding and subtitle rendering for HappyShrimp.

The music API accepts a reference clip as a public URL or a base64 data URI.
A ComfyUI ``AUDIO`` value is an in-memory waveform, so it is encoded to 16-bit
PCM WAV and inlined. WAV is uncompressed, which can push a long clip past the
API's 25 MB limit, so an oversized payload is re-encoded to MP3 instead of
failing the workflow. The conversion is logged so the user can see it happen.

The API also returns per-line lyric timings, which are rendered to SRT here.
"""

import base64
import io
import logging
import wave

import av
import torch

from .constants import MP3_BITRATE, REF_AUDIO_MAX_BYTES

LOGGER = logging.getLogger("happywan")

WAV_MIME = "audio/wav"
MP3_MIME = "audio/mpeg"
SAMPLE_WIDTH = 2  # 16-bit PCM


def _waveform_and_rate(value: dict, index: int) -> tuple[torch.Tensor, int]:
    """Return the waveform as ``[channels, frames]`` and its sample rate.

    comfy_api declares the key as ``sampler_rate``, but LoadAudio and the other
    audio helpers emit ``sample_rate``. Accept either.
    """
    waveform = value["waveform"]
    sample_rate = int(value.get("sample_rate") or value.get("sampler_rate") or 0)

    if waveform.dim() == 3:
        return waveform[0], sample_rate
    if waveform.dim() == 2:
        return waveform, sample_rate
    raise ValueError(
        f"HappyWan: ref_audio_{index} has an unexpected waveform shape "
        f"{tuple(waveform.shape)}."
    )


def _pcm_bytes(waveform: torch.Tensor) -> bytes:
    """Encode a ``[channels, frames]`` float waveform to interleaved int16 PCM."""
    return (
        waveform.transpose(0, 1)
        .clamp(-1.0, 1.0)
        .mul(32767.0)
        .round()
        .to("cpu")
        .to(torch.int16)
        .numpy()
        .tobytes()
    )


def _encode_wav(waveform: torch.Tensor, sample_rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(int(waveform.shape[0]))
        handle.setsampwidth(SAMPLE_WIDTH)
        handle.setframerate(sample_rate)
        handle.writeframes(_pcm_bytes(waveform))
    return buffer.getvalue()


def _encode_mp3(waveform: torch.Tensor, sample_rate: int) -> bytes:
    """Encode a ``[channels, frames]`` float waveform to MP3 with PyAV."""
    if waveform.dim() == 3:
        waveform = waveform[0]
    channels = int(waveform.shape[0])
    layout = "mono" if channels == 1 else "stereo"
    buffer = io.BytesIO()
    container = av.open(buffer, mode="w", format="mp3")
    stream = container.add_stream("libmp3lame", rate=sample_rate, layout=layout)
    stream.bit_rate = MP3_BITRATE
    # Planar fltp with a [channels, frames] array: a packed [1, N] array is read
    # as mono, which would downmix stereo and double the duration.
    frame = av.AudioFrame.from_ndarray(
        waveform.float().numpy(),
        format="fltp",
        layout=layout,
    )
    frame.sample_rate = sample_rate
    frame.pts = 0
    container.mux(stream.encode(frame))
    container.mux(stream.encode(None))
    container.close()
    return buffer.getvalue()


def _data_uri(mime: str, payload: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(payload).decode('ascii')}"


def normalize_ref_audio(value, index: int) -> str:
    """Return a reference audio as a URL or a base64 data URI.

    A ``STRING`` is returned as-is. An ``AUDIO`` is inlined as WAV; when that
    payload exceeds the API's size limit it is re-encoded to MP3, and the
    conversion is logged. If even the MP3 is too large the clip is refused with
    the public-URL alternative in the message.
    """
    if isinstance(value, str):
        return value

    waveform, sample_rate = _waveform_and_rate(value, index)
    frames = int(waveform.shape[-1])
    duration = frames / sample_rate if sample_rate > 0 else 0.0

    payload = _encode_wav(waveform, sample_rate)
    if len(payload) <= REF_AUDIO_MAX_BYTES:
        LOGGER.info(
            "[HappyWan] ref_audio_%d inlined as WAV (%d KB, %.1fs)",
            index,
            len(payload) // 1024,
            duration,
        )
        return _data_uri(WAV_MIME, payload)

    payload = _encode_mp3(waveform, sample_rate)
    LOGGER.info(
        "[HappyWan] ref_audio_%d WAV over limit, converted to MP3 (%d KB, %.1fs)",
        index,
        len(payload) // 1024,
        duration,
    )
    if len(payload) > REF_AUDIO_MAX_BYTES:
        raise ValueError(
            f"HappyWan: ref_audio_{index} is {duration:.1f}s long and still "
            f"exceeds the {REF_AUDIO_MAX_BYTES // (1024 * 1024)} MB limit after "
            f"MP3 encoding. Use a shorter clip, or host it at a public URL and "
            f"pass that string."
        )
    return _data_uri(MP3_MIME, payload)


def _timestamp(milliseconds: int) -> str:
    """Format milliseconds as the SRT ``HH:MM:SS,mmm`` timestamp."""
    total = max(0, int(milliseconds))
    hours, remainder = divmod(total, 3600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def timed_lyrics_to_srt(entries) -> str:
    """Render the API's ``timed_lyrics`` array to SRT text.

    Returns an empty string for a missing or empty list, so an instrumental
    song produces no subtitle rather than an error.
    """
    if not entries:
        return ""
    cues = []
    for index, entry in enumerate(entries, start=1):
        start = _timestamp(entry.get("start_ms") or 0)
        end = _timestamp(entry.get("end_ms") or 0)
        text = entry.get("text") or ""
        cues.append(f"{index}\n{start} --> {end}\n{text}\n")
    return "\n".join(cues)
