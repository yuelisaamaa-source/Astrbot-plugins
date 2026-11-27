"""月玉视频通话 · AstrBot 插件入口

把本地视频通话服务挂进 AstrBot：
- 随插件加载自动启动（默认 127.0.0.1:8787，可配）
- QQ 里发「视频通话」拿入口链接
- 挂断或闲置后，把这段对话压成记忆条目写进长期记忆库（与 QQ 共用同一份记忆）
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

try:
    from astrbot.api.star import StarTools
except ImportError:  # 老版本兜底
    StarTools = None  # type: ignore

MEMORY_PLUGIN = "astrbot_plugin_simple_long_memory"


def _data_root() -> Path:
    """定位 AstrBot 的 data 目录（内含 cmd_config.json）。"""
    here = Path(__file__).resolve()
    guess = here.parents[2]          # data/plugins/<pkg>/main.py -> data
    if (guess / "cmd_config.json").exists():
        return guess
    if StarTools is not None:
        try:
            return Path(StarTools.get_data_dir()).parent.parent
        except Exception:
            pass
    return guess


class _CallEvent:
    """记忆插件只需要 unified_msg_origin 和 get_sender_id()，这里补最小实现。"""

    def __init__(self, umo: str, sender_id: str, sender_name: str):
        self.unified_msg_origin = umo
        self._sid = sender_id
        self._sname = sender_name

    def get_sender_id(self) -> str:
        return self._sid

    def get_sender_name(self) -> str:
        return self._sname

    def get_platform_id(self) -> str:
        return self.unified_msg_origin.split(":", 1)[0]

    def get_group_id(self) -> str:
        return ""


@register(
    "astrbot_plugin_yueyu_call",
    "月璃",
    "月玉视频通话：本地网页摄像头 + 实时语音对话",
    "2.1.0",
    "",
)
class YueyuCallPlugin(Star):
    def __init__(self, context: Context, config: dict):
        super().__init__(context)
        self.config = config or {}
        self.server = None
        self._cfg = None
        self._loop = None
        self._mem_mgr = None
        self._owner_umo = str(self.config.get("owner_umo") or "")
        self._owner_id = self._owner_umo.rsplit(":", 1)[-1]
        self._owner_name = str(self.config.get("owner_name") or "月璃")

    async def initialize(self):
        try:
            from .callserver import CallServer, build_config

            self._loop = asyncio.get_running_loop()
            overrides = {
                "port": int(self.config.get("port") or 8787),
                "model": str(self.config.get("model") or "deepseek-chat"),
                "auto_interval": float(self.config.get("auto_interval") or 30),
                "auto_threshold": float(self.config.get("auto_threshold") or 16),
                "voice_id": str(self.config.get("voice_id") or ""),
                "idle_flush": float(self.config.get("idle_flush") or 300),
                "save_transcript": bool(self.config.get("save_transcript", True)),
            }
            prompt = str(self.config.get("system_prompt") or "").strip()
            if prompt:
                overrides["prompt"] = prompt

            self._cfg = build_config(_data_root(), overrides)
            self._mem_mgr = self._resolve_memory_mgr()
            self.server = CallServer(self._cfg, on_flush=self._write_memories).start()
            logger.info(f"[月玉通话] 已启动 {self.server.url}"
                        f" | 记忆 {'已接通' if self._mem_mgr else '未接通（只落盘）'}")
        except OSError as e:
            logger.warning(f"[月玉通话] 端口被占用，跳过启动（可能已有一个实例在跑）：{e}")
        except Exception as e:  # noqa: BLE001
            logger.error(f"[月玉通话] 启动失败：{type(e).__name__}: {e}")

    # ---------------------------------------------------------------- 记忆

    def _resolve_memory_mgr(self):
        try:
            md = self.context.get_registered_star(MEMORY_PLUGIN)
            inst = getattr(md, "star_cls", None) if md else None
            mgr = getattr(inst, "memory_mgr", None) if inst else None
            if mgr is None:
                logger.warning(f"[月玉通话] 没找到 {MEMORY_PLUGIN} 的 memory_mgr，通话只落盘")
            return mgr
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[月玉通话] 取记忆管理器失败：{e}")
            return None

    def _write_memories(self, entries: list[dict]) -> int:
        """由通话线程调用，转投到 AstrBot 的事件循环里写入记忆。"""
        mgr, loop = self._mem_mgr, self._loop
        if not mgr or not loop:
            return 0
        done = 0
        for e in entries:
            content = str(e.get("content") or "").strip()
            if not content:
                continue
            ev = _CallEvent(self._owner_umo, self._owner_id, self._owner_name)
            try:
                future = asyncio.run_coroutine_threadsafe(
                    mgr.store_memory(
                        event=ev,
                        content=content,
                        domain=str(e.get("domain") or "context"),
                        importance=int(e.get("importance") or 3),
                        memory_scope="personal",
                        disclosure="视频通话中聊到的内容",
                    ),
                    loop,
                )
                future.result(timeout=90)
                done += 1
                logger.info(f"[月玉通话] 写入记忆：{content[:40]}")
            except Exception as ex:  # noqa: BLE001
                logger.warning(f"[月玉通话] 写入记忆失败：{type(ex).__name__}: {ex}")
        return done

    # ---------------------------------------------------------------- 命令

    @filter.command("视频通话", aliases={"videocall", "vcall"})
    async def videocall(self, event: AstrMessageEvent):
        """拿到本地视频通话的入口地址。"""
        if not self.server or not self._cfg:
            yield event.plain_result("视频通话服务没起来，去 AstrBot 插件页看一眼报错。")
            return
        mem = "记忆已接通" if self._mem_mgr else "记忆未接通"
        yield event.plain_result(
            f"月玉视频通话：{self.server.url}\n"
            f"（{mem}，挂断或闲置 5 分钟后会自动整理成记忆）"
        )

    async def terminate(self):
        try:
            if self.server:
                self.server.stop()
                logger.info("[月玉通话] 已停止")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[月玉通话] 停止时出错：{e}")
