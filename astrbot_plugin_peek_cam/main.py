"""astrbot_plugin_peek_cam

月玉的「偷看摄像头」插件。

设计要点（都来自实测约束，别随手改）：
- 画面只进本地 Ollama VL 模型，像素不出机器；只有一两句文字描述
  会跟着正常聊天一起发给 deepseek 写成月玉口吻的一句话。
- qwen3.5 原生多模态（早期融合视觉），与主聊天模型同名的实例已常驻
  显存，看图直接复用，零额外显存。只有换纯文本以外的独立 VL 小模型时
  才需要开 cpu_only / unload_after_use。
- ffmpeg 从 dshow 抓帧，不用装 opencv（astrbot 的 uv venv 里没有 cv2）。
- 摄像头被占用/抓帧失败：静默跳过，只记 log，绝不报错给老板。
"""

import asyncio
import base64
import datetime
import os
import random
import subprocess
import tempfile
import time

import aiohttp

from astrbot.api import logger, AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.event.filter import llm_tool
from astrbot.api.star import Context, Star, register
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

DESCRIBE_PROMPT = (
    "看这张摄像头画面，用不超过两句中文回答：画面里的人在做什么，"
    "状态如何（在玩电脑/在吃东西/在看书/躺床上/离开座位了/画面很暗看不清…）。"
    "只说看到的事实，不要评价，不要猜测他在想什么。"
)

# 描述里出现这些字眼=老板不在画面里，主动消息就别发了
ABSENT_WORDS = ("不在", "没有人", "没人在", "空", "看不清", "很暗", "黑")


