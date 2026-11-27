# -*- coding: utf-8 -*-
"""群聊接话闸门（group wake gate）

AstrBot 原生只在「被 @ / 被引用 / 消息以 wake_prefix 开头」时唤醒机器人。
把 wake_prefix 设成空串可以让它每条都回，但群聊会立刻变成刷屏。

这个插件把群消息再筛一遍，实现「叫名字才回 + 技术问题直通 + 偶尔插一句」：

1. 被 @、被引用、或以 "/" 开头 —— 直接放行（引擎已经唤醒）
2. 消息里出现关键词（默认：大肥鱼 / 小鲸鱼 / 鲸鱼 / 鱼哥）—— 放行
3. DIY 群里有人问硬件问题（装机/配置/兼容/价格/故障）—— 放行
   （这是「闸门说了算」：放行了就代表该它说话，模型不再自己做二次判断）
4. 其余情况：默认丢弃；只按 CHIME_PROBABILITY 的概率主动插一句，
   并且同一个群两次主动插话之间至少间隔 COOLDOWN_SECONDS 秒。

注意：wake_prefix 必须是 ["/"]（非空），否则引擎会把所有消息都判成
is_at_or_wake_command，插件第 1 步直接全部放行，闸门就失效了。

参数都在下面的常量里，想调直接改这里，然后重载插件。
"""

import random
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

# ---------- 可调参数 ----------
KEYWORDS = ("大肥鱼", "小鲸鱼", "鲸鱼", "鱼哥", "肥鱼", "月玉")
CHIME_PROBABILITY = 0.10   # 没叫名字时主动插话的概率（0.10 = 10%）
COOLDOWN_SECONDS = 900     # 同一个群两次主动插话的最小间隔（15 分钟）
MIN_TEXT_LEN = 2           # 太短的消息不主动接（"6" "哈" 这种）

# 技术问题直通：这些群里问硬件问题，不用 @ 也接（群号，字符串）
TECH_GROUPS = {"694804986"}

# 命中任意一个硬件词，才认为是「电脑问题」
TECH_TOPICS = (
    "主板", "内存", "显卡", "cpu", "处理器", "电源", "散热", "机箱", "固态", "硬盘",
    "装机", "配置", "超频", "蓝屏", "驱动", "帧数", "跑分", "兼容", "条子", "内存条",
    "adie", "m-die", "ddr4", "ddr5", "pcie", "bios", "xmp", "expo", "降压", "温度",
    "水冷", "风冷", "硅脂", "显示器", "刷新率", "分辨率", "矿卡", "二手", "闲鱼",
    "报价", "多少钱", "预算", "几相", "供电", "itx", "atx", "matx", "nas", "软路由",
    "笔记本", "办公本", "轻薄本", "游戏本", "整机", "ecc", "服务器",
    "h200", "4090", "5090", "5070", "9070",
    # 内存时序/颗粒这一挂，装机群天天聊
    "c30", "c28", "c26", "c32", "时序", "颗粒", "灯条", "马甲", "亮机", "点不亮",
    # 常见故障
    "开不了机", "黑屏", "死机", "花屏", "掉盘", "掉帧", "卡顿", "噪音", "功耗", "烤机", "行情",
)

# 只有「像在问问题」才接，纯陈述/报价刷屏不接
TECH_QUESTION_MARKS = (
    "怎么", "为什么", "为啥", "多少", "能不能", "可以吗", "值不值", "推荐",
    "如何", "选哪", "哪个好", "哪个", "求问", "请问", "问一下", "有没有",
    "行不行", "好不好", "靠谱吗", "合适吗", "会不会",
)

TECH_COOLDOWN_SECONDS = 40  # DIY 群两次自动答技术问题的最小间隔
# ------------------------------

# unified_msg_origin -> 上次主动插话的 monotonic 时间
_last_chime: dict[str, float] = {}
# unified_msg_origin -> 上次自动答技术问题的时间
_last_tech: dict[str, float] = {}


def _group_id(event: AstrMessageEvent) -> str:
    """取群号，兼容不同平台适配器。"""
    try:
        gid = event.get_group_id()
        if gid:
            return str(gid)
    except Exception:
        pass
    umo = event.unified_msg_origin or ""
    return umo.split(":")[-1]


@register(
    "astrbot_plugin_group_wake",
    "月璃",
    "群聊接话闸门：叫名字才回 + DIY 群技术问题直通 + 低概率插话",
    "1.1.0",
)
class GroupWakeGate(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def gate(self, event: AstrMessageEvent):
        """群聊接话闸门：非唤醒消息按低概率放行，其余直接吞掉不回。"""
        # 1. 引擎已经判定要回（被 @ / 被引用 / 以 wake_prefix 开头）
        if event.is_at_or_wake_command:
            return

        text = (event.message_str or "").strip()
        gid = _group_id(event)

        # 2. 有人叫它名字 —— 一定接
        if text and any(k in text for k in KEYWORDS):
            logger.info(f"[group_wake] 名字命中，放行：{text[:40]}")
            return

        # 3. DIY 群：问硬件问题就放行（不用 @）
        if gid in TECH_GROUPS and self._is_tech_question(text):
            key = event.unified_msg_origin
            now = time.monotonic()
            if now - _last_tech.get(key, 0.0) >= TECH_COOLDOWN_SECONDS:
                _last_tech[key] = now
                logger.info(f"[group_wake] 技术问题放行：{text[:50]}")
                return
            logger.info(f"[group_wake] 技术问题冷却中，跳过：{text[:40]}")
            event.stop_event()
            return

        # 4. 太短的消息（"6"、"哈"）不主动接
        if len(text) < MIN_TEXT_LEN:
            event.stop_event()
            return

        # 5. 冷却期内一律不主动接
        key = event.unified_msg_origin
        now = time.monotonic()
        if now - _last_chime.get(key, 0.0) < COOLDOWN_SECONDS:
            event.stop_event()
            return

        # 6. 按概率偶尔插一句
        if random.random() < CHIME_PROBABILITY:
            _last_chime[key] = now
            logger.info(f"[group_wake] 主动插话：{text[:40]}")
            return

        event.stop_event()

    @staticmethod
    def _is_tech_question(text: str) -> bool:
        """硬件词 + 疑问语气，两个都命中才算「在问电脑问题」。"""
        if len(text) < 6:
            return False
        low = text.lower()
        if not any(t in low for t in TECH_TOPICS):
            return False
        if any(q in low for q in TECH_QUESTION_MARKS):
            return True
        # 句尾问号也算
        return text.rstrip().endswith(("?", "？"))
