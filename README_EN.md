# comfyui-happywan

English | [中文说明](README.md)

ComfyUI nodes for **Alibaba Cloud Model Studio (百炼)** **HappyWan** all-in-one
reference video generation. The pack calls the Model Studio HTTP API directly
and turns the generated video into a normal ComfyUI `VIDEO` value, so it can be
saved, previewed, or fed into other nodes.

HappyWan supports text-to-video, image-to-video (first frame / last frame /
both), reference-to-video, video edit, and video extend. It generates up to 45
seconds at 24 fps by default, with up to 70 reference inputs (50 images, 10
videos, 10 audios).

The pack also covers **HappyShrimp** music generation (text-to-music, custom
lyrics, reference-audio cover / edit) and **Qwen-Image 3.5** image generation
and editing (one node: no reference means text-to-image, 1–10 references means
reference-to-image).

> **Why HappyWan Task List**: Model Studio video generation is asynchronous, so
> a submission has to be polled for its result. The **HappyWan Task List** node
> browses, auto-refreshes, and cancels queued tasks over HTTP, outside the
> ComfyUI queue, so it keeps working while a generation is running.

## Preview
![preview](img/example.jpg)

![preview](img/example2.jpg)

![preview](img/example3.jpg)

## Features

| Node | Description |
|---|---|
| **HappyWan Text to Video** | Generate from a text prompt |
| **HappyWan Image to Video** | First frame, last frame, or both |
| **HappyWan Reference to Video** | Reference images / videos / audio |
| **HappyWan Video Edit** | Edit a reference video with a text instruction |
| **HappyWan Video Extend** | Extend a reference video with a text instruction |
| **HappyWan Query Task** | Fetch one task by id and wait for its video |
| **HappyWan Task List** | Browse, auto-refresh, and cancel queued tasks, outside the ComfyUI queue |
| **Bailian LLM** | Calls Model Studio's OpenAI-compatible chat endpoint and returns text, for turning a user prompt into a video prompt or describing an image. Supports up to 5 images for vision models; its model dropdown lists only text and vision models (any id can still be typed) |
| **HappyShrimp Music** | Generate a song with HappyShrimp 2.0: text-to-music (model-written lyrics), custom lyrics, or reference-audio cover / edit. Outputs `AUDIO`, lyrics, per-line timings (JSON), and an SRT subtitle |
| **HappyWan Qwen Image** | Generate or edit an image with Qwen-Image 3.5. **No reference connected means text-to-image; 1–10 references means reference-to-image.** Submits asynchronously and outputs `IMAGE` and a `task_id`, ready for `SaveImage` |
| **HappyWan Qwen Query Task** | Fetch a Qwen-Image task by `task_id` and wait for its `IMAGE`. Use it to recover a result lost to a network drop |

Other features:

- Every generation node has a **model** combo: `happywan` (standard, default,
  cheaper) or `happywan-prime` (faster, output costs 50% more)
- Blocking (wait for the video) and non-blocking (return the task id) modes
- Reference media: images / audio can come from local ComfyUI nodes, a public URL,
  or an `oss://` reference; **a reference video can only be a public URL or an
  `oss://` reference string passed from a text node** (Load Video is not supported)

## HappyShrimp music generation

**HappyShrimp Music** generates a song with HappyShrimp 2.0 and returns it as a
ComfyUI `AUDIO` value, so it can go to `SaveAudio` or feed a HappyWan node as
reference audio. One node covers all three usages, distinguished by the
combination of `prompt`, `lyrics`, and `ref_audios`:

| Usage | How to fill it in |
|---|---|
| Text-to-music (model writes lyrics) | `prompt` only |
| Text-to-music (custom lyrics) | `prompt` + `lyrics` (optional `title`); the lyrics are sung verbatim, not rewritten |
| Reference-to-music / music edit | `prompt` + 1–3 `ref_audios`; refer to them as "audio 1", "audio 2" in the prompt |

