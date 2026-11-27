# astrbot_plugin_peek_cam 偷看摄像头

让 bot 偶尔「看一眼你在干嘛」：本地 VL 模型看一帧摄像头画面（**画面不出机器**），配合主动聊天在私聊吐槽或关心你；对话中它想看的时候，也可以自己调 `look_at_owner` 工具。

## 它做什么

- **主动偷看循环**：40~90 分钟随机间隔，5 分钟静默（刚说完话不再打扰），每次偷看完让 LLM 用画面描述生成一句吐槽/关心，私聊发给老板。深夜不发的时段可配。
- **`look_at_owner` 工具**：注册为 LLM 工具（记得加进人格的 tools 白名单），bot 想看就看，返回画面的中文描述。
- **隐私**：抓帧、看图、描述全部在本机完成（ffmpeg 抓一帧 → Ollama 本地多模态模型），上行的只有一行文字吐槽。

## 工作流

```
ffmpeg (dshow) 抓一帧 → 缩到 640 宽存临时 jpg
  → Ollama /api/chat (images=[b64], think:false) → 中文画面描述
  → LLM 生成一句口语吐槽 → 私聊发出 → 删临时文件
```

> 注意：视觉调用必须关掉思考模式（`think: false`），否则 token 被 thinking 吃光，返回空。

## 配置

| 项 | 默认 | 说明 |
|---|---|---|
| `enable` | `true` | 总开关 |
| `owner_umo` | — | 老板的私聊会话 ID（`platform:FriendMessage:QQ号`） |
| `camera_name` | — | DirectShow 摄像头名称（`ffmpeg -list_devices true -f dshow -i dummy` 查看） |
| `ffmpeg_path` | `ffmpeg` | ffmpeg 可执行文件路径 |
| `ollama_url` | `http://127.0.0.1:11434` | Ollama 地址 |
| `vl_model` | `qwen3.5:9b` | 看图用的本地多模态模型 |
| `proactive_enable` / `start_hour` / `end_hour` | `true` / `0` / `24` | 主动偷看开关与时段 |
| `interval_min_minutes` / `interval_max_minutes` | `40` / `90` | 偷看间隔的随机区间 |
| `idle_minutes` | `5` | 刚聊过天的静默窗口 |

## 依赖

- ffmpeg（Windows 下 DirectShow 抓帧）
- Ollama + 一个支持图像输入的模型（qwen3.5 / qwen2.5-vl / llava 等）

## 安装

放进 AstrBot 的 `data/plugins/`，填好 `owner_umo` 与 `camera_name` 即可。
**提醒**：如果人格配置里的 tools 白名单非空，需要把 `look_at_owner` 加进去，否则模型永远不会调用它。

## License

MIT
