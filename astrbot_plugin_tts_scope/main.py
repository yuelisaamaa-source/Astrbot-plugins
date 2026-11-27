# -*- coding: utf-8 -*-
"""TTS 作用域插件：私聊必语音，群聊默认闭嘴。

原理：AstrBot 的 TTS 是否生效，取决于每个会话（unified_msg_origin）的
session_service_config.tts_enabled。这里在消息进来时按会话类型写一次状态：
- 私聊（FRIEND_MESSAGE / PRIVATE_MESSAGE）-> tts_enabled = True
- 群聊（GROUP_MESSAGE）            -> tts_enabled = False

配合全局 provider_tts_settings.trigger_probability = 1.0 使用，即可做到
「跟老板私聊每条都出声，群里一条都不吵」。
"""

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.star.session_llm_manager import SessionServiceManager

# 记录每个会话最后一次写入的状态，避免每条消息都重复读写
_last: dict[str, bool] = {}


@register(
    "astrbot_plugin_tts_scope",
    "月璃",
    "TTS 作用域：私聊必语音，群聊默认闭嘴",
    "1.0.0",
)
class TTSScope(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def group_tts_off(self, event: AstrMessageEvent):
        """群聊消息到达时关闭该会话的 TTS（私聊必语音，群聊默认闭嘴）。"""
        sid = event.unified_msg_origin
        if _last.get(sid) is False:
            return
        try:
            await SessionServiceManager.set_tts_status_for_session(sid, False)
            _last[sid] = False
        except Exception as e:
            logger.warning(f"[tts_scope] 群聊关闭 TTS 失败: {e}")

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE)
    async def private_tts_on(self, event: AstrMessageEvent):
        """私聊消息到达时开启该会话的 TTS，保证语音回复。"""
        sid = event.unified_msg_origin
        if _last.get(sid) is True:
            return
        try:
            await SessionServiceManager.set_tts_status_for_session(sid, True)
            _last[sid] = True
        except Exception as e:
            logger.warning(f"[tts_scope] 私聊开启 TTS 失败: {e}")
