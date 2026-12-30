# comfyui-happywan

[English](README_EN.md) | 中文说明

用于 **阿里云百炼（Model Studio）** 的 ComfyUI 节点：**HappyWan** 全能参考
视频生成。通过 HTTP 直接调用百炼 API，把生成的视频接回 ComfyUI 的 `VIDEO`
流，可保存、预览或继续接其他节点。

HappyWan 支持文生视频、图生视频（首帧 / 尾帧 / 首尾帧）、参考生视频、视频
编辑和视频延长，最长 45 秒，默认 24 fps，最多 70 个参考输入（50 张图片、
10 个视频、10 个音频）。

此外还有 **HappyShrimp** 音乐生成（文生音乐、自定义歌词、参考音频翻唱 / 编辑）
和 **Qwen-Image 3.5** 图像生成与编辑（同一个节点，不接参考图就是文生图，接
1~10 张参考图就是参考生图）。

> **为什么有 HappyWan Task List**：百炼的视频生成是异步任务，提交后要轮询
> 结果。**HappyWan Task List** 节点在 ComfyUI 队列之外直接通过 HTTP 浏览、
> 自动刷新并取消排队中的任务，生成期间也能用。

## 预览
![preview](img/example.jpg)

![preview](img/example2.jpg)

![preview](img/example3.jpg)

## 功能

| 节点 | 说明 |
|---|---|
| **HappyWan Text to Video** | 文生视频 |
| **HappyWan Image to Video** | 图生视频，首帧、尾帧或首尾帧 |
| **HappyWan Reference to Video** | 参考生视频，参考图片 / 视频 / 音频 |
| **HappyWan Video Edit** | 视频编辑，按提示词修改参考视频 |
| **HappyWan Video Extend** | 视频延长，按提示词延长参考视频 |
| **HappyWan Query Task** | 按任务 ID 查询并等待出片 |
| **HappyWan Task List** | 浏览、自动刷新、取消排队中的任务，不经过 ComfyUI 执行队列 |
| **Bailian LLM** | 调用百炼的 OpenAI 兼容对话接口，返回文本，可用来把用户输入转成视频提示词或描述图片。支持最多 5 张图片（视觉模型），模型下拉只列文本和视觉模型（可手填任意模型 ID） |
| **HappyShrimp Music** | 用 HappyShrimp 2.0 生成歌曲：文生音乐（模型写词）、自定义歌词、参考音频翻唱 / 编辑。输出 `AUDIO`、歌词、逐句时间戳（JSON）和 SRT 字幕 |
| **HappyWan Qwen Image** | 用 Qwen-Image 3.5 生成或编辑图片。**不接参考图就是文生图，接 1~10 张参考图就是参考生图**。异步提交，输出 `IMAGE` 和 `task_id`，直接接 `SaveImage` |
| **HappyWan Qwen Query Task** | 按 `task_id` 查询并等待 Qwen-Image 任务，输出 `IMAGE`。网络中断丢失结果时用它找回 |

其他特性：

- 每个生成节点都有 **model** 下拉：`happywan`（标准版，默认，便宜）或
  `happywan-prime`（优速版，出片更快，输出单价贵 50%）
- 阻塞（等待出片）与非阻塞（立即返回任务 ID）两种模式
- 参考素材：图片 / 音频可用 ComfyUI 本地节点，也可用公网 URL 或 `oss://` 引用；
  **参考视频只能用文本节点传入的公网 URL 或 `oss://` 引用**（不支持 Load Video）

## HappyShrimp 音乐生成

**HappyShrimp Music** 用 HappyShrimp 2.0 生成歌曲，输出接回 ComfyUI 的 `AUDIO`
流，可接 `SaveAudio`，也可作为 HappyWan 的参考音频。三种用法都靠同一个节点，
由 `prompt`、`lyrics`、`ref_audios` 的组合区分：

| 用法 | 怎么填 |
|---|---|
| 文生音乐（模型写词） | 只填 `prompt` |
| 文生音乐（自定义歌词） | 填 `prompt` + `lyrics`（可选 `title`），歌词逐字演唱、不改写 |
| 参考生音乐 / 音乐编辑 | 填 `prompt` + 连 1~3 个 `ref_audios`，在提示词里用「音频1」「音频2」指代 |

