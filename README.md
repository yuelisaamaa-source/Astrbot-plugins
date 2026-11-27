# AstrBot 人格向自制插件集

一套围绕「让 bot 像一个连续的自己」做的 AstrBot 插件：有状态（心境、自述、好奇心）、会回顾（每日复盘）、有感官（偷看摄像头、视频通话）、有分寸（群聊闸门、TTS 作用域）。全部在 Windows 本机环境长期实跑过。

| 插件 | 一句话 | 亮点 |
|---|---|---|
| [self_model](astrbot_plugin_self_model/) 自我模型 | 心境注入 + 每周 LLM 自述重写 + 好奇心轮换 | bot 每次说话前都知道「我现在是谁」 |
| [daily_reflect](astrbot_plugin_daily_reflect/) 每日回顾 | 把当天对话压成总结/待办/事实写回记忆 | 待办清单 open_loops 供主动消息引用 |
| [peek_cam](astrbot_plugin_peek_cam/) 偷看摄像头 | 本地 VL 模型看一帧摄像头，主动吐槽或按需调用 | 画面全程不出机器 |
| [yueyu_call](astrbot_plugin_yueyu_call/) 视频通话 | 本地网页版视频通话：实时看、语音对话、主动搭话 | 零第三方依赖的服务端，浏览器推帧节流 |
| [memory_map](astrbot_plugin_memory_map/) 记忆星图 | 记忆健康度自查 + WebUI 3D 星图与遗忘曲线 | 艾宾浩斯衰减模型，faiss 向量 PCA 降维 |
| [group_wake](astrbot_plugin_group_wake/) 群聊接话闸门 | 叫名字才回 + 技术问题直通 + 低概率插话 | 解决群聊刷屏 vs 完全闭嘴的两难 |
| [tts_scope](astrbot_plugin_tts_scope/) TTS 作用域 | 私聊必语音，群聊默认闭嘴 | 零配置，装上即用 |

## 组合使用建议

```
daily_reflect（每晚复盘）
   ├─ 写 mood.json ──→ self_model（注入「此刻的我」）
   ├─ 写长期记忆 ──→ memory_map（星图/健康度）
   └─ 写 open_loops ──→ 主动聊天引用「你上次说的事」

peek_cam / yueyu_call（感官）──→ 一句话吐槽/一通视频
group_wake + tts_scope（分寸）──→ 群里安静，私聊有声
```

## 通用注意事项

1. **人格 tools 白名单**：AstrBot 人格配置里 tools 白名单非空时，`look_at_owner`、`memory_health` 等 llm_tool 必须手动加进去，否则模型永远不会调用；改完要重启。
2. **prompt 都按人格写的**：各插件顶部的 `REWRITE_PROMPT` / `PROMPT` / `DEFAULT_PROMPT` 里有我们 bot 的人设，换成你自己的。
3. **生成产物勿提交**：`memory_map/views/starmap/index.html` 会内嵌真实记忆数据，公开仓库只放占位页。
4. 所有插件默认值已去个人化，新装按各 README 的配置表填写即可。

## 环境

- AstrBot >= 4.16
- Windows（peek_cam 的 DirectShow 抓帧）/ Linux 大部分可用
- 可选：Ollama 本地多模态模型、ffmpeg

## License

MIT