@register(
    "astrbot_plugin_peek_cam",
    "月璃",
    "月玉偷看摄像头：本地 VL 看帧，主动吐槽或被工具调用",
    "1.1.0",
)
class PeekCamPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self._loop_task: asyncio.Task | None = None
        self._last_owner_msg: float = 0.0
        self._last_proactive: float = 0.0
        self._capturing = asyncio.Lock()

    async def initialize(self):
        self._loop_task = asyncio.create_task(self._proactive_loop())
        logger.info("[peek_cam] 已启动，主动偷看循环就绪")

    async def terminate(self):
        if self._loop_task:
            self._loop_task.cancel()
        logger.info("[peek_cam] 已停止")

    # ------------------------------------------------------------------
    # 记录老板最近活跃时间（避免聊天中途插嘴）
    # ------------------------------------------------------------------
    @filter.event_message_type(filter.EventMessageType.ALL, priority=5)
    async def track_owner(self, event: AstrMessageEvent):
        """记录老板所在会话，供主动偷看循环找到该看谁。"""
        if event.unified_msg_origin == self.config.get("owner_umo"):
            self._last_owner_msg = time.time()

    # ------------------------------------------------------------------
    # 聊天里用的工具：月玉想看就看
    # ------------------------------------------------------------------
    @llm_tool(name="look_at_owner")
    async def look_at_owner(self, event: AstrMessageEvent):
        """偷看一眼老板摄像头里的实时画面。想知道老板现在在干什么、
        在不在电脑前、长什么样的时候调用。返回画面的文字描述。

        Returns:
            string: 画面的中文描述，或失败原因
        """
        if not self.config.get("enable", True):
            return "摄像头功能被关掉了。"
        desc = await self._peek()
        if not desc:
            return "没看到：摄像头抓帧失败（可能被占用或不存在）。"
        return f"老板现在的画面：{desc}"

    # ------------------------------------------------------------------
    # 主动循环：窗口内随机间隔偷看，有料才发一句
    # ------------------------------------------------------------------
    async def _proactive_loop(self):
        # 开机先睡 5 分钟，等各服务就绪
        await asyncio.sleep(300)
        while True:
            try:
                lo = int(self.config.get("interval_min_minutes", 40))
                hi = max(lo + 1, int(self.config.get("interval_max_minutes", 90)))
                await asyncio.sleep(random.randint(lo, hi) * 60)
                await self._proactive_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[peek_cam] 主动循环出错(下次再试): {e!r}")

    async def _proactive_once(self):
        if not self.config.get("enable", True):
            return
        if not self.config.get("proactive_enable", True):
            return
        now = datetime.datetime.now()
        if not (int(self.config.get("start_hour", 8)) <= now.hour
                < int(self.config.get("end_hour", 24))):
            return
        # 老板 5 分钟内还在聊天 → 别插嘴
        idle_min = int(self.config.get("idle_minutes", 5))
        if time.time() - self._last_owner_msg < idle_min * 60:
            return
        # 上一次主动发话后 30 分钟内不再发
        if time.time() - self._last_proactive < 1800:
            return

        desc = await self._peek()
        if not desc:
            return
        low = desc.lower()
        if any(w in desc or w in low for w in ABSENT_WORDS):
            logger.info(f"[peek_cam] 老板不在画面，不发: {desc[:50]}")
            return

        line = await self._compose_line(desc)
        if not line:
            return
        umo = self.config.get("owner_umo")
        try:
            await self.context.send_message(umo, MessageChain([Plain(line)]))
            self._last_proactive = time.time()
            logger.info(f"[peek_cam] 已主动发消息: {line}")
        except Exception as e:
            logger.warning(f"[peek_cam] 发送失败: {e!r}")

    # ------------------------------------------------------------------
    # 核心：抓一帧 → 本地 VL 看图 → 返回描述
    # ------------------------------------------------------------------
    async def _peek(self) -> str | None:
        async with self._capturing:
            frame = await self._capture_frame()
            if not frame:
                return None
            try:
                return await self._describe(frame)
            finally:
                try:
                    os.remove(frame)
                except OSError:
                    pass

    async def _capture_frame(self) -> str | None:
        ffmpeg = self.config.get(
            "ffmpeg_path", "ffmpeg")
        cam = self.config.get("camera_name", "HD Pro Webcam C920")
        fd, path = tempfile.mkstemp(suffix=".jpg", prefix="peek_cam_")
        os.close(fd)
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-f", "dshow", "-i", f"video={cam}",
            "-frames:v", "1", "-q:v", "3", "-vf", "scale=640:-2",
            "-y", path,
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=20)
            if proc.returncode != 0 or not os.path.exists(path) \
                    or os.path.getsize(path) < 1000:
                logger.warning(
                    f"[peek_cam] 抓帧失败 rc={proc.returncode} "
                    f"{stderr.decode(errors='ignore')[:120]}")
                try:
                    os.remove(path)
                except OSError:
                    pass
                return None
            return path
        except (asyncio.TimeoutError, OSError, FileNotFoundError) as e:
            logger.warning(f"[peek_cam] 抓帧异常: {e!r}")
            try:
                os.remove(path)
            except OSError:
                pass
            return None

    @staticmethod
    def _vram_free_mb() -> int:
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.free",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=8,
            ).stdout.strip().splitlines()
            return int(out[0]) if out else 0
        except Exception:
            return 0

    async def _describe(self, frame_path: str) -> str | None:
        url = self.config.get("ollama_url", "http://127.0.0.1:11434")
        model = self.config.get("vl_model", "qwen3.5:9b")
        with open(frame_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        # qwen3.5 原生多模态且与主聊天模型同名常驻：不动 keep_alive/num_gpu，
        # 直接复用显存里的实例；换小模型时才需要 cpu_only/unload_after_use。
        # think=False 必带：qwen3.5 是思考型模型，不关的话 token 全被
        # thinking 吃光，content 返回空（实测）。
        options = {"num_predict": 150}
        if self.config.get("cpu_only", False):
            options["num_gpu"] = 0
        payload = {
            "model": model,
            "messages": [{
                "role": "user",
                "content": DESCRIBE_PROMPT,
                "images": [b64],
            }],
            "stream": False,
            "think": False,
            "options": options,
        }
        if self.config.get("unload_after_use", False):
            payload["keep_alive"] = 0
        timeout = int(self.config.get("describe_timeout", 180))
        try:
            async with aiohttp.ClientSession() as sess:
                async with sess.post(
                        f"{url}/api/chat", json=payload,
                        timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        logger.warning(
                            f"[peek_cam] VL 返回 {resp.status}: {body[:150]}")
                        return None
                    data = await resp.json()
            text = (data.get("message", {}).get("content") or "").strip()
            return text or None
        except asyncio.TimeoutError:
            logger.warning("[peek_cam] VL 看图超时")
            return None
        except Exception as e:
            logger.warning(f"[peek_cam] VL 调用失败: {e!r}")
            return None

    # ------------------------------------------------------------------
    # 把本地描述加工成月玉口吻的一句话（文字走 deepseek，不含画面）
    # ------------------------------------------------------------------
    async def _compose_line(self, desc: str) -> str | None:
        prompt = (
            "你是月玉，月璃养的鲸鱼娘，这是 QQ 私聊。\n"
            f"你刚偷看了一眼摄像头，看到老板（月璃）现在：{desc}\n"
            "私聊主动发一句短话（15 字内，月玉语气）：吐槽、催他休息、"
            "关心一句都行，但别自作多情、别汇报、别问句连发。"
            "他如果在认真干活或打游戏，轻一句就好别烦人。\n"
            "只输出要发的那一句话本身。"
        )
        provider = self.context.get_using_provider()
        if not provider:
            return None
        try:
            resp = await provider.text_chat(
                prompt=prompt, session_id="peek_cam_compose", contexts=[])
            return (resp.completion_text or "").strip() or None
        except Exception as e:
            logger.warning(f"[peek_cam] 组织语言失败: {e!r}")
            return None