- **时长只能写在 `prompt` 里**（10 秒 ~ 10 分钟），没有独立参数。
- **纯音乐**：在 `prompt` 里写「纯音乐无人声」即可，此时不返回歌词。
- **仅支持华北2（北京）**：凭证的 `region` 必须是 `cn-beijing`，否则节点会拒绝并提示。
- **参考音频**：1~3 条，MP3 / WAV，320 KB~25 MB，16~48 kHz，单条 10 秒~10 分钟。
  ComfyUI 的 `AUDIO` 会编码成 16-bit PCM WAV 内联；**WAV 超过 25 MB 时自动转成
  MP3 内联**，并在 ComfyUI 控制台提示这次转换。也可直接传公网 URL 或 base64 data URI。
- **输出**：`audio`（44.1 kHz 双声道）、`task_id`、`status`、`title`、`lyrics`、
  `timed_lyrics`（阿里返回的逐句时间戳，JSON 字符串）、`srt`（由 `timed_lyrics`
  转换的字幕）。纯音乐时 `lyrics` / `timed_lyrics` / `srt` 输出空字符串，不报错。
- **水印**：`enable_aigc_watermark` 默认关闭。

工作流 `workflow/happyshrimp_to_audio.json` 演示了完整接法：`audio` 接
`ArkSD Save Audio`，`srt` 接 `ArkSD Save Subtitle`，`timed_lyrics` 接
`Preview Any`。`srt` 也可以改接 Preview as Text 节点直接看字幕。ArkSD 节点来自
[comfyui-arksd](https://github.com/gornear/comfyui-arksd)。

工作流还接了两个 **Bailian LLM** 节点：你在 `User Input` 里写想要的效果，
一个 LLM 按 `System Prompt` 里的 HappyShrimp 音乐提示词架构师规则（曲风 + 主题 +
人声与编曲、分段描述、音频1/音频2 指代等）生成音乐提示词，经 `Music Prompt`
预览后喂给 HappyShrimp 节点的 `prompt`；另一个 LLM 按 `Lyrics System Prompt`
里的歌词作家规则生成歌词，经 `Lyrics` 预览后喂给 `lyrics`。想自己写提示词或
歌词时，断开对应连线即可；`lyrics` 留空则由模型作词。

## Qwen-Image 3.5 图像生成与编辑

**HappyWan Qwen Image** 用 Qwen-Image 3.5 生成或编辑图片，输出接回 ComfyUI 的
`IMAGE` 流，可直接接官方 `SaveImage`。**文生图和参考生图是同一个节点**，区别只在于
参考图槽位接不接：

| 用法 | 怎么填 |
|---|---|
| 文生图 | 只填 `prompt`，`reference_images` 留空 |
| 参考生图 / 图像编辑 | 填 `prompt` + 连 1~10 张 `reference_images` |

- **分辨率**：由 `aspect_ratio`（宽高比）、`megapixels`（目标百万像素）和 `multiple`
  （宽高对齐倍数）算出，节点内部拼成 API 的 `size`。可选宽高比：`1:1`、`16:9`、
  `9:16`、`4:3`、`3:4`、`3:2`、`2:3`、`21:9`、`9:21`。
- **尺寸限制**：总像素 512×512 ~ 2048×2048，宽高比 1:8 ~ 8:1。`21:9` 和 `9:21`
  超出 8:1，会被夹到 8:1 / 1:8 并在控制台提示。
- **参考图**：1~10 张，每张 ≤10 MB，宽高 1~8000 像素，宽高比 1:10 ~ 10:1。
  ComfyUI 的 `IMAGE` 会自动缩放并转码到合规尺寸；也可直接传公网 URL 或 `oss://` 引用。
- **`n`**：出图张数 1~6，多张会拼成一个 batch，`SaveImage` 会按 batch 存成多张。
- **`consistent_edit`**：只在接了参考图、且 `force_rgba` 关闭时发送，用于保持未编辑部分一致。
- **`force_rgba`**：强制输出带透明通道的 RGBA 图。与 `consistent_edit` 互斥，开启后不再发送 `consistent_edit`。
- **`enable_thinking`**：改写提示词时让模型思考。**只增加生成耗时，不增加费用**（按张计费）。仅在 `prompt_extend` 开启时发送。
- **`non_blocking`**：勾选后立即返回 `task_id`，不等待出图。
- **输出**：`image`（batch）、`task_id`、`image_urls`（每行一个 URL，24 小时有效）、`request_id`。

### 异步与找回结果

节点走**异步接口**：提交后拿到 `task_id`，再轮询到出图。因此**网络中断不会丢结果**——
把 `task_id` 填进 **HappyWan Qwen Query Task** 就能取回图片。**HappyWan Task List**
可浏览最近的图像任务。`task_id` 有效期 24 小时。

## 素材规则

- **图片**：ComfyUI 的 `IMAGE` 会转成 base64 内联。超过 API 限制（单边
  `[240, 8000]`、长宽比 ≤ 8:1、≤ 30 MB）时自动缩小到合规尺寸，不会拒绝工作流。
- **音频**：ComfyUI 的 `AUDIO` 会编码成 16-bit PCM WAV 内联。超过 45 秒或
  15 MB 会报错并说明限制。
- **视频**：**不支持 ComfyUI 默认的 Load Video 节点**。参考视频只接受
  **文本节点（如 String / Primitive）传入的公网 URL 或 `oss://` 引用字符串**，
  因为百炼 API 不接受内联视频。把本地视频接到参考视频槽位会被拒绝并提示
  这两种可行方式。
- **字符串**：一律原样透传，即公网 URL 或 `oss://` 引用。

## 4K 与 HDR

- `resolution` 支持 `480P` / `720P` / `1080P` / **`4K`**。**4K 仅 `happywan-prime`
  支持**，输出为 10bit H.265/HEVC，且不支持 `output_format=mov`。
- `ratio` 在 4K 下另支持 **`UHD`（16:9）** 与 **`DCI`（17:9）**。
- `dynamic_range` 可选 `sdr`（默认）或 `hdr`，**HDR 仅在 4K 下可用**。
- **图生视频节点不支持 UHD 4K 与 DCI 4K**。
- 非法组合（如 `happywan` + `4K`、非 4K 用 `hdr`/`UHD`/`DCI`）会在提交前被拒绝，
  并给出说明。

> **接 SaveVideo 时注意**：4K 输出是 HEVC（10bit）。ComfyUI 的 SaveVideo 没有
> HEVC 选项，但保持 **`codec=auto`（默认）** 会**原样保存 HEVC，不转码**，
> 保留 10bit/HDR。如果手动选 `h264`，会被转码成 H264，**丢失 10bit/HDR**。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/gornear/comfyui-happywan.git
pip install -r comfyui-happywan/requirements.txt
```

重启 ComfyUI。节点出现在 `api node/HappyWan` 分类下。

唯一依赖是 `httpx`，ComfyUI 已自带。

## 配置凭证

在 `comfyui-happywan/` 下新建 `api_keys.json`（可复制 `api_keys.json.example`）：

```json
[
  {
    "customName": "Bailian-Main",
    "apiKey": "你的百炼 API Key",
    "workspaceId": "你的业务空间 ID",
    "region": "cn-beijing"
  }
]
```

- `customName` 是节点里唯一暴露的值，密钥本身不会写进工作流。
- `workspaceId` 填入 Endpoint 的 `{WorkspaceId}` 段。
- `region` 选择地域，默认 `cn-beijing`。可选：`cn-beijing`、
  `ap-southeast-1`、`ap-northeast-1`、`eu-central-1`、`us-east-1`、
  `cn-hongkong`。

> 模型、Endpoint URL 和 API Key 必须属于同一地域，跨地域调用会失败。

## 更新

```bash
cd ComfyUI/custom_nodes/comfyui-happywan
git pull
```

然后重启 ComfyUI。`requirements.txt` 有变动时再跑一次
`pip install -r requirements.txt`。

## 测试环境

本项目在 **Debian 13** 上开发并测试。
