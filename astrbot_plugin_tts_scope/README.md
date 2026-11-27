# astrbot_plugin_tts_scope TTS 作用域

一条消息都不用配：**私聊必语音，群聊默认闭嘴**。

## 原理

AstrBot 的 TTS 是否生效，取决于每个会话（`unified_msg_origin`）的 `session_service_config.tts_enabled`。本插件在消息进来时按会话类型写一次状态：

- 私聊 → `tts_enabled = True`
- 群聊 → `tts_enabled = False`

配合全局 `provider_tts_settings.trigger_probability = 1.0` 使用，即可做到「跟老板私聊每条都出声，群里一条都不吵」。

每个会话的状态只写一次（带内存缓存），不重复读写。

## 配置

无需配置，装上即用。

## License

MIT