- **Duration goes in `prompt`** (10 s to 10 min); there is no separate parameter.
- **Instrumental**: write "instrumental, no vocals" in `prompt`; no lyrics are returned.
- **cn-beijing only**: the credential's `region` must be `cn-beijing`, otherwise the node refuses with a message.
- **Reference audio**: 1–3 clips, MP3 / WAV, 320 KB–25 MB, 16–48 kHz, 10 s–10 min each. A ComfyUI `AUDIO` is encoded to 16-bit PCM WAV and inlined; **when the WAV exceeds 25 MB it is converted to MP3 and inlined**, and the conversion is logged in the ComfyUI console. A public URL or base64 data URI also works.
- **Outputs**: `audio` (44.1 kHz stereo), `task_id`, `status`, `title`, `lyrics`, `timed_lyrics` (the API's per-line timings as a JSON string), and `srt` (subtitles rendered from `timed_lyrics`). For an instrumental song `lyrics` / `timed_lyrics` / `srt` are empty strings, not an error.
- **Watermark**: `enable_aigc_watermark` defaults to off.

The workflow `workflow/happyshrimp_to_audio.json` shows the full wiring: `audio`
to `ArkSD Save Audio`, `srt` to `ArkSD Save Subtitle`, and `timed_lyrics` to
`Preview Any`. The `srt` output can also go to a Preview as Text node to read
the subtitles directly. The ArkSD nodes come from
[comfyui-arksd](https://github.com/gornear/comfyui-arksd).

It also wires in two **Bailian LLM** nodes: type what you want into `User Input`,
and one LLM writes the music prompt from the `System Prompt`'s
HappyShrimp music-prompt-architect ruleset (style + theme + vocals and arrangement,
segmented descriptions, "audio 1 / audio 2" references, and so on), shown in the
`Music Prompt` preview before it feeds the HappyShrimp node's `prompt`. The other
LLM writes the lyrics from the `Lyrics System Prompt`'s lyricist ruleset, shown in
the `Lyrics` preview before it feeds `lyrics`. Disconnect either link to write that
field yourself, or leave `lyrics` empty to let the model write the words.

## Qwen-Image 3.5 image generation and editing

**HappyWan Qwen Image** generates or edits an image with Qwen-Image 3.5 and
returns it as a ComfyUI `IMAGE` value, ready for the official `SaveImage` node.
**Text-to-image and reference-to-image are the same node**; the only difference
is whether the reference slot is connected:

| Usage | How to fill it |
|---|---|
| Text to image | Fill `prompt` only; leave `reference_images` empty |
| Reference to image / edit | Fill `prompt` and connect 1–10 `reference_images` |

- **Resolution** comes from `aspect_ratio`, `megapixels`, and `multiple`
  (width/height snap), which the node turns into the API's `size`. Aspect
  ratios: `1:1`, `16:9`, `9:16`, `4:3`, `3:4`, `3:2`, `2:3`, `21:9`, `9:21`.
- **Size limits**: total pixels 512×512 to 2048×2048, aspect ratio 1:8 to 8:1.
  `21:9` and `9:21` exceed 8:1, so they are clamped to 8:1 / 1:8 and logged.
- **References**: 1–10 images, each ≤10 MB, each edge 1–8000 px, aspect ratio
  1:10 to 10:1. A ComfyUI `IMAGE` is scaled and re-encoded to fit; a public URL
  or `oss://` reference string passes through.
- **`n`**: 1–6 images. Multiple images become one batch, and `SaveImage` writes
  one file per batch item.
- **`consistent_edit`** is sent only when a reference is connected and
  `force_rgba` is off, to keep unedited parts consistent.
- **`force_rgba`**: force a transparent RGBA output. Mutually exclusive with
  `consistent_edit`, which is then not sent.
- **`enable_thinking`**: let the model think while rewriting the prompt. It
  adds generation time but not cost, since billing is per image. Sent only
  when `prompt_extend` is on.
- **`non_blocking`**: return the `task_id` immediately instead of waiting.
- **Outputs**: `image` (batch), `task_id`, `image_urls` (one URL per line, valid
  24 hours), and `request_id`.

### Async and recovering a result

The node uses the **asynchronous** endpoint: it submits, gets a `task_id`, then
polls until the image is ready. A network drop therefore **does not lose the
result** — paste the `task_id` into **HappyWan Qwen Query Task** to fetch the
image. **HappyWan Task List** browses recent image tasks. The `task_id` is
valid for 24 hours.

## Media rules

- **Image**: a ComfyUI `IMAGE` is inlined as base64. When it breaks the API
  limits (single edge `[240, 8000]`, aspect ratio ≤ 8:1, ≤ 30 MB) it is
  downscaled to fit instead of rejecting the workflow.
- **Audio**: a ComfyUI `AUDIO` is encoded to 16-bit PCM WAV and inlined. A clip
  longer than 45 s or larger than 15 MB is refused with the limit named.
- **Video**: the default ComfyUI **Load Video node is not supported**. A
  reference video is only accepted as a **public URL or an `oss://` reference
  string passed from a text node** (such as String / Primitive), because the API
  does not accept an inlined video. Connecting a local video to a reference
  video slot is refused with both ways forward.
- **String**: passed through unchanged, as a public URL or an `oss://` reference.

## 4K and HDR

- `resolution` supports `480P` / `720P` / `1080P` / **`4K`**. **4K is only on
  `happywan-prime`**, is 10-bit H.265/HEVC, and does not support `output_format=mov`.
- `ratio` adds **`UHD` (16:9)** and **`DCI` (17:9)** at 4K.
- `dynamic_range` selects `sdr` (default) or `hdr`; **HDR is only available at 4K**.
- **The image-to-video node does not support UHD 4K or DCI 4K.**
- An invalid combination (`happywan` + `4K`, or `hdr`/`UHD`/`DCI` without 4K) is
  refused before submitting, with a message naming the rule.

> **When saving with SaveVideo**: 4K output is HEVC (10-bit). ComfyUI's SaveVideo
> has no HEVC option, but keeping **`codec=auto` (the default)** saves the HEVC
> **as-is, without transcoding**, preserving 10-bit/HDR. Choosing `h264` manually
> transcodes to H264 and **loses the 10-bit/HDR**.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/gornear/comfyui-happywan.git
pip install -r comfyui-happywan/requirements.txt
```

Restart ComfyUI. The nodes appear under the `api node/HappyWan` category.

The only dependency is `httpx`, which ComfyUI already ships.

## Configure credentials

Create `api_keys.json` under `comfyui-happywan/` (copy `api_keys.json.example`):

```json
[
  {
    "customName": "Bailian-Main",
    "apiKey": "your-dashscope-api-key-here",
    "workspaceId": "your-workspace-id",
    "region": "cn-beijing"
  }
]
```

- `customName` is the only value a node exposes; the secret is never written
  into the workflow.
- `workspaceId` fills the `{WorkspaceId}` segment of the endpoint.
- `region` selects the region and defaults to `cn-beijing`. Options:
  `cn-beijing`, `ap-southeast-1`, `ap-northeast-1`, `eu-central-1`,
  `us-east-1`, `cn-hongkong`.

> The model, the endpoint URL, and the API key must all belong to the same
> region. A cross-region call fails.

## Update

```bash
cd ComfyUI/custom_nodes/comfyui-happywan
git pull
```

Then restart ComfyUI. Re-run `pip install -r requirements.txt` when
`requirements.txt` changes.

## Tested on

This project is developed and tested on **Debian 13**.
