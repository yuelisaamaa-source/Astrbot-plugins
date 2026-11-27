# astrbot_plugin_yueyu_call 月玉视频通话

本地网页版视频通话：浏览器开着摄像头，bot 实时看画面、语音对话、还会主动搭话。QQ 里发「视频通话」拿入口地址。

## 它做什么

- **画面实时感知**：浏览器每 2 秒 POST 一帧 + 8x8 灰度签名，服务端只在画面变化明显时才重新看图，省算力
- **语音对话**：STT 转文字 → LLM 回复 → TTS 出声，浏览器端自动播放
- **主动搭话**：画面变化明显 + 距上次说话超过间隔才开口，有节流不烦人
- **通话记忆**：挂断后把对话整理进长期记忆（值得记的才记），通话记录存为 markdown transcript

服务起在 `127.0.0.1:8787`（仅本机访问），QQ 里发 `/视频通话`（别名 `videocall` / `vcall`）拿入口。

## 依赖

- ffmpeg（可选，用于音频处理；自动按 `YUEYU_FFMPEG` 环境变量 → PATH 顺序查找）
- AstrBot 里已配置好 LLM / STT / TTS 三个 provider（从 cmd_config.json 自动读取）

## 配置

面板里可配 host / port / 自动搭话间隔 / transcript 目录等；上游模型与密钥自动从 AstrBot 配置读取，无需重复填写。

系统提示词（`DEFAULT_PROMPT`，在 callserver.py 顶部）按你的人格自己改。

## 架构

```
callserver.py   独立可跑（python callserver.py），零第三方依赖（只用标准库）
main.py         AstrBot 插件壳：/视频通话 命令 + 以线程方式拉起 callserver
static/         浏览器前端（单页：取摄像头、推帧、放语音）
```

## 隐私

画面只推给 `127.0.0.1`，浏览器 → 本机服务 → 本机 LLM，全程不出机器（除非你的 LLM 是云端 API，那上行的是文字 prompt 与画面描述）。

## License

MIT
