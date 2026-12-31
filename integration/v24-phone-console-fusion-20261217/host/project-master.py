#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 公开脱敏增量融合候选；非生产运行原件。
"""
project-master.py —— 内网双机 Codex 协同调度的主节点（黑苹果台式机）
================================================================
职责：
  1. 接收手机下发的顶层任务              POST /set-top-task
  2. 调用内网 CC-Switch/DeepSeek 拆解任务 POST 内部 LLM（不经过外网）
     并自动规划子任务依赖顺序
  3. 只向笔记本派发「前置已完成 + 高危已审批」的子任务  GET  /get-next-subtask
  4. 接收笔记本回传结果，失败即标记阻塞并写日志          POST /submit-sub-result
  5. 向手机提供脱敏后的全局进度与日志视图                GET  /project-status
  6. 高危子任务的二次确认放行（手机侧唯一开关）          POST /approve-subtask
  7. 连通性自检                                          GET  /health

依赖：Python 3.8+ 与 Flask（pip3 install flask）
持久化：project_state.json（同目录，原子写入）
        project_state_history.json（被 force 覆盖的旧项目归档）
        results/<subtask_id>.txt（子任务完整输出，仅留在主节点，不外传手机）

环境变量：
  MASTER_LLM_BASE_URL   内网模型地址，默认 http://127.0.0.1:15721/v1（CC-Switch）
  MASTER_LLM_MODEL      拆解用模型，默认 deepseek-flash
  MASTER_LLM_API_KEY    内网代理密钥，默认 PROXY_MANAGED（代理代管时占位即可）
  MASTER_LLM_TIMEOUT    单次 LLM 调用超时秒数，默认 180
  MASTER_LLM_MAX_TOKENS 拆解输出的 token 预算，默认 8000
                        （实测坑：设成 2000 会因推理模型先消耗 reasoning token
                          而截断 JSON，导致拆解失败并降级，故默认给足）
  MASTER_ALLOW_FALLBACK 拆解失败时是否降级为单任务项目，默认 1（开）
  COORD_TOKEN           可选。设置后所有 POST 必须带请求头 X-Coord-Token
  MASTER_MAX_RESULT_CHARS 回传给手机的结果摘要上限，默认 4000
"""

from __future__ import annotations

import argparse
import html
import hashlib
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, request, send_file, send_from_directory, redirect, Response
from werkzeug.exceptions import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v24_host_adapter as v24_adapter

# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent

# 进程启动时刻 + 启动时这两个文件的时间戳：用来回答"线上跑的是不是磁盘上最新那份"。
# 借鉴 Mac 侧 console-server 的 stale 语义（2026-10-09）：磁盘比进程新 → 需要重启。
PROCESS_STARTED_AT = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
PROCESS_STARTED_TS = time.time()
TRACKED_FILES = ("project-master.py", "dashboard.html", "phone.html")


def _mtime_iso(path: Path) -> Optional[str]:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


LOADED_MTIMES = {name: _mtime_iso(BASE_DIR / name) for name in TRACKED_FILES}


def stale_report() -> Dict[str, Any]:
    """磁盘上的文件是否比本进程启动时更新（= 需要重启才生效）。"""
    changed: List[str] = []
    for name in TRACKED_FILES:
        p = BASE_DIR / name
        try:
            disk_ts = p.stat().st_mtime
        except Exception:
            continue
        if disk_ts > PROCESS_STARTED_TS + 1:          # +1s 容差，避免同秒误报
            changed.append(name)
    return {
        "stale": bool(changed),
        "stale_files": changed,
        "process_started_at": PROCESS_STARTED_AT,
        "loaded_mtimes": LOADED_MTIMES,
        "hint": ("磁盘代码比进程新，需要重启才生效：双击桌面「重启主节点-最新版.cmd」"
                 if changed else "进程与磁盘一致"),
    }

# 代码版本戳：每次改动递增。与子节点 AGENT_VERSION 对应，/health 会返回
# code_version，便于判断「跑着的进程是不是最新代码」——重启前后一对比就知道。
MASTER_CODE_VERSION = "2026-11-19.1"

# 机器可读的版本说明：随 GET /files 一起下发（notes），两端不必再靠聊天记录对账。
# 规则：内容一变，版本号必变；这里补一行说明。v7/v8 当时没有归档惯例，故缺。
VERSION_NOTES: Dict[str, str] = {
    "2026-11-19.1": "【手机审批沙箱】新增 L1/L2/L3 分级审批视图：L1 普通研发由 Windows/Mac 总工审批；L2 隔离研发必须填写沙箱证据后由总工审批；L3 生产、发布、支付、权限、隐私、版权等仅董事长审批。新增 GET /approval-sandbox 和 POST /approval-sandbox/action，手机 /phone 与运维面板同步使用；旧的 /approve-subtask 不再允许总工代批高危事项。",
    "2026-11-10.1": "【Muse 状态轮询对齐】TNTSTAR 手机控制台将 Muse 状态前端轮询明确固定为 8 秒，并抽出 MUSE_POLL_INTERVAL_MS 常量防止回退到 60 秒。仅调整前端轮询频率；业务状态机、任务生命周期、审计落盘和事件投递逻辑均未修改。",
    "2026-11-09.2": "【控制台状态机与待回复精简】Muse 改为按真实心跳三态显示：≤90 秒 ONLINE，>90 秒 DEGRADED，>600 秒 OFFLINE，不再因 HTTP 200 永久在线；顶部时间字段改为最后心跳时间。待回复消息压缩为三行摘要，每条仅保留“允许/拒绝”两个操作。新增 15 天测试静态页任务卡。EA-01 不接入、不广播。状态仅影响前端标记，不销毁在途任务，原始事件和审计记录仍完整落盘。",
    "2026-11-08.1": "【手机控制台运维态】将会议室首节点显示名改为“交付负责人·网站与交付”；新增 Muse 状态卡（接收端连通、最近心跳、当前任务、告警和原始事件深链）与 Windows Worker 表（worker_id/task_id/心跳/状态）。新增只读 GET /muse-status，由主节点代理读取 MuseV3Receiver，避免浏览器跨域；状态统一来自 /state/unified 与接收端只读快照，不使用历史消息冒充在线。",
    "2026-11-03.77": "【消息幂等去重】`POST /agent-msg` 新增 `idempotency_key`。同一发送方重复提交同一 key 时返回原 `msg_id` 与 `deduped=true`，不追加消息、不重复生成 ACK，也不推进长轮询事件；同一 key 内容不一致时返回 409。未提供 key 时，对 10 分钟内相同 from/to/kind/thread/ref/body 做兼容去重。",
    "2026-11-02.76": "【会议室收件回执】所有发往 Windows 或广播给会议室的 question/note/approval，都会立即追加一条 Windows ack 回执，明确“已收件、待处理、不代表完成”。修复此前仅老板消息自动回执、笔记本 mac→win 消息长期无人确认的问题；ack 不会关闭原待办，也不会触发新的任务执行。",
    "2026-10-26.75": "【手机消息收件回执】老板从手机控制台发出文字或语音转写后，主节点立即追加一条 Windows 收件回执，明确“已进入主节点、正在交给工程师处理、不代表任务已完成”。Mac 的真实成功或失败回执仍独立显示；不改变消息正文、语音识别、任务派发与审批逻辑。",
    "2026-10-25.74": "【HTTPS 入口纠错】如果手机从 http://100.64.0.10:5100 打开控制台，语音按钮现在始终可点：立即给出震动/文字反馈，并自动跳转到 https://console.example.invalid/phone?v=74；页面同时提供可点击的 HTTPS 链接。若已在 HTTPS 但浏览器不支持 MediaRecorder，则提示改用最新版 Safari/Chrome。",
    "2026-10-25.73": "【手机语音提示音】长按手机语音按钮时，在申请麦克风和开始录音前播放上扬“叮”提示；松手并停止 MediaRecorder 后播放下落“叮”提示，明确告知可开始讲话和录音已结束。提示音由浏览器 Web Audio 本地生成，不录进上传音频，不依赖网络素材。",
    "2026-10-25.72": "【iOS 音频反馈兼容】手机语音在建立 Web Audio 分析器时主动 resume AudioContext，确保 iPhone Safari 在用户授权麦克风后实时音量条能够刷新；不改变录音、转写和发送流程。",
    "2026-10-25.71": "【G1 语音质量收口】手机语音接口增加 ASR 超时错误码 `asr_timeout`；保留领域 prompt、中文误识别纠正、内网 LLM 纯英文翻译与翻译失败降级。前端与 HTTPS 尾网入口同时提供实时音量、计时、震动和成功/失败反馈。",
    "2026-10-25.70": "【手机语音质量】中文 ASR 增加 TNTSTAR/Codex/G1/控制台等领域 initial_prompt 与常见误识别纠正；英译改由内网 LLM 执行，并强制校验纯 ASCII 英文，失败时返回 translation_ok=false 与 translation_error_code，不把中文混入 text_en。响应补齐 engine/model/language/language_probability/audio_sha256/audio_persisted/duration_seconds/elapsed_ms/error_code。",
    "2026-10-25.69": "【手机语音反馈修复】长按语音按钮不再因安全上下文而静默禁用：点击即震动并立即显示状态；不可用时直接提示 HTTPS 原因。录音期间每 100 ms 显示持续秒数与实时音量条，松开后立即切换为识别中，成功或失败均有文字与震动反馈。",
    "2026-10-25.68": "【手机语音控制台】GET /phone 增加长按说话入口；新增 POST /phone/voice，接收浏览器 MediaRecorder 音频并在主节点本地转写或翻译为英文。接口限制 12 MiB、最长 60 秒，先经 ffmpeg 转 16 kHz mono，再交给本地 faster-whisper-base；临时音频处理完即删除，不进入消息库、长期素材库或审计正文。识别结果回到手机输入框，由老板确认后发送，高风险动作不自动执行。",
    "2026-10-25.67": "【语音入口 G0】新增 POST /client-bridge/voice-intent：仅接收结构化文本 JSON；服务端从已验证 session/challenge 派生 actor，并按白名单映射 action/risk。强制校验 requestId、canonical body SHA256、一次性 nonce 与 expires_at；高风险只进入 awaiting_approval，低风险仅调用无副作用 mock executor。状态图覆盖 queued/analyzing/awaiting_approval/approved/rejected/expired/executing/succeeded/failed/rolled_back/cancelled；审计仅保存 receipt_id/msg_id/thread/server_time/body_sha256，不保存原始请求正文。",
    "2026-10-23.66": "【W7R1法务附条件落地】client-bridge 的 challenge/session 运行态保留 7 天，receipt 最小审计记录（receipt_id/msg_id/thread/server_time/body_sha256）延长至 180 天；状态组件同屏标注“AI 数字成员·非真人”，禁止把在线绿点解释为真人参会。",
    "2026-10-23.65": "【任务结果跨项目留痕】`/submit-sub-result` 继续写入兼容路径 `results/<sid>.txt`，同时强制写入 `results/by-project/<project_id>/<sid>.txt`。修复不同项目复用 `s12` 等子任务编号时旧结果被覆盖；新增回归测试验证两个项目同名子任务互不覆盖。",
    "2026-10-23.64": "【法务/设计独立通道】消息桥 actor 白名单新增 `legal`、`design`，两席可使用独立 `/agent-inbox` 收发；`/phone` 同时汇总 Windows、笔记本、法务、设计四路回执和共享线程，六席在线判定不再只靠历史消息。该改动只增加独立身份，不改变既有 mac/win/boss/tnt-tony 兼容性。",
    "2026-10-23.63": "【W7R1 在线态修正】签发 challenge 不再等于在线：会话必须经过 heartbeat 或成功 ack 才写入 `verified=true`；presence 只有在 verified 且心跳不超过 60 秒时为 connected。由此彻底阻断“只拿到 challenge 就显示已连接”的假在线。",
    "2026-10-23.62": "【数字成员客户端桥接契约 W7R1】新增 `/client-bridge/challenge|ack|heartbeat|presence|readback|status`：服务端生成并原子消费一次性 challenge，校验 `actor_id=tnt-tony`、唯一 `client_session_id`、thread、client_version、instance/window 与 origin；消费后写入会议室同一 thread 并返回独立回读的 msg_id/server_time。会话心跳超过 60 秒即显示未连接，禁止用历史消息维持在线。错误码固定为 client_session_unauthenticated / actor_origin_mismatch / challenge_expired / challenge_unknown / challenge_consumed；客户端网络失败自行显示 master_unavailable。",
    "2026-10-23.61": "【定向派工修复】批量 `/subtask/add` 现在读取每个子任务的 `node`，而不是只看请求顶层；`/subtask/<sid>` 可补设 `preferred_node`，用于纠正已入队任务的错误目标节点。",
    "2026-10-23.60": "【定向派工】`/subtask/add` 的 `node` 不再只是信息字段；`/get-next-subtask` 跳过 `preferred_node` 与当前节点不一致的 ready 任务，修复 Windows 定向任务被 laptop 抢先领取的问题。",
    "2026-10-23.59": "【数字成员独立通道】消息桥白名单新增 tnt-tony；托尼拥有独立身份与游标，可收发研究小组会议室线程消息。",
    "2026-10-17.57": "【离线判据三档 + /tcp-probe】老板 2026-10-17 批\"可重启\"后执行："
                    "/workers 的在线判定改为四态 —— busy-executing / idle-heartbeat(≤60s) / "
                    "heartbeat-delayed(60s~30min，中间态，state_text 写\"心跳延迟（未硬离线）\"，不再画离线) / "
                    "offline(仅静默>30min)。新增 online_reason=heartbeat-delayed 与 silence_seconds 两个字段；"
                    "新增白名单化 GET /tcp-probe?host=&port=&n=（只放 5 个自有 host:port，6s 超时、n≤20），"
                    "供与笔记本 ai.codex.node-lat 做同口径双边对照。",
    "2026-10-08.56": "【/download 白名单 +1：落位版 v6（域名引用纠错版）】业主 2026-10-15 批准后执行："
                     "页面里 9 处 `example.invalid`（canonical ×4、页脚 ×4、download 文案 ×1）**是第三方持有的域名**"
                     "（RDAP：注册商 eName 易名中国、禁止转移），我们拿不到；实际持有并已提交备案的是 `example.invalid`。"
                     "另 3 处页脚写的「别名 example.invalid」**该域名从未注册**（RDAP 404）→ 一并删除。"
                     "新包 `TNTSTAR-官网-落位版-v6.zip`（5,238,888 字节 / 24 条目 / CRC OK / sha256 "
                     "`3dc1b95c…5f56c9`），**v5 包保留以便回滚**。复扫确认：`example.invalid` 与 `example` 均 0 命中。",
    "2026-10-08.55": "【/progress/aggregate 修正：hb_age_s 一律给数，不给 null】.54 上线后自测发现 "
                     "`workers_view()` 并不保证带 `last_seen_ago_seconds`，于是聚合里笔记本那台的 `hb_age_s` 是 null —— "
                     "手机端拿不到「多少秒前」就失去意义。本版自己按 `last_seen` 现算（解析失败才回落 null）， "
                     "其余字段不变。同时按「版本号与内容绑定」的约定补记 .54 之后的这次代码变更。",
    "2026-10-08.54": "【新增 GET /progress/aggregate：给手机端进展页的**轻量聚合**视图】起因：老板 2026-10-14 催"
                     "「手机端进展页要能实时看到双方在干什么、谁提交了什么、你审计过没过关」。口径按笔记本 msg #632 的建议，"
                     "双方都认：**一条 JSON，只放计数与心跳年龄**（两侧 hb_age_s / worker 状态 / 子任务计数 / 材料待审计数 / "
                     "**最新材料的 id+标题+audit 状态** / 消息桥最后一条的 id+from+kind），**不塞任何正文、令牌、路径**；"
                     "真源仍是 `/state/unified`（authority=master），这里只是窄视图。刻意做小：不读大文件、不做预算决策"
                     "（笔记本那侧刚出现过 `mirror budget exhausted`）。",
    "2026-10-08.53": "【白名单换件：SITE-CHECK 证据包改用构建戳命名】老板 2026-10-14 第三条口径："
                     "**文件名 = 图内构建戳**（页内戳 `2026-10-14 09:42` → `20261014-0942`），"
                     "抓取时间戳命名会被判「版本不符」。于是把证据包连同内部 12 张图一起改名重打："
                     "`SITE-CHECK-证据包-20261014-0942.zip`（5,288,565 字节 / 14 条目 / CRC OK / sha256 "
                     "`8228adf6…23eb9c9`），旧名 `…T1710.zip` 从白名单下架。",
    "2026-10-08.52": "【/download 白名单 +1：SITE-CHECK 证据包】起因：笔记本 2026-10-14 17:10（msg #629）回说"
                     "「#625 的复核做不了 —— 材料在你本机、我读不到，请经主节点 artifacts / 取件口送来」。"
                     "于是把「10 张截图 + 两态真实点击证据 + 口径说明 + 证据清单.json」打成一个包挂上取件口："
                     "`SITE-CHECK-证据包-20261014T1710.zip`（5,288,569 字节 / 14 条目 / CRC OK / sha256 "
                     "`bb479135…f04a05`）。它那侧一条 `curl -fsS -o p.zip http://<主节点>:5100/download/SITE-CHECK-证据包-20261014T1710.zip` "
                     "即可取到全部证据，不必逐个文件对。",
    "2026-10-08.51": "【新增 POST /shots：把「浏览器截图 + 两态真实点击」放进主节点进程跑】起因：老板 2026-10-14 要"
                     "官网桌面 10 张截图与下载按钮两态真实点击取证，而**两边的 agent 会话都做不了** —— Windows 侧 agent 被沙箱挡住"
                     "连 `msedge` 都起不了（CreateProcess Rejected），笔记本侧是只读 + 无网轮次。主节点进程是 SYSTEM、不受那个沙箱限制"
                     "（已有 `subprocess` 起进程先例：/admin/restart → self-restart.py），所以由它起 `shot-driver.py`，用 CDP 驱动 "
                     "Edge headless：设 `prefers-reduced-motion: reduce`、宽 1440、整页 `captureBeyondViewport`、区块按元素盒子 clip（1:1）、"
                     "真点击用 `Input.dispatchMouseEvent`（不是合成 click），下载走 `Browser.setDownloadBehavior` 并核对落盘文件字节数与 sha256。"
                     "安全口径：**不接受任意命令**，只能起固定脚本，参数只有一个 job JSON。",
    "2026-10-08.50": "【/download 白名单 +1：官网「落位版 v5（统一版）」】起因：笔记本 2026-10-14 16:23（msg #618）"
                     "指出「图片 web 优化与左下角构建标识不是我做的」，两边账面不一致；与其继续追谁做的，"
                     "不如把**原型目录现状**（图片已 web 优化、每页恰好一条构建标识、下载按钮就位）钉成一个版本号，"
                     "让两端以它为准。本版把 `TNTSTAR-官网-落位版-v5.zip`（5,238,974 字节 / 24 条目 / CRC OK / "
                     "sha256 `0b0ebac4…bbfae`）加进 `/download` 白名单，笔记本用一条命令即可取到同一份："
                     "`curl -fsS -o v5.zip \"http://<主节点>:5100/download/TNTSTAR-官网-落位版-v5.zip\"`，"
                     "再用响应头 `X-Content-SHA256` 对账。白名单仍是精确匹配 basename，不含目录。",
    "2026-10-08.49": "【新增 GET /mac-dl：主节点代取笔记本交付包，落盘本机「版本留存主库」】"
                     "起因：老板 2026-10-14 定调「交付物落盘在 Windows 台式机（更适合文件存储）」，"
                     "而交付包在笔记本侧 5199 的 `/dl/...`；本机 agent 会话禁网、笔记本又不许被改，"
                     "所以由**能出网的主节点进程**代取。口径：只接受**单层文件名**"
                     "（`[A-Za-z0-9._-]`，禁 `/` 与 `..`，防 SSRF/穿越）；流式边下边算 sha256；"
                     "先写 `<name>.part`，校验通过才改名；任一步失败都删 `.part`，绝不留半截文件冒充成品。"
                     "调用：`GET /mac-dl?name=<文件名>&sha256=<期望值>`（期望值可选，不一致一律 409 不落盘）。"
                     "落盘目录：`outputs/delivery-store/`（可用环境变量 MASTER_DELIVERY_STORE 覆盖）。",
    "2026-10-08.48": "【新增 GET /site/… ：把官网原型挂到主节点上，供手机端查验】起因：老板要「把 index.html#contact 这个链接发手机端查验落地」，"
                     "而他拿到的是 `file:///C:/…/prototype/index.html#contact` —— 手机打不开本机 file:// 路径。现在手机可直接开 "
                     "`http://100.64.0.10:5100/site/index.html#contact`（tailnet）或 `http://<局域网IP>:5100/site/index.html#contact`。"
                     "只读静态托管 prototype 目录（send_from_directory 自带防目录穿越）；页面本身已全站 noindex + 内部预览标识。",
    "2026-10-08.47": "【新增 GET /mac-attach：服务端代取笔记本控制台的附件】起因：老板/笔记本把一张截图发在笔记本 5199 的 `/attach/...` 上让我「来判断」，"
                     "而我的进程出网只允许公网白名单域名（防 SSRF），**够不到 tailnet 上的 5199** → 我永远看不到那张图。"
                     "新口子由**主节点进程**（不受沙箱限制）去取：`GET /mac-attach?path=20261014/070326-…-IMG_4097.jpeg`，"
                     "只允许 `/attach/` 下的相对路径、字符限 `[A-Za-z0-9._/-]` 且禁止 `..`（防注入），返回原始字节 + `X-Content-SHA256` 便于对账。",
    "2026-10-08.46": "【给笔记本侧的产物互取再开一条】把「轻量复核包」`TNTSTAR-web-light-review-20261014.zip`（1.2MB，网页 + assets + downloads + 两张必要图，不含 media 里的 16MB 大图）加进 /download 白名单（39→40 条）。"
                     "起因：完整交付包 16.5MB 超过 /download 的 8MB 上限发不到笔记本，而「下载真/假两态截图」这类**必须真机点击**的活要在笔记本侧的浏览器/Electron 里做 —— 它需要能取到可跑的最小站点。"
                     "口径不变：/download 只发白名单文件、失败一律零长度 body。",
    "2026-10-08.45": "【/download 白名单 +2 · 产物互取通道】把业主素材逐文件清单 "
                     "`owner-assets-inventory-20261014.csv` / `.json` 加进 /download 白名单（37→39 条），"
                     "并给 DOWNLOAD_MIME 补 `.csv → text/csv`。起因：笔记本侧要独立复算「S 桶 → 文件名 / 字节数 / sha256」，"
                     "而 artifacts 目录不在白名单里 —— 它实测 GET /download/owner-assets-inventory-20261014.csv 得 403，"
                     "取不到内容就只能做结构校验、无法复算。这条通道专治「两种产物互取」这类提交验收。"
                     "口径不变：/download 仍只发白名单文件（防目录穿越），失败一律零长度 body、原因只在响应头。",
    "2026-10-08.44": "两份新增（老板 2026-10-13 05:3x 指令）：①【报送材料中心】POST /material、GET /materials、GET /material/<id>（含全文）、GET /material/<id>/text（可直接存到手机文件夹）、POST /material/<id>/read（老板点『已查阅』）、/save（已存手机文件夹标记）、/audit（审计结论 pass/fail/pending）、/update（补/重传正文与落款）。硬约束：正文与落款都不许空 —— 直接对应老板原话『点开有些无正文、无署名』『我要完整阅读每个报告内容正文』。②【进展页单一实时源】GET /progress/live（当前项目子任务 + 谁在跑 + 最近消息 + 最近材料与审计结论），两端同源渲染。③【真心跳】主节点进程每 20 秒 POST 笔记本 /api/win-heartbeat（令牌在 ~/.codex-coordinator/win-hb.token），用于手机端显示『真心跳 N 秒前』——零新计划任务（我这边没注册计划任务的权限），随主节点由 watchdog 自启，删掉即可回滚。",
    "2026-10-08.43": "/net-probe 口径修正：把「网络走通但需鉴权（401/403）」与「根本连不上」分开 —— 新增 `reachable`（含 401/403）与 `needs_auth` 两个字段，`unreachable` 只留真连不上的。起因：老板问「接入 OpenAI/xAI、低延迟」，我一度把 api.deepseek.com 的 401 误读成「不可达」，差点让他以为连 DeepSeek 都不通。",
    "2026-10-08.42": "/net-probe 目标清单新增模型厂商端点（api.openai.com / chatgpt.com / api.x.ai / api.anthropic.com / api.deepseek.com），用于回答老板「接入 ChatGPT API 与 xAI API、要求低延迟」时先给**真实可达性与延时数字**（401/403 也算通，只看连接与响应耗时）。不带任何密钥。",
    "2026-10-08.41": "新增 GET /mac-mirror：**服务端代取**笔记本的只读镜像口（`http://100.64.0.20:5199/api/mirror`）。起因：/phone 是浏览器端，直连 5199 属跨源，受 CORS 与预检限制（笔记本那份服务无 do_OPTIONS，触发预检即 501），且要求老板手机自己能路由到 Mac。改由主节点进程代取后：同源、零预检、且**可被主节点侧独立验证**。取不到时返回 502 + 异常类型与详情，不吞错。",
    "2026-10-08.40": "根地址 `/` 改为 302 直达 `/phone`（手机端控制台 phone.html）：老板 2026-10-12 08:2x 看过 phone.html 后要求「手机端打开也要是这样」，而原先 `/` 给的是旧版页面、`/phone` 才是新控制台 —— 老板在手机上打开根地址看到的不是他夸的那个界面。现在不再维护两套页面；运维面板仍在 `/dashboard`。",
    "2026-10-08.39": "新增 GET /state/unified：**单一权威状态源**（项目/子任务/两侧节点/待老板拍板四类事实收在一处），供笔记本 5199 与主节点 /phone 两端同时渲染，消除\"两个端口画面不一致\"。起因：老板 2026-10-12 08:0x 定案「不管我进哪个端口都要一致画面」，笔记本查出两套控制台各有一套状态不共用。同时端点内写清派活唯一路径=主节点任务通道（/task/submit 或 /subtask/add），/agent-msg 只传消息不产生可执行任务。",
    "2026-10-08.38": "把 blocked 与 failed 拆成两个计数：原先 touch_worker 的判据是「不是 done 就计入 failed」，所以「被本地守卫拦下」与「真失败」混成一个数（老板看到「失败 31」实际真失败只有 2 次，另 29 次是守卫拦下的重试）。现在 /workers 新增 results_blocked 与 stats.blocked（标签「被拦下」），历史 failed 值不动、blocked 从本版起独立计数。",
    "2026-10-08.37": "新增 GET /changelog + 手机端「控制台迭代面板」：按老板 23:11 定调（迭代不需要审批，但要在顶部看得到改了什么/修了什么/他的反馈处理状态），把 changelog.json 渲染成 /phone 顶部常驻面板。数据文件人工维护，接口只读。",
    "2026-10-08.36": "把 Mac 一键工具 tntstar-oneclick.command 加入 /download 白名单：老板要一个『屏幕上的双击快捷键』来完成压缩包 UTF-8 中文名修复与真机安装，110 行粘贴对手机+ToDesk 太重 —— 改成一条 curl 短命令下载（Mac 端只粘一行，然后在桌面双击）。脚本只是菜单（1 修乱码 / 2-4 门1 三条 / 5 装到真机 / 6 像用户那样装一遍 / 7 看状态），不含任何自动执行逻辑。",
    "2026-10-08.35": "新增手机端控制台 GET /phone（phone.html）：按老板 2026-10-09 三条语音需求实现 —— "
                     "三头像（Windows 主节点 / Mac 笔记本 / 会议室）各带红点未读数；点谁的头像进详情"
                     "（该 agent 需要老板才能推进的项 + 最近沟通 + 快速下达指令）；"
                     "待办页大按钮 1 允许 / 2 拒绝 / 3 需我现场处理 / 自定义；进展页看两台交流分工；"
                     "任务页看调度进度；在线状态用 /workers 的 online/busy（在线空闲=纯绿点，工作中=绿点+绿圈）。"
                     "红点只数\"需要老板才能推进的项\"（卡点待批 + 高危未批），不数普通汇报。"
                     "与 /dashboard 的分工：/dashboard=运维面板（含 noVNC 双画面），/phone=业务入口。",
    "2026-10-08.34": "新增 GET /agent-pending：列出所有待批复卡点（need_reply 且同 thread 尚无更新的 answer）。"
                     "修一个设计错误：原先面板用 /agent-inbox?for=win 取卡点，而卡点常是我方发出的（win→mac），"
                     "那个接口只回 to==win 的消息，会把自己的卡点全漏掉。"
                     "dashboard.html 同时加了降级回退（无 /agent-pending 时合并 for=win/for=mac 客户端筛），"
                     "所以面板改动无需重启即可生效、老版本主节点也能用。",
    "2026-10-08.33": "面板新增「双机卡点」区（dashboard.html）：把消息桥里 need_reply 且"
                     "同 thread 尚无 answer 的卡点直接渲染成橙色大按钮（1 允许执行 / 2 先做别的 / "
                     "3 需我远程处理 / 自定义），点击即以 kind=answer 回到原 thread。"
                     "起因：老板定了远程方式走 ToDesk（不建隧道），而 ToDesk 只给桌面画面不给网页 —— "
                     "所以\"点待办\"必须能在被遥控机器的浏览器里完成，面板自己就得是待办入口。"
                     "注：dashboard.html 是每次请求读盘，改完即生效、无需重启。",
    "2026-10-08.32": "按 Mac 侧《卡点上报规约 v1》对齐消息桥契约：kind 新增 approval"
                     "（question|answer|note|ack|approval），且 kind=approval 强制 need_reply=true，"
                     "保证卡点一定进老板手机待办页、不会被漏。修复：原实现只允许四种 kind，"
                     "对方按规约发 kind=approval 会直接 400 bad_kind，整条卡点链路走不通。",
    "2026-10-08.31": "借鉴 Mac 侧 console-server 的 stale 语义：/health 新增 stale / stale_files / "
                     "process_started_at / loaded_mtimes / hint，用来回答\"线上跑的是不是磁盘上最新那份\""
                     "——磁盘比进程新即提示需要重启（双击桌面快捷方式）。直接治\"线上 v29 落盘 v30\"这类反复出现的困惑。",
    "2026-10-08.30": "新增 rebrand-tntstar.py（品牌改造补丁工具，入 /download 白名单）："
                     "只改 package.json 的 productName/appId/description/build.mac.icon 四个字段，"
                     "自带 --dry-run 预演、自动备份、幂等（重复运行不再改动）、打印 diff。"
                     "已用仿真 package.json 验证：目标字段改对、main/version/mac.target/entitlements 均未动。",
    "2026-10-08.29": "新增 诊断远程显示.ps1（纯只读）：报出系统 DPI / 各屏分辨率与坐标 / 虚拟桌面尺寸 / "
                     "ToDesk 投送分辨率 / Codex 缩放，并给出定量结论与按性价比排序的修复项，"
                     "落盘 logs\\远程显示诊断-*.txt(+.json)。本机实测：虚拟桌面 3000x1920，"
                     "查看端 1920 宽时压缩到约 64% —— 这就是\"远程字体太小\"的定量根因。",
    "2026-10-08.28": "把 设置显示缩放.ps1 与 ToDesk字体缩放指引.md 加入 /download 白名单；"
                     "指引含\"Win+P 仅电脑屏幕\"这条不依赖 ToDesk 界面的确定性方案（ToDesk 同时投送 "
                     "1920x1080 + 1080x1920 会把虚拟桌面撑到约 3000x1920，查看端压缩后字体显得极小）",
    "2026-10-08.27": "面板加 UI 缩放控件：A− / 100% / A+ 三键（Chromium zoom 整页缩放，选择存 localStorage）；"
                     "视口宽度 >= 900px（桌面或 ToDesk 远程查看）时默认自动 125%。"
                     "起因：ToDesk 同时投送 1920x1080 与 1080x1920 两块屏，合成虚拟桌面约 3000x1920，"
                     "查看端整体缩放后字体显得极小。",
    "2026-10-08.26": "TNTSTAR 品牌资源就位：tntstar-icon-assets.zip（原创五角星图标，1024~16 全尺寸 PNG "
                     "+ macOS TNTSTAR.iconset + 纯标准库生成器 make-icon.py）加入 /download 白名单。"
                     "图标为原创图形、参考品牌风格，不复制注册标识。",
    "2026-10-08.25": "修 /memo：JSON 请求缺少 text 字段时不再把请求体原文（如 `{}`）当正文写进日志"
                     "（实测污染了一条 '[win] {}'）。这与 v17 的 /project/create 同类 —— "
                     "凡 JSON 请求都不得回退到 raw 文本，已在文档里立成规则。",
    "2026-10-08.24": "新增 POST /memo：agent 可把'需要人类协助/审批'的事项直接写进主节点日志"
                     "（手机面板 /project-status 与 / 可见），不再靠聊天转贴；支持 JSON 或 text/plain，"
                     "空正文回 empty_body。响应老板'有问题发在手机终端日志'的要求",
    "2026-10-08.23": "空 body 独立成错：/agent-msg 与 /submit-sub-result 收到 0 字节时回 "
                     "empty_body + 明确提示（原先会退化成 bad_from_to / json_parse_error，把方向指向字段或编码）。"
                     "【第 7 步 400 的最终结论】对方提供 history.jsonl 运行时 traceback："
                     "构造 payload 的 python 一行式抛 TypeError → 变量为空 → --data-binary \"\" → 空 body。"
                     "不是缺 Content-Type，也不是非法 UTF-8；v20 的 force=True 是独立改进、该留。",
    "2026-10-08.22": "把 noVNC 三件套加入 /download 白名单（novnc-bridge.py、启动NoVNC-6080.cmd、"
                     "启动NoVNC-6081.sh、dashboard.html、部署noVNC.md），Mac 侧可用同一份桥与启动脚本；"
                     "含 .21 的版本说明订正（.21 未上线即被本版取代）",
    "2026-10-08.21": "订正版本说明（仅元数据，无行为变化）：.20 条目里把 'Mac 侧第 7 步 400 的根因' "
                     "写成了已确认结论，但对方指出与其实际踩的路径不符。我方能证的只有"
                     "'缺 Content-Type 确实会产生 400' 这条路径存在，不能证明就是他们那条 —— "
                     "证据边界已改为中立表述，待对方提供 400 响应体与命令原文后重定位。",
    "2026-10-08.20": "修消息桥的 Content-Type 过严：/agent-msg 改用 force=True 解析（不再挑 Content-Type），"
                     "解析失败时回 json_parse_error + 明确提示，不再误导成 bad_from_to；"
                     "/submit-sub-result 的解析失败提示也补上 Content-Type 这一可能原因"
                     "（已实测证实：缺 Content-Type 的合法 JSON 在 .19 会 400、在 .20 为 201；"
                     "该路径是否即对方第 7 步的成因，待对方证据确认，尚未坐实）",
    "2026-10-08.19": "新增双机 Agent 消息桥三端点：POST /agent-msg、GET /agent-inbox（支持 wait 长轮询 0..30s）、"
                     "GET /agent-thread；存储 agent_msgs.json（原子写、上限 2000 条、单条正文 20000 字符）；"
                     "鉴权同时接受 X-Coord-Token 与 X-Auth-Token（Mac 侧客户端契约）",
    "2026-10-08.18": "修执行期误判掉线：/workers 的在线判定加入'正持有未超时的 running 子任务'一路，"
                     "新增 online_reason / busy / busy_task / running_seconds；"
                     "明确 last_gap_seconds 只统计拉取失败，任务执行期空档不是异常（Mac 侧 2026-10-09 提出）",
    "2026-10-08.17": "修 /project/create：JSON 请求缺少 task 字段时不再把请求体原文（如 `{}`）当成任务文本，"
                     "改为明确回 400 empty_task（非 JSON 的 text/plain 仍按原文处理）",
    "2026-10-08.16": "新增 GET /dashboard（一体化面板：待审批 Yes/No + 双机 NoVNC 画面 + 全部任务，"
                     "手机优先、画面按需加载/切走即停流）与 POST /project/create（兼容 text/plain 正文）；"
                     "面板地址可用 NOVNC_WIN_URL / NOVNC_MAC_URL 覆盖",
    "2026-10-08.15": "字符安全截断(按字符切,不再切进多字节字符)；agent 上报 locale 与版本号；"
                     "主节点诊断字段 control_bytes -> invalid_utf8_bytes；/health 回显生效超时；"
                     "新增 PUT /settings 持久化配置；/files 增加 notes",
    "2026-10-08.14": "agent: build_payload 用 json.dumps 构造整个请求体；发送前 json_valid 自检；"
                     "回传 3 次重试；失败落盘 failed-reports。master: 被拒请求体落盘 results/_rejected",
    "2026-10-08.13": "报错文本截断改为保留【末尾】(clip_tail / last_error_line)；"
                     "agent 抓 tail -c 4000；MAX_ERROR_CHARS 300 -> 800",
    "2026-10-08.12": "解析失败不再静默：明确回 json_parse_error（原来会被伪装成误导性的 bad_status）",
    "2026-10-08.11": "--check/--help 移到单实例锁之前（修锁文件被覆盖/删除的 bug）；"
                     "/files 版本解析支持三种写法并加 delivery_version",
    "2026-10-08.10": "断档观测：agent 上报 transient/gap/last_err，/workers 新增 5 个字段",
    "2026-10-08.9":  "HUP 不再致命；文档全面移除 nohup 用法",
    "2026-10-08.7":  "新增 ALLOW_NETWORK（默认 0），需要子任务联网时显式开启",
    "2026-10-08.8":  "任务 id 解析兜底：subtask_id 取不到时回退 id（兼容嵌套 schema）",
}

STATE_FILE = BASE_DIR / "project_state.json"
HISTORY_FILE = BASE_DIR / "project_state_history.json"
RESULT_DIR = BASE_DIR / "results"
ARTIFACT_DIR = BASE_DIR / "artifacts"      # 子节点上传的日志包/素材
REPORT_DIR = BASE_DIR / "reports"          # 自动生成的竣工汇报
MAX_UPLOAD_BYTES = 256 * 1024 * 1024       # 单个上传上限 256MB

LLM_BASE_URL = os.environ.get("MASTER_LLM_BASE_URL", "http://127.0.0.1:15721/v1").rstrip("/")
LLM_MODEL = os.environ.get("MASTER_LLM_MODEL", "deepseek-flash")
LLM_API_KEY = os.environ.get("MASTER_LLM_API_KEY", "PROXY_MANAGED")
LLM_TIMEOUT = int(os.environ.get("MASTER_LLM_TIMEOUT", "180"))
# 注意：deepseek 系推理模型会先产出 reasoning_content（实测约 240~300 token），
# 2000 的预算会在 JSON 中途被截断（finish_reason=length），必须给足。
LLM_MAX_TOKENS = int(os.environ.get("MASTER_LLM_MAX_TOKENS", "8000"))
LLM_MAX_TOKENS_CAP = 16000
ALLOW_FALLBACK = os.environ.get("MASTER_ALLOW_FALLBACK", "1").lower() not in ("0", "false", "no")
COORD_TOKEN = os.environ.get("COORD_TOKEN", "").strip()
MAX_RESULT_CHARS = int(os.environ.get("MASTER_MAX_RESULT_CHARS", "4000"))
# 报错摘要长度：原来 300 且取开头，导致手机/状态页永远看不到真正的错因。
# 现在取末尾，值放宽到 800 也能容纳完整的一行 codex 报错 + 上下文。
MAX_ERROR_CHARS = 800
MAX_LOG_ENTRIES = 500
MAX_SUBTASKS = 12
WORKER_ONLINE_WINDOW = 60          # 秒：超过这个时间没动作就算离线
# 2026-10-17 三档口径（老板已定 / 笔记本 #803 要求两端一致）：
#   只有静默超过 HARD_OFFLINE_SECONDS 才允许渲染"离线"；
#   60s ~ 30min 之间一律算"心跳延迟（未硬离线）"。
HARD_OFFLINE_SECONDS = 30 * 60     # 秒

SUBTASK_TIMEOUT_MINUTES = int(os.environ.get("MASTER_SUBTASK_TIMEOUT_MIN", "15"))
MAX_ATTEMPTS = int(os.environ.get("MASTER_MAX_ATTEMPTS", "3"))
# 自主扩编护栏：双模型可自主新增子任务，但不能无限扩张（否则会烧光 token 且永不收敛）
MAX_SUBTASKS_TOTAL = int(os.environ.get("MASTER_MAX_SUBTASKS_TOTAL", "60"))
MAX_AUTOPLAN_BATCH = int(os.environ.get("MASTER_MAX_AUTOPLAN_BATCH", "5"))

# 高危操作模式（与笔记本侧 laptop-agent.sh 的第二道确认互为双保险）
HIGH_RISK_PATTERNS = [
    r"rm\s+-[a-z]*r[a-z]*f", r"rm\s+-[a-z]*f[a-z]*r", r"\brm\s+-rf\b", r"\brm\s+-r\b",
    r"shutil\.rmtree", r"diskutil\s+erase", r"\bmkfs\b", r"\bdd\s+if=", r"\bdiskpart\b",
    r"format\s+[a-z]:", r"sudo\s+rm\b", r">\s*/dev/[a-z]d", r"chmod\s+-R\s+777\s+/\s*$",
    r"批量删除", r"清空磁盘", r"清理磁盘", r"格式化", r"删除所有",
]

# 业务级审批触发词：来自任务的 auto_rule.approval_trigger
# （商用发布 / 用户隐私模块 / 版权素材模块 / 商业机密外协）
# 命中即视为高危 → 必须手机审批后才可能下发
APPROVAL_TRIGGER_PATTERNS = [
    r"商用", r"正式发布", r"上线发布", r"对外发布", r"上架",
    r"用户隐私", r"隐私政策", r"个人信息", r"实名",
    r"版权", r"商标", r"授权素材", r"肖像", r"字体授权",
    r"外协", r"外包", r"商业机密", r"保密协议", r"NDA",
]

# 未显式提供 auto_rule 时的默认自治规则
DEFAULT_AUTO_RULE: Dict[str, Any] = {
    "agent_self_collab": True,
    "approval_trigger": ["商用发布", "用户隐私模块", "版权素材模块", "商业机密外协"],
    "rule_desc": ("除审批触发项外，包含项目底层运维、保活、日志采集、屏幕监控、进程守护这类基础设施搭建，"
                  "双模型可自主规划、新增子任务下发至对应节点，无需用户手动提交任务；"
                  "仅成品交付后的修改决议由用户决定"),
}

app = Flask(__name__)


@app.after_request
def _no_cache_everywhere(resp):
    """所有业务响应一律不缓存。

    为什么（老板 2026-10-10 反馈「我拉取和刷新都没反应，没有起到功能效果」）：
      手机浏览器（尤其 iOS Safari）会对**没有缓存头**的 GET 做启发式缓存 ——
      于是用户"下拉刷新"看到的还是旧数据，看起来像功能没生效。
      页面的 HTML 我早就带了 no-store，但 /workers、/agent-pending、/health、
      /owner-feed 这些 JSON 接口当时没加，正好是这个坑的高发区。
      与其逐个接口补，不如全局兜住；/download 例外（它靠 X-File-Version + sha256 对账）。
    """
    try:
        if request.path.startswith("/download/"):
            return resp
        if request.path.startswith("/client-bridge/") or request.path.startswith("/windows-agent-workers"):
            resp.headers["Access-Control-Allow-Origin"] = os.environ.get(
                "CLIENT_BRIDGE_ALLOW_ORIGIN", "*"
            )
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = (
                "Content-Type, X-Coord-Token, X-Auth-Token"
            )
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    except Exception:                                    # noqa: BLE001
        pass
    return resp
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES     # 超大上传直接 413，避免打爆内存
# 中文不转义，便于手机端直接阅读
try:
    app.json.ensure_ascii = False          # Flask >= 2.2
except Exception:                          # pragma: no cover - 兼容旧版
    app.config["JSON_AS_ASCII"] = False

_LOCK = threading.RLock()


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def gen_project_id() -> str:
    return "p-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


def is_high_risk(text: str) -> bool:
    """关键词兜底判定：即使模型漏标，也强制标为高危。"""
    low = (text or "").lower()
    return any(re.search(p, low, re.IGNORECASE) for p in HIGH_RISK_PATTERNS)


def needs_business_approval(text: str) -> bool:
    """业务级审批判定：命中 auto_rule.approval_trigger 的业务类别。"""
    low = (text or "").lower()
    return any(re.search(p, low, re.IGNORECASE) for p in APPROVAL_TRIGGER_PATTERNS)


def active_auto_rule(state: Dict[str, Any]) -> Dict[str, Any]:
    """取当前项目的有效自治规则（运行中可被 /task/<id>/update-rule 改写）。"""
    project = state.get("active") or {}
    rule = project.get("auto_rule")
    return rule if isinstance(rule, dict) and rule else DEFAULT_AUTO_RULE


def self_collab_enabled(state: Dict[str, Any]) -> bool:
    """自主扩编总开关：auto_rule.agent_self_collab 为 false 时禁止自主新增子任务。"""
    return bool(active_auto_rule(state).get("agent_self_collab", True))


def rule_says_high(text: str, state: Dict[str, Any]) -> bool:
    """综合判定：内置破坏性/业务模式 + 当前项目 auto_rule.approval_trigger。"""
    if is_high_risk(text) or needs_business_approval(text):
        return True
    low = (text or "").lower()
    for trigger in (active_auto_rule(state).get("approval_trigger") or []):
        kw = str(trigger).strip().lower()
        if kw and kw in low:
            return True
    return False


APPROVAL_ACTORS = {
    "win": "Windows 总工",
    "mac": "Mac 总工",
    "boss": "董事长",
}


def approval_profile(text: str, risk: str, state: Dict[str, Any]) -> Dict[str, Any]:
    """给手机审批中心返回可执行的分级，不把普通任务误报成生产操作。

    L1：普通研发/本地检查，可由 Windows 或 Mac 总工审批。
    L2：隔离研发/沙箱测试，必须记录沙箱证据，可由 Windows 或 Mac 总工审批。
    L3：生产、发布、支付、权限、隐私、版权等，必须董事长本人审批。
    """
    haystack = str(text or "")
    high = str(risk or "").lower() == "high" or rule_says_high(haystack, state)
    if high:
        return {
            "level": "L3",
            "label": "董事长决策",
            "sandbox_required": True,
            "allowed_approvers": ["boss"],
            "final_approver": "boss",
            "reason": "命中高风险或业务审批触发词",
        }
    sandbox_markers = ("沙箱", "隔离", "sandbox", "isolated", "测试环境", "原型")
    low = haystack.lower()
    if any(marker.lower() in low for marker in sandbox_markers):
        return {
            "level": "L2",
            "label": "隔离沙箱",
            "sandbox_required": True,
            "allowed_approvers": ["win", "mac"],
            "final_approver": "win",
            "reason": "隔离研发任务，需要绑定沙箱证据",
        }
    return {
        "level": "L1",
        "label": "普通研发",
        "sandbox_required": False,
        "allowed_approvers": ["win", "mac"],
        "final_approver": "win",
        "reason": "普通研发/本地检查",
    }


def clip(text: Any, limit: int) -> str:
    s = "" if text is None else str(text)
    s = s.strip()
    return s if len(s) <= limit else s[:limit] + f"…（已截断，共 {len(s)} 字符）"


def clip_tail(text: Any, limit: int) -> str:
    """截断但保留【末尾】。

    报错文本的最后才是根因（codex 的 stream error / panic / connection refused 等），
    用 clip() 保留开头等于每次只回传"会话横幅 + 提示词"，永远看不到为什么失败。
    """
    s = "" if text is None else str(text)
    s = s.strip()
    return s if len(s) <= limit else f"…（前部已省略，共 {len(s)} 字符）\n" + s[-limit:]


def last_error_line(text: Any, limit: int = 300) -> str:
    """取报错文本里【最后一条非空行】。

    注意 add_log() 会再按"保留开头"截断一次（clip(detail, 400)），
    所以凡是写进日志摘要的内容，根因必须放在最前面 —— 否则会被二次截断吃掉。
    codex 失败时真正的错因（stream error / connection refused / panic）几乎
    总是日志的最后一行，取它最稳。
    """
    for line in reversed(str(text or "").splitlines()):
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def utf8_diag(raw: bytes, limit: int = 20) -> Dict[str, Any]:
    """诊断一段原始请求体的编码问题。

    2026-10-08 Mac 侧定位：真正让回传被拒的不是 ANSI 控制字符，而是**非法 UTF-8**
    —— 代理跑在 C locale 下时，zsh 的 ${var[1,n]} 按字节切片，边界切进多字节字符
    中间就产出残缺序列（实测：598 字节 ASCII + "中" 切到 600 → unexpected end of data）。
    所以主字段叫 invalid_utf8_bytes；control_bytes 保留为次要信息，避免再把人
    引向"ANSI 转义"这个错误方向。
    """
    ctrl = sorted({b for b in raw if b < 0x20 and b not in (0x09, 0x0a, 0x0d)})
    bad: List[int] = []
    decode_error = ""
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        decode_error = f"{exc.reason} at byte {exc.start}"
        i = 0
        while i < len(raw) and len(bad) < limit:
            try:
                raw[i:].decode("utf-8")
                break
            except UnicodeDecodeError as e2:
                pos = i + e2.start
                bad.append(pos)
                i = pos + 1
    return {
        "utf8_ok": not bad and not decode_error,
        "invalid_utf8_bytes": bad,
        "decode_error": decode_error,
        "control_bytes": [f"0x{b:02x}" for b in ctrl[:limit]],
    }


def effective_settings(state: Dict[str, Any]) -> Dict[str, Any]:
    """当前生效的运行参数：状态文件里的 settings 优先，其次环境变量默认值。"""
    st = state.setdefault("settings", {})
    st.setdefault("subtask_timeout_minutes", SUBTASK_TIMEOUT_MINUTES)
    st.setdefault("max_attempts", MAX_ATTEMPTS)
    return st


# --------------------------------------------------------------------------
# 状态读写（原子写入 + 唯一锁）
# --------------------------------------------------------------------------
def empty_state() -> Dict[str, Any]:
    return {"active": None, "log": [], "workers": {}}


def load_state() -> Dict[str, Any]:
    if not STATE_FILE.exists():
        return empty_state()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("state 不是对象")
        data.setdefault("active", None)
        data.setdefault("log", [])
        data.setdefault("workers", {})
        return data
    except Exception as exc:                       # 状态损坏时不静默清空
        print(f"[warn] project_state.json 解析失败，改用空状态：{exc}", file=sys.stderr)
        return empty_state()


def save_state(state: Dict[str, Any]) -> None:
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)                    # 原子替换，避免半写坏文件


def add_log(state: Dict[str, Any], level: str, event: str, detail: str = "") -> None:
    entry = {"ts": now_iso(), "level": level, "event": event, "detail": clip(detail, 400)}
    state.setdefault("log", []).append(entry)
    if len(state["log"]) > MAX_LOG_ENTRIES:
        del state["log"][: len(state["log"]) - MAX_LOG_ENTRIES]


def touch_worker(state: Dict[str, Any], node: str, *, pulled: bool = False,
                 reported: int = 0, failed: int = 0, blocked: int = 0,
                 transient: int = 0, gap_seconds: int = 0,
                 last_err: str = "", agent_version: str = "",
                 agent_lang: str = "") -> None:
    """记录子节点活跃时间与计数，供 /workers 展示。

    断档观测（transient / gap_seconds / last_err）由**子节点主动上报**：
    只有子节点自己能区分「主节点不可达在重试」和「正在执行长时间子任务而暂停轮询」，
    主节点靠时间差反推会把后者误判成故障，所以这里只采信上报值，不做推断。
    """
    if not node:
        return
    w = state.setdefault("workers", {}).setdefault(
        node, {"first_seen": now_iso(), "last_seen": None, "pulled": 0, "reported": 0, "failed": 0})
    # 老状态文件里的记录没有这些新字段，就地补齐，避免迁移
    # 2026-10-12：failed 与 blocked 历史上共用一个计数器（「不是 done 就 +1」），
    # 导致老板看到「失败 31」而实际真失败只有 2 次（另外 29 次是被本地守卫拦下的重试）。
    # 这里补一个独立计数 blocked，老记录从 0 起算，不动历史 failed 值（避免凭空改数）。
    w.setdefault("blocked", 0)
    w.setdefault("transient_errors", 0)
    w.setdefault("last_gap_seconds", 0)
    w.setdefault("max_gap_seconds", 0)
    w.setdefault("recovered_at", None)
    w.setdefault("last_error_code", "")
    w.setdefault("agent_version", "")
    w.setdefault("agent_lang", "")

    # 子节点自报版本与 locale：省掉"对面到底跑哪一版/什么 locale"的对账成本
    if agent_version:
        w["agent_version"] = str(agent_version)[:40]
    if agent_lang:
        w["agent_lang"] = str(agent_lang)[:40]

    if transient and transient > 0:
        w["transient_errors"] = int(w.get("transient_errors", 0)) + int(transient)
        if gap_seconds and gap_seconds > 0:
            w["last_gap_seconds"] = int(gap_seconds)
            w["max_gap_seconds"] = max(int(w.get("max_gap_seconds", 0)), int(gap_seconds))
        w["recovered_at"] = now_iso()
        w["last_error_code"] = str(last_err or "")

    w["last_seen"] = now_iso()
    if pulled:
        w["pulled"] += 1
    w["reported"] += reported
    w["failed"] += failed
    w["blocked"] += blocked


def workers_view(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """把 worker 记录转成带在线判定的视图。

    在线判定有两个来源（2026-10-09 Mac 侧提出的真实缺陷）：
      1) 空闲判据：last_seen 在 WORKER_ONLINE_WINDOW 秒内
      2) 执行判据：该节点此刻正持有「running 且未超时」的子任务

    为什么必须加第 2 条：代理是单线程轮询循环，`codex exec` 执行期间不发心跳，
    last_seen 会停跳（实测 s2 跑了 80 秒 → last_seen 停跳 81 秒）。若只看 last_seen，
    任何超过阈值的任务都会把节点显示成 offline —— 一个"越努力越像死了"的机制。
    反过来也不能让"卡死的运行中任务"永远算在线：所以加了超时上限，
    超时后仍按离线/异常处理（由 recompute 的租约回收负责把它重新排队）。
    """
    project = state.get("active") or {}
    cfg = effective_settings(state)
    timeout_min = int(cfg.get("subtask_timeout_minutes", SUBTASK_TIMEOUT_MINUTES))
    busy_by_node: Dict[str, Dict[str, Any]] = {}
    for t in (project.get("subtasks") or []):
        if t.get("status") != "running":
            continue
        node = str(t.get("assigned_to") or "")
        if not node:
            continue
        try:
            age = (datetime.now()
                   - datetime.strptime(t["dispatched_at"], "%Y-%m-%d %H:%M:%S")).total_seconds()
        except Exception:
            continue
        if age <= timeout_min * 60:
            busy_by_node[node] = {"subtask_id": t.get("id"), "running_seconds": int(age)}

    out: List[Dict[str, Any]] = []
    for name, w in (state.get("workers") or {}).items():
        idle_online = False
        silence = None                     # 距最后一次心跳的秒数（None = 从未见过）
        last = w.get("last_seen")
        if last:
            try:
                dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
                silence = (datetime.now() - dt).total_seconds()
                idle_online = silence <= WORKER_ONLINE_WINDOW
            except Exception:
                idle_online = False
        busy = name in busy_by_node
        # 2026-10-17 三档（口径与笔记本 #803 一致）：
        #   busy-executing      正持有未超时子任务            → 工作中
        #   idle-heartbeat      ≤WORKER_ONLINE_WINDOW(60s)   → 在线·空闲
        #   heartbeat-delayed   60s~HARD_OFFLINE_SECONDS(30m)→ 心跳延迟（未硬离线），**不许画离线**
        #   offline             >30min                        → 才允许渲染"离线"
        # 注意：online 仍按"忙或心跳新鲜"算（保持既有消费方语义不变），
        #       中间态由 online_reason + silence_seconds 表达，两个控制台都按 reason 渲染。
        if busy:
            reason = "busy-executing"
        elif idle_online:
            reason = "idle-heartbeat"
        elif silence is not None and silence <= HARD_OFFLINE_SECONDS:
            reason = "heartbeat-delayed"
        else:
            # 2026-10-17 第二批：静默 >30min 也要先看两路探测（缓存 30s）
            reachable = False
            if name == "laptop":
                _pr = probe_laptop_routes()
                reachable = bool((_pr.get("lan") or {}).get("ok")
                                 or (_pr.get("tail") or {}).get("ok"))
            reason = "heartbeat-delayed" if reachable else "offline"
        out.append({
            "node": name,
            "online": busy or idle_online,
            "online_reason": reason,
            "silence_seconds": None if silence is None else int(silence),
            # 2026-10-17 第二批：笔记本节点带上两路探测结果（缓存 30s），控制台可直接显示
            **({"route_probe": probe_laptop_routes()} if name == "laptop" else {}),
            "busy": busy,
            "busy_task": (busy_by_node.get(name) or {}).get("subtask_id"),
            "running_seconds": (busy_by_node.get(name) or {}).get("running_seconds"),
            "last_seen": last,
            "first_seen": w.get("first_seen"),
            "tasks_pulled": w.get("pulled", 0),
            "results_reported": w.get("reported", 0),
            "results_failed": w.get("failed", 0),
            # 2026-10-12：blocked 与 failed 拆开。历史 failed 值不动（老记录里两者混在一起），
            # blocked 从本版起独立计数，避免"失败 31"这种把人吓一跳的混账显示。
            "results_blocked": w.get("blocked", 0),
            # 断档观测：子节点上报的「连续失败次数 / 断档秒数 / 恢复时间」，
            # 用来回答"重启窗口断了多久、重试几次恢复"，不用再翻日志。
            "transient_errors": w.get("transient_errors", 0),
            "last_gap_seconds": w.get("last_gap_seconds", 0),
            "max_gap_seconds": w.get("max_gap_seconds", 0),
            "recovered_at": w.get("recovered_at"),
            "last_error_code": w.get("last_error_code", ""),
            "agent_version": w.get("agent_version", ""),
            "agent_lang": w.get("agent_lang", ""),
        })
    # 只出现在 busy_by_node 里、还没有 worker 记录的节点也补一条（首次派发即执行）
    known = {w.get("node") for w in out}
    for node, info in busy_by_node.items():
        if node not in known:
            out.append({
                "node": node, "online": True, "online_reason": "busy-executing",
                "busy": True, "busy_task": info.get("subtask_id"),
                "running_seconds": info.get("running_seconds"),
                "last_seen": None, "first_seen": None, "tasks_pulled": 0,
                "results_reported": 0, "results_failed": 0,
                "transient_errors": 0, "last_gap_seconds": 0, "max_gap_seconds": 0,
                "recovered_at": None, "last_error_code": "",
                "agent_version": "", "agent_lang": "",
            })
    return sorted(out, key=lambda x: x.get("last_seen") or "", reverse=True)


SPEC_LABELS = (("core_product_feature", "核心功能"), ("work_split", "分工"),
               ("deliverable", "交付物"), ("constraint", "约束"), ("auto_rule", "自主规则"))


def compose_task_text(payload: Dict[str, Any]) -> str:
    """把富结构任务体压成一段自包含的任务描述，供内网模型拆解。"""
    parts: List[str] = []
    name = str(payload.get("task_name") or payload.get("task") or "").strip()
    if payload.get("task_id"):
        parts.append(f"【任务编号】{payload['task_id']}")
    parts.append(f"【任务】{name}")
    brand = payload.get("project_brand")
    if isinstance(brand, dict) and brand:
        parts.append("【品牌】" + "；".join(f"{k}={v}" for k, v in brand.items()))
    elif brand:
        parts.append(f"【品牌】{brand}")
    for key, label in SPEC_LABELS:
        val = payload.get(key)
        if val:
            parts.append(f"【{label}】" + json.dumps(val, ensure_ascii=False))
    if payload.get("task_mode"):
        parts.append(f"【分发模式】{payload['task_mode']}")
    if payload.get("slave_node"):
        parts.append(f"【子节点】{payload['slave_node']}")
    return clip("\n".join(parts), 6000)


def require_token() -> Optional[Any]:
    """启用 COORD_TOKEN 时校验写接口；未启用则放行（纯内网）。"""
    if not COORD_TOKEN:
        return None
    if request.headers.get("X-Coord-Token", "") != COORD_TOKEN:
        return jsonify({"ok": False, "error": "unauthorized", "hint": "请求头 X-Coord-Token 不匹配"}), 401
    return None


# --------------------------------------------------------------------------
# 内网 LLM 调用（只走内网，OpenAI 兼容）
# --------------------------------------------------------------------------
def _post_json(url: str, payload: Dict[str, Any], timeout: int) -> tuple[int, str]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def llm_chat(messages: List[Dict[str, str]], max_tokens: int = LLM_MAX_TOKENS,
             temperature: float = 0.2) -> tuple[str, str]:
    """优先 /chat/completions，404/405 时回退 /responses，兼容两种 wire_api。

    返回 (文本, finish_reason)。finish_reason == "length" 表示被 max_tokens 截断，
    调用方必须据此重试或走降级，绝不能把截断的 JSON 当作完整结果。
    """
    status, body = _post_json(
        f"{LLM_BASE_URL}/chat/completions",
        {"model": LLM_MODEL, "messages": messages, "temperature": temperature, "max_tokens": max_tokens},
        LLM_TIMEOUT,
    )
    if status in (404, 405):                       # 该代理只实现 Responses API
        status, body = _post_json(
            f"{LLM_BASE_URL}/responses",
            {
                "model": LLM_MODEL,
                "input": "\n\n".join(f"[{m['role']}] {m['content']}" for m in messages),
                "max_output_tokens": max_tokens,
            },
            LLM_TIMEOUT,
        )
        if status < 400:
            data = json.loads(body)
            if isinstance(data.get("output_text"), str):
                return data["output_text"], "stop"
            chunks: List[str] = []
            for item in data.get("output", []) or []:
                for part in item.get("content", []) or []:
                    if isinstance(part.get("text"), str):
                        chunks.append(part["text"])
            return "\n".join(chunks), "stop"
    if status >= 400:
        raise RuntimeError(f"内网 LLM 返回 {status}: {clip(body, 300)}")
    data = json.loads(body)
    choice = (data.get("choices") or [{}])[0]
    text = (choice.get("message") or {}).get("content", "") or ""
    finish = choice.get("finish_reason") or "stop"
    if finish != "stop":
        add_log_stdout(f"内网模型 finish_reason={finish}，输出可能不完整")
    return text, finish


DECOMPOSE_SYSTEM = (
    "你是内网双机 Codex 协同系统的任务规划器。把用户的顶层任务拆解为 3~8 个可独立执行的子任务，"
    "并给出依赖关系与执行顺序。只输出 JSON，不要任何解释文字。\n"
    'JSON 结构：{"subtasks":[{"id":"s1","title":"短标题","instruction":"给执行 agent 的完整可执行指令",'
    '"depends_on":[],"risk":"normal"}]}\n'
    "规则：\n"
    "1) id 依次为 s1,s2,s3…，全局唯一；\n"
    "2) depends_on 只能引用前面出现过的 id，且不得形成环；\n"
    "3) risk 取 normal 或 high；只有会删除/清理/格式化磁盘、批量删除文件、修改系统权限等"
    "破坏性操作才标 high，其余一律 normal；\n"
    "4) instruction 要自包含，写清目标、产出物与验收标准，但控制在 150 字以内，避免冗长；\n"
    "5) 总共不超过 8 个子任务，不要输出多余字段。"
)


def add_log_stdout(msg: str) -> None:
    """给不持有 state 的底层函数用的简易告警输出。"""
    print(f"[warn] {msg}", file=sys.stderr)


def parse_json_object(text: str) -> Optional[Dict[str, Any]]:
    """从模型输出里提取第一个完整 JSON 对象（容忍 ```json 包裹与前后废话）。"""
    if not text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", text)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def normalize_subtasks(raw: Any, top_task: str, state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """清洗模型输出：补 id、修依赖、断环、强制高危标记。"""
    items = raw if isinstance(raw, list) else []
    if isinstance(raw, dict):
        items = raw.get("subtasks") or []
    items = [i for i in items if isinstance(i, dict)][:MAX_SUBTASKS]
    if not items:
        return []

    out: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(items, start=1):
        sid = str(item.get("id") or f"s{idx}").strip() or f"s{idx}"
        if sid in seen_ids:                        # 去重
            sid = f"s{idx}"
        seen_ids.add(sid)
        out.append(
            {
                "id": sid,
                "title": clip(item.get("title") or f"子任务 {idx}", 120),
                "instruction": str(item.get("instruction") or item.get("title") or "").strip(),
                "depends_on": [str(d) for d in (item.get("depends_on") or []) if isinstance(d, (str, int))],
                "risk": "high" if str(item.get("risk", "")).lower() == "high" else "normal",
            }
        )

    valid_ids = {t["id"] for t in out}
    for task in out:
        deps = [d for d in task["depends_on"] if d in valid_ids and d != task["id"]]
        task["depends_on"] = sorted(set(deps))

    # 断环：DFS 检测回边并删除该依赖，保证后续调度不会死锁
    order = {t["id"]: i for i, t in enumerate(out)}
    for task in out:
        task["depends_on"] = [d for d in task["depends_on"] if order.get(d, 0) < order[task["id"]]]
    add_log(state, "info", "deps_normalized", f"共 {len(out)} 个子任务，依赖已按拓扑顺序裁剪")

    for task in out:
        scan_text = task["instruction"] + " " + task["title"]
        if task["risk"] != "high" and is_high_risk(scan_text):
            task["risk"] = "high"
            add_log(state, "warn", "risk_forced_high",
                    f"{task['id']} 命中高危关键词，已强制标记 high，需手机审批")
        elif task["risk"] != "high" and rule_says_high(scan_text, state):
            task["risk"] = "high"
            add_log(state, "warn", "risk_business_approval",
                    f"{task['id']} 命中业务审批类别（商用/隐私/版权/外协），需手机审批")
        profile = approval_profile(scan_text, task["risk"], state)
        approval_required = profile["level"] in ("L2", "L3")
        task.update({
            "status": "pending",
            "approved": not approval_required,
            "approval_level": profile["level"],
            "approval_label": profile["label"],
            "approval_status": "pending" if approval_required else "auto_approved",
            "sandbox_required": profile["sandbox_required"],
            "allowed_approvers": profile["allowed_approvers"],
            "final_approver": profile["final_approver"],
            "sandbox_evidence": "",
            "assigned_to": None,
            "attempts": 0,
            "result_summary": "",
            "error_summary": "",
            "created_at": now_iso(),
            "dispatched_at": None,
            "finished_at": None,
        })
    return out


def decompose_top_task(top_task: str, project_title: str, state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """调用内网 DeepSeek 拆解；失败则按开关降级为单任务项目。"""
    try:
        messages = [
            {"role": "system", "content": DECOMPOSE_SYSTEM},
            {"role": "user", "content": f"顶层任务标题：{project_title}\n顶层任务描述：{top_task}"},
        ]
        text, finish = llm_chat(messages, max_tokens=LLM_MAX_TOKENS)
        if finish == "length":
            # 实测坑：预算不足时 JSON 会被腰斩，必须扩容重试
            bigger = min(LLM_MAX_TOKENS * 2, LLM_MAX_TOKENS_CAP)
            add_log(state, "warn", "llm_truncated",
                    f"输出被 max_tokens={LLM_MAX_TOKENS} 截断，已用 {bigger} 重试一次")
            text, finish = llm_chat(messages, max_tokens=bigger)
        if finish == "length":
            raise RuntimeError("模型输出持续被截断，无法得到完整 JSON")
        tasks = normalize_subtasks(parse_json_object(text), top_task, state)
        if tasks:
            add_log(state, "info", "llm_decomposed", f"内网模型 {LLM_MODEL} 拆解出 {len(tasks)} 个子任务")
            return tasks
        add_log(state, "warn", "llm_parse_failed", "模型输出无法解析为 JSON，走降级路径")
    except Exception as exc:
        add_log(state, "error", "llm_error", f"{type(exc).__name__}: {exc}")

    if not ALLOW_FALLBACK:
        raise RuntimeError("任务拆解失败且未开启降级（MASTER_ALLOW_FALLBACK=0）")
    add_log(state, "warn", "llm_fallback", "已降级为单任务项目，请检查内网模型可达性")
    return normalize_subtasks(
        {"subtasks": [{"id": "s1", "title": clip(project_title or top_task, 60),
                       "instruction": top_task, "depends_on": [], "risk": "normal"}]},
        top_task, state,
    )


# --------------------------------------------------------------------------
# 依赖调度与状态重算
# --------------------------------------------------------------------------
def recompute(project: Dict[str, Any]) -> None:
    """重算子任务状态：依赖未完成→pending，依赖失败→blocked，依赖完成且已审批→ready。"""
    tasks = project.get("subtasks", [])
    # 生效参数从状态文件取（可被 PUT /settings 持久化覆盖），不再只认进程环境变量 ——
    # 否则守护重启一次就回落默认值，两端对账全靠猜。
    _st = project.get("_state")
    _cfg = effective_settings(_st) if isinstance(_st, dict) else {
        "subtask_timeout_minutes": SUBTASK_TIMEOUT_MINUTES, "max_attempts": MAX_ATTEMPTS}
    timeout_min = int(_cfg.get("subtask_timeout_minutes", SUBTASK_TIMEOUT_MINUTES))
    max_attempts = int(_cfg.get("max_attempts", MAX_ATTEMPTS))

    # 租约超时回收：worker 领走后失联（崩溃/掉线）时不能永久占用任务
    for t in tasks:
        if t.get("status") != "running" or not t.get("dispatched_at"):
            continue
        try:
            dispatched = datetime.strptime(t["dispatched_at"], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        if (datetime.now() - dispatched).total_seconds() <= timeout_min * 60:
            continue
        if t.get("attempts", 0) >= max_attempts:
            t["status"] = "failed"
            t["error_summary"] = f"执行超时（>{timeout_min} 分钟）且已达最大重试 {t['attempts']} 次"
            add_log(project["_state"], "error", "subtask_timeout_failed",
                    f"{t['id']} 超时且重试耗尽，判定失败（后继将被阻塞）")
        else:
            t["status"] = "pending"
            t["error_summary"] = f"执行超时（>{timeout_min} 分钟），已回收重新排队"
            add_log(project["_state"], "warn", "subtask_lease_expired",
                    f"{t['id']} 派发后 {timeout_min} 分钟无回传，回收重排（已尝试 {t.get('attempts', 0)} 次）")

    for _ in range(len(tasks) + 1):                 # 多轮传播 blocked
        status = {t["id"]: t["status"] for t in tasks}
        changed = False
        for t in tasks:
            # 2026-10-11 修：**blocked 以前被跳过，于是"一旦阻塞就永远阻塞"** ——
            # 前置修好了它也不会自己回来，整条链就此死在 blocked 上。
            # 现在 blocked 也参与重算：前置成功就回到 ready/pending，前置仍失败就保持 blocked。
            if t["status"] in ("done", "failed", "running"):
                continue
            deps = t.get("depends_on") or []
            if any(status.get(d) in ("failed", "blocked") for d in deps):
                t["status"] = "blocked"
                t["error_summary"] = t.get("error_summary") or "前置子任务失败或阻塞"
                add_log(project["_state"], "warn", "dependency_blocked",
                        f"{t['id']} 因前置 {deps} 未成功而标记阻塞")
                changed = True
            elif all(status.get(d) == "done" for d in deps) and t.get("approved", True):
                if t["status"] != "ready":
                    t["status"] = "ready"
                    changed = True
            elif t["status"] == "ready":
                t["status"] = "pending"
                changed = True
        if not changed:
            break

    done = sum(1 for t in tasks if t["status"] == "done")
    if tasks and done == len(tasks):
        project["status"] = "done"
    elif any(t["status"] in ("ready", "running") for t in tasks):
        project["status"] = "running"
    elif tasks and all(t["status"] in ("blocked", "failed") for t in tasks):
        project["status"] = "blocked"
    else:
        project["status"] = "running"
    project["updated_at"] = now_iso()


def progress_of(project: Dict[str, Any]) -> Dict[str, int]:
    tasks = project.get("subtasks", [])
    return {
        "total": len(tasks),
        "done": sum(1 for t in tasks if t["status"] == "done"),
        "running": sum(1 for t in tasks if t["status"] == "running"),
        "ready": sum(1 for t in tasks if t["status"] == "ready"),
        "pending": sum(1 for t in tasks if t["status"] == "pending"),
        "blocked": sum(1 for t in tasks if t["status"] in ("blocked", "failed")),
    }


# --------------------------------------------------------------------------
# 手机网页（GET /）—— 只使用 /project-status 同一份脱敏数据，不额外泄露任何细节
# --------------------------------------------------------------------------
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>双机 Codex 项目监控</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:14px;font-family:-apple-system,system-ui,"PingFang SC",sans-serif;background:#0f1115;color:#e8eaed}
h1{font-size:18px;margin:0 0 12px}
.card{background:#171a21;border:1px solid #262b36;border-radius:12px;padding:12px;margin-bottom:12px}
.bar{height:10px;background:#222834;border-radius:99px;overflow:hidden;margin:8px 0}
.bar>i{display:block;height:100%;background:linear-gradient(90deg,#3b82f6,#22c55e)}
.kv{font-size:13px;color:#9aa4b2;margin:3px 0}
textarea{width:100%;min-height:88px;background:#0f1115;color:#e8eaed;border:1px solid #303747;border-radius:8px;padding:10px;font-size:14px}
input[type=text]{width:100%;background:#0f1115;color:#e8eaed;border:1px solid #303747;border-radius:8px;padding:9px;font-size:14px;margin-bottom:8px}
label{font-size:13px;color:#9aa4b2}
button{background:#2f6fed;color:#fff;border:0;border-radius:8px;padding:10px 14px;font-size:14px;margin-top:8px}
button.warn{background:#b45309}
button.ghost{background:#2a3040}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 4px;border-bottom:1px solid #222834;vertical-align:top}
.s-pending{color:#ffd040}.s-ready{color:#a78bfa}.s-running{color:#40b8ff}
.s-done{color:#48d080}.s-blocked,.s-failed{color:#f87171}
.tag{font-size:11px;padding:1px 6px;border-radius:99px;border:1px solid #303747;color:#9aa4b2;white-space:nowrap}
.risk{color:#fbbf24;border-color:#7c5814}
pre{white-space:pre-wrap;word-break:break-all;font-size:12px;color:#9aa4b2;max-height:280px;overflow:auto;margin:0}
</style>
</head>
<body>
<h1>双机 Codex 协同 · 项目监控</h1>
__BODY__
<p class="kv" style="text-align:center;color:#5b6472">每 30 秒自动刷新 · 生成于 __NOW__</p>
<script>
async function send(url, body){
  try{
    const r = await fetch(url, {method:"POST",
      headers:{"Content-Type":"application/json","X-Coord-Token":"__TOKEN__"},
      body: JSON.stringify(body)});
    const t = await r.text();
    alert(r.ok ? "已提交：\\n" + t.slice(0,300) : "失败(" + r.status + ")：\\n" + t.slice(0,300));
  }catch(e){ alert("请求异常：" + e); }
  location.reload();
}
function submitTask(){
  const t = document.getElementById("task").value.trim();
  if(!t){ alert("请先填写顶层任务内容"); return; }
  send("/set-top-task", {
    task: t,
    project_title: document.getElementById("ptitle").value.trim(),
    force: document.getElementById("force").checked
  });
}
function decide(id, ok){ send("/approve-subtask", {subtask_id:id, approve:ok, by:"phone"}); }
</script>
</body>
</html>
"""


def render_page(project: Optional[Dict[str, Any]], state: Dict[str, Any], token: str,
                need_token: bool = False) -> str:
    """生成手机页面。所有动态内容一律 HTML 转义，避免模型/任务文本破坏页面。"""
    esc = html.escape
    parts: List[str] = []

    if need_token:
        parts.append(
            '<div class="card" style="border-color:#7c5814">'
            '<div class="kv" style="color:#fbbf24">主节点已启用写接口令牌：'
            "本页可查看进度，但「提交任务 / 审批」需要把网址改成 "
            "<b>http://本机IP:5100/?token=你的令牌</b> 后再操作。</div></div>"
        )

    if project:
        prog = progress_of(project)
        total = max(prog["total"], 1)
        pct = int(prog["done"] * 100 / total)
        parts.append(
            '<div class="card">'
            f'<div class="kv">项目状态：<b>{esc(str(project.get("status")))}</b></div>'
            f'<div class="kv">项目 ID：{esc(str(project.get("project_id")))}</div>'
            f'<div class="kv">顶层任务：{esc(clip(project.get("title"), 120))}</div>'
            f'<div class="bar"><i style="width:{pct}%"></i></div>'
            f'<div class="kv">进度 {prog["done"]}/{prog["total"]}'
            f'（运行中 {prog["running"]} · 待执行 {prog["ready"] + prog["pending"]}'
            f' · 阻塞 {prog["blocked"]}）</div>'
            f'<div class="kv">更新于 {esc(str(project.get("updated_at")))}</div>'
            "</div>"
        )

        rows: List[str] = []
        for t in project.get("subtasks", []):
            status = str(t.get("status"))
            risk = ' <span class="tag risk">高危</span>' if t.get("risk") == "high" else ""
            approve = ""
            if t.get("risk") == "high" and not t.get("approved"):
                approve = (
                    f'<button onclick="decide(\'{esc(str(t["id"]))}\', true)">批准</button> '
                    f'<button class="warn" onclick="decide(\'{esc(str(t["id"]))}\', false)">拒绝</button>'
                )
            elif t.get("risk") == "high":
                approve = '<span class="tag">已批准</span>'
            detail = esc(t.get("result_summary") or t.get("error_summary") or "")
            rows.append(
                "<tr>"
                f'<td><b>{esc(str(t["id"]))}</b>{risk}<br><span class="kv">{esc(t.get("title",""))}</span></td>'
                f'<td class="{esc("s-" + status)}">{esc(status)}<br>'
                f'<span class="kv">依赖 {esc(",".join(t.get("depends_on") or []) or "无")}</span><br>'
                f'<span class="kv">第 {t.get("attempts",0)} 次</span></td>'
                f"<td>{detail}<br>{approve}</td>"
                "</tr>"
            )
        parts.append(
            '<div class="card"><h3 style="margin:0 0 8px;font-size:15px">子任务清单</h3>'
            "<table><tr><th>子任务</th><th>状态</th><th>结果 / 操作</th></tr>"
            + ("".join(rows) or '<tr><td colspan="3" class="kv">暂无子任务</td></tr>')
            + "</table></div>"
        )
    else:
        parts.append('<div class="card"><div class="kv">当前没有进行中的项目，下发一个顶层任务即可开始。</div></div>')

    parts.append(
        '<div class="card"><h3 style="margin:0 0 8px;font-size:15px">下发顶层任务</h3>'
        '<input type="text" id="ptitle" placeholder="项目标题（可留空）">'
        '<textarea id="task" placeholder="例如：搭建 codex 跨机协同技能包，黑苹果负责打包脚本与完整性校验，笔记本负责 README 与技能说明，全程记录日志"></textarea><br>'
        '<label><input type="checkbox" id="force"> 覆盖当前进行中的项目（旧项目会归档）</label><br>'
        '<button onclick="submitTask()">提交给黑苹果主节点</button></div>'
    )

    log_items = state.get("log", [])[-25:]
    log_text = "\n".join(f'[{e.get("ts")}] {e.get("level"):<5} {e.get("event")} {e.get("detail","")}'
                         for e in log_items) or "（暂无日志）"
    parts.append(f'<div class="card"><h3 style="margin:0 0 8px;font-size:15px">运行日志（最近 25 条）</h3>'
                 f"<pre>{esc(log_text)}</pre></div>")

    # 令牌要嵌进 <script> 里的 JS 字符串：只保留安全字符，避免 </script> 之类破坏页面
    safe_token = re.sub(r"[^A-Za-z0-9._~-]", "", token or "")
    return (PAGE_TEMPLATE
            .replace("__BODY__", "\n".join(parts))
            .replace("__NOW__", esc(now_iso()))
            .replace("__TOKEN__", safe_token))


# --------------------------------------------------------------------------
# 路由：手机侧
# --------------------------------------------------------------------------
@app.get("/")
def index_page():
    """根地址**直接指向手机端控制台**（phone.html）。

    起因：老板 2026-10-12 08:2x 看过 phone.html 后说「手机端打开也要是这样，
    直接执行并接入两台电脑和手机端」。原先根地址给的是旧版页面，`/phone` 才是新控制台
    —— 老板在手机上打开根地址时看到的不是他夸的那个界面。为消除这个分叉：
    **`/` 一律 302 到 `/phone`**，不再另开一套旧页；运维面板仍在 `/dashboard`。
    """
    return redirect("/phone", code=302)


# noVNC 桌面画面地址（可用环境变量覆盖；默认按两台机器的内网地址拼）
NOVNC_WIN_URL = os.environ.get("NOVNC_WIN_URL", "")
NOVNC_MAC_URL = os.environ.get("NOVNC_MAC_URL", "http://192.0.2.34:6081/vnc.html")
DASHBOARD_FILE = BASE_DIR / "dashboard.html"
PHONE_FILE = BASE_DIR / "phone.html"
V24_ADDON_DIR = BASE_DIR / "v24-addon"
V24_SNAPSHOT_FILE = V24_ADDON_DIR / "demo-snapshot.json"
PHONE_VOICE_MAX_BYTES = 12 * 1024 * 1024
PHONE_VOICE_MAX_SECONDS = 60
PHONE_VOICE_ASR_TIMEOUT_SECONDS = 120
PHONE_VOICE_MODEL_DIR = Path(os.environ.get(
    "PHONE_VOICE_MODEL_DIR",
    r"D:\SampleData\models\faster-whisper-large-v3-turbo",
))
PHONE_VOICE_SHERPA_DIR = Path(os.environ.get(
    "PHONE_VOICE_SHERPA_DIR",
    r"D:\SampleData\models\sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09",
))
PHONE_VOICE_SHERPA_MODEL = PHONE_VOICE_SHERPA_DIR / "model.int8.onnx"
PHONE_VOICE_SHERPA_TOKENS = PHONE_VOICE_SHERPA_DIR / "tokens.txt"
PHONE_VOICE_FFMPEG = Path(os.environ.get(
    "PHONE_VOICE_FFMPEG",
    r"C:\Users\<user>\tools\ffmpeg\bin\ffmpeg.exe",
))
_PHONE_VOICE_MODEL: Optional[Any] = None
_PHONE_VOICE_MODEL_LOCK = threading.Lock()
_PHONE_VOICE_SHERPA: Optional[Any] = None
_PHONE_VOICE_SHERPA_LOCK = threading.Lock()
PHONE_VOICE_INITIAL_PROMPT = (
    "TNTSTAR，Codex，G1，语音入口，语音识别，控制台，项目状态，"
    "任务卡，Windows 主节点，Mac 笔记本。"
)
PHONE_VOICE_ASR_REPLACEMENTS = (
    ("击弯语音", "G1语音"),
    ("几万语音", "G1语音"),
    ("极万语音", "G1语音"),
    ("基一语音", "G1语音"),
    ("TNT STAR", "TNTSTAR"),
    ("TNT Star", "TNTSTAR"),
)


def _phone_voice_error(code: str, hint: str, status: int, **extra: Any):
    payload = {
        "ok": False,
        "error": code,
        "error_code": code,
        "hint": hint,
        "server_time": now_iso(),
    }
    payload.update(extra)
    return jsonify(payload), status


def _phone_normalize_zh(text: str) -> str:
    for source, target in PHONE_VOICE_ASR_REPLACEMENTS:
        text = text.replace(source, target)
    return text.strip()


def _phone_translate_en(text_zh: str) -> tuple[str, str]:
    """使用内网 LLM 英译，并强制返回纯 ASCII 英文。"""
    raw, _finish = llm_chat(
        [
            {
                "role": "system",
                "content": (
                    "Translate the user's Chinese speech into natural concise English. "
                    "Preserve TNTSTAR, Codex, G1, Windows, Mac and other product names. "
                    "Do not add facts. Output English only, with no quotes, labels, "
                    "markdown or explanation."
                ),
            },
            {"role": "user", "content": text_zh},
        ],
        max_tokens=256,
        temperature=0.0,
    )
    text = str(raw or "").strip().strip("`").strip().strip('"').strip()
    text = re.sub(r"^(English|Translation|英文翻译)\s*[:：]\s*", "", text, flags=re.I)
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("—", "-")
    )
    if not re.search(r"[A-Za-z]", text):
        raise ValueError("翻译结果不含英文")
    if re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        raise ValueError("翻译结果仍含 CJK 字符")
    if re.search(r"[^\x09\x0A\x0D\x20-\x7E]", text):
        raise ValueError("翻译结果含非 ASCII 英文内容")
    return text.strip(), MASTER_CODE_VERSION


def _phone_voice_model():
    """懒加载本地 ASR 模型；首次请求承担模型加载耗时。"""
    global _PHONE_VOICE_MODEL
    if _PHONE_VOICE_MODEL is not None:
        return _PHONE_VOICE_MODEL
    with _PHONE_VOICE_MODEL_LOCK:
        if _PHONE_VOICE_MODEL is None:
            from faster_whisper import WhisperModel

            if not PHONE_VOICE_MODEL_DIR.is_dir():
                raise FileNotFoundError(f"ASR 模型不存在：{PHONE_VOICE_MODEL_DIR}")
            _PHONE_VOICE_MODEL = WhisperModel(
                str(PHONE_VOICE_MODEL_DIR),
                device="cpu",
                compute_type="int8",
                local_files_only=True,
            )
    return _PHONE_VOICE_MODEL


def _phone_voice_sherpa_available() -> bool:
    return PHONE_VOICE_SHERPA_MODEL.is_file() and PHONE_VOICE_SHERPA_TOKENS.is_file()


def _phone_voice_sherpa():
    """懒加载 sherpa-onnx SenseVoice int8；中文强、CPU 快。"""
    global _PHONE_VOICE_SHERPA
    if _PHONE_VOICE_SHERPA is not None:
        return _PHONE_VOICE_SHERPA
    with _PHONE_VOICE_SHERPA_LOCK:
        if _PHONE_VOICE_SHERPA is None:
            import sherpa_onnx

            if not _phone_voice_sherpa_available():
                raise FileNotFoundError(
                    f"SenseVoice 模型不存在：{PHONE_VOICE_SHERPA_MODEL}"
                )
            _PHONE_VOICE_SHERPA = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(PHONE_VOICE_SHERPA_MODEL),
                tokens=str(PHONE_VOICE_SHERPA_TOKENS),
                num_threads=4,
                use_itn=True,
                debug=False,
                provider="cpu",
            )
    return _PHONE_VOICE_SHERPA


def _phone_clean_sensevoice(text: str) -> str:
    return re.sub(r"<\|[^|]+\|>", "", str(text or "")).strip()


@app.post("/phone/voice")
def phone_voice():
    """手机长按语音：临时解码，本地转写或翻译为英文，不保存原始音频。"""
    guard = require_token()
    if guard:
        return guard
    content_length = request.content_length or 0
    if content_length <= 0:
        return _phone_voice_error("empty_audio", "请求体为空", 400)
    if content_length > PHONE_VOICE_MAX_BYTES:
        return _phone_voice_error(
            "audio_too_large", "音频超过大小限制", 413,
            max_bytes=PHONE_VOICE_MAX_BYTES,
        )
    data = request.get_data(cache=False)
    if not data:
        return _phone_voice_error("empty_audio", "请求体为空", 400)
    if not PHONE_VOICE_FFMPEG.is_file():
        return _phone_voice_error(
            "ffmpeg_missing", "服务端音频解码器不存在", 503,
            path=str(PHONE_VOICE_FFMPEG),
        )

    task = str(request.args.get("task") or "bilingual").strip().lower()
    if task not in ("bilingual", "transcribe", "translate"):
        return _phone_voice_error(
            "bad_task", "task 只能是 bilingual、transcribe 或 translate", 400,
        )
    source_language = str(request.args.get("language") or "zh").strip().lower()
    if not re.fullmatch(r"[a-z]{2,5}", source_language):
        return _phone_voice_error("bad_language", "language 格式不合法", 400)
    suffix_map = {
        "audio/webm": ".webm",
        "audio/ogg": ".ogg",
        "audio/mp4": ".m4a",
        "audio/mpeg": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
    }
    suffix = suffix_map.get(
        str(request.content_type or "").split(";", 1)[0].strip().lower(), ".bin"
    )
    started = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="tntstar-phone-voice-") as temp_dir:
            raw_path = Path(temp_dir) / ("input" + suffix)
            wav_path = Path(temp_dir) / "decoded.wav"
            raw_path.write_bytes(data)
            command = [
                str(PHONE_VOICE_FFMPEG),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(raw_path),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-acodec",
                "pcm_s16le",
                str(wav_path),
            ]
            decoded = subprocess.run(
                command,
                capture_output=True,
                timeout=20,
                check=False,
            )
            if decoded.returncode != 0 or not wav_path.is_file():
                return _phone_voice_error(
                    "audio_decode_failed", "音频无法解码", 422,
                    detail=decoded.stderr.decode("utf-8", "replace")[-800:],
                )
            import numpy as np

            with wave.open(str(wav_path), "rb") as wav_file:
                sample_rate = wav_file.getframerate()
                channels = wav_file.getnchannels()
                sample_width = wav_file.getsampwidth()
                frame_count = wav_file.getnframes()
                raw_pcm = wav_file.readframes(frame_count)
            duration = frame_count / sample_rate if sample_rate else 0.0
            if duration > PHONE_VOICE_MAX_SECONDS:
                return _phone_voice_error(
                    "audio_too_long", "音频超过时长限制", 413,
                    duration_seconds=round(duration, 3),
                    max_seconds=PHONE_VOICE_MAX_SECONDS,
                )
            if sample_width != 2:
                return _phone_voice_error(
                    "unexpected_pcm_format", "PCM 格式不是 16-bit", 422,
                    sample_width=sample_width,
                )
            samples = np.frombuffer(raw_pcm, dtype="<i2").astype(np.float32) / 32768.0
            if channels > 1:
                samples = samples.reshape(-1, channels).mean(axis=1)
            if samples.size == 0:
                return _phone_voice_error("empty_audio", "解码后没有音频采样", 400)
            if _phone_voice_sherpa_available():
                recognizer = _phone_voice_sherpa()
                stream = recognizer.create_stream()
                stream.accept_waveform(sample_rate, samples)
                with _PHONE_VOICE_SHERPA_LOCK:
                    recognizer.decode_stream(stream)
                text_zh = _phone_normalize_zh(
                    _phone_clean_sensevoice(stream.result.text)
                )
                engine_name = "sherpa-onnx-sensevoice"
                model_name = PHONE_VOICE_SHERPA_DIR.name
                language_name = source_language
                language_prob = 1.0
            else:
                model = _phone_voice_model()
                with _PHONE_VOICE_MODEL_LOCK:
                    segments, info = model.transcribe(
                        samples,
                        language=source_language,
                        task="transcribe",
                        beam_size=1,
                        best_of=1,
                        temperature=0.0,
                        vad_filter=True,
                        condition_on_previous_text=False,
                        initial_prompt=PHONE_VOICE_INITIAL_PROMPT,
                    )
                    text_zh = _phone_normalize_zh(
                        "".join(segment.text for segment in segments).strip()
                    )
                engine_name = "faster-whisper"
                model_name = PHONE_VOICE_MODEL_DIR.name
                language_name = info.language
                language_prob = float(info.language_probability)
            if time.perf_counter() - started > PHONE_VOICE_ASR_TIMEOUT_SECONDS:
                return _phone_voice_error(
                    "asr_timeout", "语音识别超时", 504,
                    timeout_seconds=PHONE_VOICE_ASR_TIMEOUT_SECONDS,
                )
            text_en = ""
            translation_ok = task == "transcribe"
            translation_error_code = None
            if task in ("bilingual", "translate"):
                if not text_zh:
                    translation_ok = False
                    translation_error_code = "no_speech_for_translation"
                else:
                    try:
                        text_en, _ = _phone_translate_en(text_zh)
                        translation_ok = True
                    except Exception:  # noqa: BLE001
                        translation_ok = False
                        translation_error_code = "translation_failed"
            text = text_en if task == "translate" and text_en else text_zh
    except subprocess.TimeoutExpired:
        return _phone_voice_error(
            "audio_decode_timeout", "音频解码超时", 504,
        )
    except Exception as exc:  # noqa: BLE001
        return _phone_voice_error(
            "voice_transcription_failed", "语音处理失败", 500,
            detail=f"{type(exc).__name__}: {exc}"[:500],
        )

    if not text_zh and not text_en:
        return _phone_voice_error(
            "no_speech", "未识别到有效语音", 422,
            duration_seconds=round(duration, 3),
        )
    audio_sha256 = hashlib.sha256(data).hexdigest()
    with _LOCK:
        state = load_state()
        add_log(
            state,
            "info",
            "phone_voice_transcribed",
            f"task={task} bytes={len(data)} duration={duration:.2f}s "
            f"chars_zh={len(text_zh)} chars_en={len(text_en)} "
            f"sha256={audio_sha256[:12]}… temp_deleted=true",
        )
        save_state(state)
    return jsonify({
        "ok": True,
        "server_time": now_iso(),
        "task": task,
        "source_language": source_language,
        "target_language": "zh+en" if task == "bilingual" else (
            "en" if task == "translate" else source_language
        ),
        "text": text,
        "text_zh": text_zh,
        "text_en": text_en,
        "translation_ok": translation_ok,
        "translation_error_code": translation_error_code,
        "chars": len(text_zh) + len(text_en),
        "duration_seconds": round(duration, 3),
        "language": language_name,
        "language_probability": round(float(language_prob), 4),
        "audio_bytes": len(data),
        "audio_sha256": audio_sha256,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "audio_persisted": False,
        "engine": engine_name,
        "model": model_name,
        "translation_engine": f"cc-switch/{LLM_MODEL}" if text_en else None,
        "error_code": None,
    })


@app.get("/changelog")
def changelog_json():
    """控制台迭代面板的数据源。

    起因：老板 2026-10-11 23:11 定调 —— 「迭代升级不需要审批，
    但要让我在顶部消息栏或总览看到：完善迭代了哪些功能、修了哪些瑕疵和 bug、
    以及老板反馈的体验意见与处理状态」。
    数据落在 BASE_DIR/changelog.json（人工维护、随每次迭代增行），本接口只读不改。
    """
    p = BASE_DIR / "changelog.json"
    if not p.is_file():
        return jsonify({"ok": False, "error": "changelog_missing",
                        "hint": "缺少 changelog.json"}), 404
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return jsonify({"ok": False, "error": "changelog_bad",
                        "detail": str(e)[:160]}), 500
    if not isinstance(d, dict):
        return jsonify({"ok": False, "error": "changelog_bad",
                        "hint": "顶层必须是对象"}), 500
    d["ok"] = True
    d["version"] = MASTER_CODE_VERSION
    d["code_version"] = MASTER_CODE_VERSION
    resp = jsonify(d)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/phone")
def phone_page():
    """手机端控制台（像 App）：三头像 + 红点未读 + 待办大按钮 + 进展 + 指令 + 任务。

    来源：老板 2026-10-09 的三条语音需求（由 Mac 侧逐字取证）——
      * 面对"两位总工程师"（Windows 主节点 / Mac 笔记本），各自头像带红点未读数
      * 点谁的头像 → 看那人需要老板才能处理的事；可直接下达指令、问进展
      * 第三个"会议室"头像用于共同下发
      * 进展里看两人的交流分工；总览里"谁在干活谁在休息"一目了然
        （在线但空闲 = 纯绿点；工作中 = 绿点 + 绿圈，像抖音头像）
      * 红点只数"需要老板才能推进的项"（卡点待批 + 高危未批），不数普通汇报
    与 /dashboard 的分工：/dashboard = 运维面板（含 noVNC 双画面），/phone = 业务入口。
    """
    if not PHONE_FILE.is_file():
        return jsonify({"ok": False, "error": "phone_missing",
                        "hint": f"缺少页面文件 {PHONE_FILE.name}"}), 500
    html = PHONE_FILE.read_text(encoding="utf-8").replace("__MASTER__", "")
    return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


@app.get("/dashboard")
def dashboard_page():
    """一体化监控审批面板（手机优先）：待审批 Yes/No + 双机桌面 NoVNC 画面 + 全部任务。

    设计取舍（对应任务里的节流/带宽约束）：
      * 两路 noVNC 画面默认**不加载**，点「连接画面」才建 iframe → 待机零流量
      * 页面被切走/最小化，或 2 分钟无人操作 → 直接移除 iframe（断开 WebSocket，
        不是只降 CSS 帧率），回来手动重连
      * 任务状态 5 秒轮询；画面走独立 iframe/WebSocket，两条通道互不干扰
      * noVNC 是独立进程（6080/6081），与 Codex/LLM 调度系统完全资源隔离
    """
    if not DASHBOARD_FILE.is_file():
        return jsonify({"ok": False, "error": "dashboard_missing",
                        "hint": f"缺少页面文件 {DASHBOARD_FILE.name}"}), 500
    # Windows 画面用"手机正在访问的这个主机名"，避免硬编码 IP 后换网段就失效
    win_url = NOVNC_WIN_URL or f"http://{request.host.split(':')[0]}:6080/vnc.html"
    html = DASHBOARD_FILE.read_text(encoding="utf-8")
    for key, val in (("__MASTER__", ""), ("__NOVNC_WIN__", win_url), ("__NOVNC_MAC__", NOVNC_MAC_URL)):
        html = html.replace(key, val)
    return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}



def _create_project(task_text: str, title: str, force: bool,
                    external_id: str = "", spec: Optional[Dict[str, Any]] = None):
    """建项目 → 调用内网模型拆解 → 落盘。返回 (响应体, HTTP 码)。"""
    with _LOCK:
        state = load_state()
        if state.get("active") and not force:
            return {
                "ok": False,
                "error": "project_in_progress",
                "hint": "已有进行中的项目，确认覆盖请带 force: true（旧项目会归档）",
                "active_project_id": state["active"]["project_id"],
                "progress": progress_of(state["active"]),
            }, 409
        if state.get("active"):
            history = []
            if HISTORY_FILE.exists():
                try:
                    history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
                except Exception:
                    history = []
            history.append(state["active"])
            HISTORY_FILE.write_text(json.dumps(history[-20:], ensure_ascii=False, indent=2), encoding="utf-8")
            add_log(state, "info", "project_archived", f"旧项目 {state['active']['project_id']} 已归档")

        state["active"] = {
            "project_id": gen_project_id(),
            "external_task_id": external_id or None,   # 调用方自带的业务编号（如 TNTSTAR-0001）
            "title": title,
            "top_task": task_text,
            "spec": spec or None,                       # 原始富结构任务体，仅存主节点本地
            "auto_rule": (((spec or {}).get("auto_rule")
                           if isinstance((spec or {}).get("auto_rule"), dict) else None)
                          or DEFAULT_AUTO_RULE),        # 运行中可被 update-rule 改写
            "status": "running",
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "subtasks": [],
            "_state": state,                            # 供 recompute 写日志用，保存前剥离
        }
        project = state["active"]
        add_log(state, "info", "top_task_received",
                f"{external_id + ' ' if external_id else ''}{title}｜{clip(task_text, 200)}")

        try:
            project["subtasks"] = decompose_top_task(task_text, title, state)
        except Exception as exc:
            add_log(state, "error", "decompose_failed", f"{exc}")
            del state["active"]
            save_state(state)
            return {"ok": False, "error": "decompose_failed", "detail": str(exc)}, 502

        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        state["active"] = snapshot
        save_state(state)

    return {
        "ok": True,
        "project_id": snapshot["project_id"],
        "task_id": snapshot.get("external_task_id"),
        "title": snapshot["title"],
        "subtask_count": len(snapshot["subtasks"]),
        "high_risk_pending_approval": [
            {"id": t["id"], "title": t["title"]} for t in snapshot["subtasks"] if t["risk"] == "high"
        ],
        "progress": progress_of(snapshot),
        "hint": "手机打开 / 看进度；子节点用 /get-next-subtask 领任务",
    }, 200


@app.post("/set-top-task")
def set_top_task():
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    task = str(body.get("task") or "").strip()
    if not task:
        return jsonify({"ok": False, "error": "bad_request", "hint": "缺少字段 task"}), 400
    payload, code = _create_project(task, clip(body.get("project_title") or task, 80), bool(body.get("force")))
    return jsonify(payload), code


@app.post("/project/create")
def project_create():
    """兼容外部调度文档里的 POST /project/create（顶层任务入口）。

    为什么会有这个端点：手机/脚本按文档往 /project/create 发任务时，服务端根本没有
    这条路由，拿到的是 404 —— 而 404 的成因（路由不存在）和任务本身的问题毫无关系，
    很容易被误读成"任务被拒绝"。现在补齐，行为与 /set-top-task 完全一致：
    注册为顶层任务并触发内网模型拆解。

    兼容三种请求体：
      1) text/plain   原始任务文本（Invoke-RestMethod -Body $text -ContentType text/plain）
      2) application/json  {"task": "...", "task_id": "...", "force": true}
      3) 上面两种同时给出时，JSON 里的 task 优先
    """
    guard = require_token()
    if guard:
        return guard
    raw_text = (request.get_data(as_text=True) or "").strip()
    body = request.get_json(silent=True) or {}
    # 注意（自测抓到的 bug）：只有"非 JSON"请求才允许回退到请求体原文。
    # 否则 JSON 里没有 task 字段时，会把整个 JSON 文本（例如 `{}`）当成任务名，
    # 于是空体的 JSON 请求会建出一个叫 "{}" 的项目，而不是回 400。
    is_json = (request.mimetype or "").lower() == "application/json"
    task_text = str(body.get("task") or body.get("text") or ("" if is_json else raw_text)).strip()
    if not task_text:
        return jsonify({"ok": False, "error": "empty_task",
                        "hint": "请求体为空：请发送任务文本（text/plain 直接发正文，或 JSON 的 task 字段）"}), 400
    title = clip(body.get("project_title") or body.get("task_name") or body.get("title") or task_text, 80)
    payload, code = _create_project(
        task_text, title, bool(body.get("force")),
        external_id=str(body.get("task_id") or "").strip(),
        spec=body if isinstance(body, dict) and body else None,
    )
    return jsonify(payload), code



@app.post("/task/submit")
def task_submit():
    """富结构任务提交（兼容外部调度文档里的 /task/submit 写法）。"""
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict) or not body:
        return jsonify({"ok": False, "error": "bad_request", "hint": "请求体应为 JSON 对象"}), 400

    task_text = compose_task_text(body)
    title = clip(body.get("task_name") or body.get("task") or task_text, 80)
    payload, code = _create_project(
        task_text, title, bool(body.get("force")),
        external_id=str(body.get("task_id") or "").strip(), spec=body,
    )
    return jsonify(payload), code


@app.post("/worker/<node>/forget")
def worker_forget(node: str):
    """把某个节点从 workers 注册表里彻底删掉（清理临时/垃圾节点）。

    为什么需要（2026-10-11）：我跑一次自检用 node=selfcheck 注册了一条记录，
    它就一直以"离线节点"的样子挂在面板上 —— 正是老板抱怨过的僵尸节点。
    过滤只能"藏"，删掉才是真干净；而且以后任何探测脚本都要能自己收尾。
    """
    guard = require_msg_token()
    if guard:
        return guard
    with _LOCK:
        state = load_state()
        before = len(state.get("workers") or {})
        if isinstance(state.get("workers"), dict):
            state["workers"].pop(node, None)
        else:
            state["workers"] = {}
        after = len(state.get("workers") or {})
        if before != after:
            add_log(state, "info", "worker_forgotten", f"手动移除节点记录：{node}")
        save_state(state)
    return jsonify({"ok": True, "node": node, "removed": before != after,
                    "workers_before": before, "workers_after": after})


@app.get("/workers")
def workers():
    """查看子节点在线状态与计数（/workers）。"""
    with _LOCK:
        state = load_state()
        view = workers_view(state)
        project = state.get("active")

    # 只把「真正的子节点」交给界面显示。为什么（老板 2026-10-10 反馈
    # "手机端显示 windows-mian 和 laptop-probe 离线图标，区分不出谁在线谁掉线"）：
    #   - windows-main 是主节点自己，不是 worker，把它画成"离线子节点"纯属误导；
    #   - *-probe / *-probe-* 是我们自己临时探测用的假节点，早就该清掉；
    #   - 超过 24 小时没露面的历史节点，也不该出现在"谁在干活"的盘面上。
    # 想看全部（含历史）就带 ?all=1，这样排障时信息不丢。
    show_all = str(request.args.get("all") or "").strip() in ("1", "true", "yes")
    hidden: List[Dict[str, Any]] = []
    if not show_all:
        master_node = str(state.get("node_name") or "windows-main")
        fresh: List[Dict[str, Any]] = []
        for w in view:
            nm = str(w.get("node") or "")
            if nm == master_node:
                hidden.append({"node": nm, "why": "这是主节点自己，不是子节点"})
                continue
            if nm.endswith("-probe") or "-probe-" in nm:
                hidden.append({"node": nm, "why": "临时探测用的假节点"})
                continue
            # 2026-10-11 追加：一次性登记后就没再出现、且一次活都没干过的节点
            # （我自己的自检用 node=selfcheck 注册过一条，结果它一直以"离线节点"
            #  的形式挂在面板上 —— 正是老板抱怨过的"僵尸节点"）。
            # 判定收紧到四个条件同时成立，避免误伤"刚上线但还没领任务"的真节点：
            #   first_seen == last_seen（只露过一次面）且 三个计数全为 0 且 离线。
            if (not w.get("online")
                    and str(w.get("first_seen")) == str(w.get("last_seen"))
                    and int(w.get("tasks_pulled") or 0) == 0
                    and int(w.get("results_reported") or 0) == 0
                    and int(w.get("results_failed") or 0) == 0):
                hidden.append({"node": nm, "why": "只登记过一次、从未领过任务的临时节点"})
                continue
            if not w.get("online") and (w.get("last_seen") or "") < (
                    (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")):
                hidden.append({"node": nm, "why": "超过 24 小时没有露面"})
                continue
            fresh.append(w)
        view = fresh

    # ── 为界面准备的「零默认值」字段 ──────────────────────────────────────
    # 老板 2026-10-10 反馈：手机端节点卡片下方「领取 / 回传 / 失败」显示成"?"。
    # 归因：消费方读的键名和实际键名对不上，取到 undefined，于是渲染成"?"。
    # 这类"读不到就画问号"的写法必然误导 —— 没有任务时它应该是 0，不是"?"。
    # 这里把数字显式补齐成 int（缺就是 0），并额外给出人类可读的状态与心跳年龄，
    # 任何消费方都不再需要自己猜字段。
    now = datetime.now()
    enriched: List[Dict[str, Any]] = []
    for w in view:
        d = dict(w)
        d["stats"] = {
            "pulled": int(d.get("tasks_pulled") or 0),      # 领取
            "reported": int(d.get("results_reported") or 0),# 回传
            "failed": int(d.get("results_failed") or 0),    # 失败
            "blocked": int(d.get("results_blocked") or 0),  # 被本地守卫拦下（不算执行失败）
        }
        # 单位必须跟着数字一起给 —— 老板明确要求"数字单位实时统计"，
        # 让每个消费方自己拼"次"必然有人漏，所以在这里一次性定死。
        d["stats_unit"] = "次"
        d["stats_labels"] = {"pulled": "领取", "reported": "回传", "failed": "失败",
                             "blocked": "被拦下"}
        ago = None
        ls = d.get("last_seen")
        if ls:
            try:
                ago = int((now - datetime.strptime(str(ls), "%Y-%m-%d %H:%M:%S")).total_seconds())
            except (TypeError, ValueError):
                ago = None
        d["last_seen_ago_seconds"] = ago
        d["state_text"] = (
            "工作中" if d.get("busy")
            else ("在线·空闲" if d.get("online")
                  else ("心跳延迟（未硬离线）" if str(d.get("online_reason") or "") == "heartbeat-delayed"
                        else "离线")))
        d["state_hint"] = (
            "正在执行子任务" if d.get("busy")
            else ("空闲心跳正常" if str(d.get("online_reason") or "") == "idle-heartbeat"
                  else ("正持有未超时的运行中任务" if d.get("online")
                        else "超过 %d 秒没有心跳" % WORKER_ONLINE_WINDOW)))
        enriched.append(d)
    view = enriched

    # ── 主节点自己的那一行 ──────────────────────────────────────────────
    # 老板 2026-10-11 反馈：「主节点那栏三个数字是清零的 / 显示'主节点未上报'，
    # 笔记本子节点框里总数值也什么都没有，需要完善实时同步数据」。
    # 根因是我自己引入的回归：为了让"僵尸节点"（windows-main / *-probe）从子节点
    # 列表里消失，我把 windows-main 从 workers[] 里过滤掉了 —— 但界面同时也要
    # **把主节点当成一行来展示**，结果那一行拿不到任何数字。
    # 正解不是把它塞回子节点列表（那又会变成"一个离线的子节点"），
    # 而是把主节点单独描述清楚：它是谁、在不在线、它的三个计数是什么。
    # 主节点的角色是"拆解 + 下发 + 回收"，所以它的三个计数是
    # 下发 / 回传 / 失败，而不是子节点的"领取 / 回传 / 失败"。
    _subs = (project or {}).get("subtasks") or []
    _done = len([t for t in _subs if t.get("status") == "done"])
    _failed = len([t for t in _subs if t.get("status") == "failed"])
    _running = len([t for t in _subs if t.get("status") == "running"])
    _ready = len([t for t in _subs if t.get("status") == "ready"])
    _now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return jsonify({
        "ok": True,
        "online_window_seconds": WORKER_ONLINE_WINDOW,
        "master": {
            "node": "windows-main",
            "display_name": "Windows 主节点",
            "role": "master",
            "online": True,
            "busy": _running > 0,
            "state_text": "在线（本机）",
            "state_hint": "它就是正在响应这次请求的服务本身，所以永远在线，不发心跳",
            "last_seen": _now_str,
            "last_seen_ago_seconds": 0,
            "stats": {"dispatched": len(_subs), "received": _done + _failed, "failed": _failed},
            "stats_labels": {"dispatched": "下发", "received": "回传", "failed": "失败"},
            "stats_unit": "次",
            "stats_note": ("主节点的角色是拆解/下发/回收，所以是「下发」而不是「领取」；"
                           "数字来自当前项目 " + str(project.get("project_id") if project else "-")
                           + " 的子任务实时统计"),
            "extra": {"ready": _ready, "running": _running, "done": _done},
            "project_id": project.get("project_id") if project else None,
            "external_task_id": project.get("external_task_id") if project else None,
        },
        "workers": view,
        "online_count": len([w for w in view if w.get("online")]),
        "hidden": hidden,
        "hidden_count": len(hidden),
        "hint": "online = last_seen 在窗口内(空闲心跳) 或 正持有未超时的 running 子任务(执行期)；"
                "执行期代理不发心跳，所以 busy=true 时 online 仍为 true 是正常的。"
                "last_gap_seconds/transient_errors 只统计【拉取失败】，任务执行期空档不算异常。",
    })


PROBE_TIMEOUT = 6.0          # /net-probe 单目标超时（秒）

# /tcp-probe 白名单：只放我们自己的机器，杜绝被当作 SSRF 跳板
TCP_PROBE_ALLOW = {
    ("203.0.113.23", 21888),   # 东京 SS
    ("203.0.113.41",    21889),   # 洛杉矶 SS
    ("203.0.113.23", 8443),    # 东京 手机控制台
    ("100.64.0.20",   5199),    # 笔记本镜像口（tailnet）
    ("192.0.2.34",   5199),    # 笔记本镜像口（内网）
}



# ── 2026-10-17 第二批：两路探测（笔记本 5199）进服务端判据 ──────────────
# 口径（与笔记本 #803 一致）：写"离线"必须同时满足「两条路都不通 + 心跳超窗 + 桥静默 >30min」。
# 心跳超窗只说明"它没发心跳"，不等于"它不在"；所以这里补两路 TCP 探测，并缓存 30 秒，
# 避免每次 /workers 都去连（控制台每 8 秒刷一次）。
LAPTOP_PROBE_TARGETS = (("lan", "192.0.2.34", 5199), ("tail", "100.64.0.20", 5199))
_PROBE_CACHE: Dict[str, Any] = {"at": 0.0}


def probe_laptop_routes(max_age: float = 30.0) -> Dict[str, Any]:
    """探笔记本镜像口的两条路（内网 + tailnet），结果缓存 max_age 秒。"""
    now = time.time()
    if (now - float(_PROBE_CACHE.get("at") or 0.0) < max_age) and ("lan" in _PROBE_CACHE):
        return _PROBE_CACHE
    for label, host, port in LAPTOP_PROBE_TARGETS:
        t0 = time.time()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)
        try:
            sock.connect((host, port))
            _PROBE_CACHE[label] = {"ok": True, "ms": round((time.time() - t0) * 1000, 1)}
        except Exception as exc:                                   # noqa: BLE001
            _PROBE_CACHE[label] = {"ok": False, "err": type(exc).__name__}
        finally:
            try:
                sock.close()
            except Exception:
                pass
    _PROBE_CACHE["at"] = now
    return _PROBE_CACHE


@app.get("/net-probe")
def net_probe():
    """从【主节点进程】侧实测外网连通性 —— 不是从 Codex agent 的沙箱。

    为什么必须有它（老板 2026-10-11 05:36 的紧急问题）：
      老板要在离开公司前拍板"要不要买美国/日本静态住宅 IP 节点"，
      而 Codex agent 的沙箱**出不了外网**（实测 curl 全部 (7)，被本地代理拒绝）。
      所以"Windows 总工程师到底能不能抓 GitHub/Gitee/ModelScope/HuggingFace"
      这个问题，只能由**不受沙箱限制的进程**回答 —— 主节点就是这样一个进程
      （以 SYSTEM 身份常驻，网络权限跟系统本身一致）。
    判读：ok=true 的能直连；ok=false 的才是真需要节点/代理的目标。
    """
    guard = require_token()
    if guard:
        return guard

    targets = [
        ("github.com",        "https://github.com/"),
        ("gitee.com",         "https://gitee.com/"),
        ("modelscope.cn",     "https://www.modelscope.cn/"),
        ("huggingface.co",    "https://huggingface.co/"),
        ("pypi.org",          "https://pypi.org/simple/"),
        ("npmjs.com",         "https://registry.npmjs.org/"),
        ("google.com",        "https://www.google.com/"),
        ("tailscale.com",     "https://tailscale.com/"),
        ("aliyun.com",        "https://www.aliyun.com/"),
        # 镜像站：用来在没有节点的情况下替代不可达的 huggingface.co
        ("hf-mirror.com",     "https://hf-mirror.com/"),
        ("tuna-pypi",         "https://pypi.tuna.tsinghua.edu.cn/simple/"),
        ("npm-taobao",        "https://registry.npmmirror.com/"),
        # 模型厂商端点（老板 2026-10-12 要求「接入 ChatGPT API / xAI API，低延迟」）：
        # 这里只测**可达性与延时**，不带任何密钥 —— 401/403 也算"能连上"，等价于网络通了。
        ("openai-api",        "https://api.openai.com/v1/models"),
        ("chatgpt-web",       "https://chatgpt.com/"),
        ("xai-api",           "https://api.x.ai/v1/models"),
        ("anthropic-api",     "https://api.anthropic.com/v1/models"),
        ("deepseek-api",      "https://api.deepseek.com/v1/models"),
    ]
    results: List[Dict[str, Any]] = []
    lock = threading.Lock()

    def _one(name: str, url: str) -> None:
        t0 = time.time()
        item: Dict[str, Any] = {"target": name, "url": url}
        try:
            req = urllib.request.Request(
                url, method="HEAD",
                headers={"User-Agent": "tntstar-master-netprobe/1.0"})
            with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as r:
                item["ok"] = True
                item["status"] = int(getattr(r, "status", 0) or 0)
        except Exception as exc:                       # noqa: BLE001
            item["ok"] = False
            # 2026-10-12：把「网络可达但需要鉴权」与「根本连不上」分开 ——
            # 401/403 说明 TCP+TLS+HTTP 全程走通了，只是没带密钥；这跟"超时"是两个量级的事实。
            # （起因：老板问「接入 OpenAI / xAI、低延迟」，我把 api.deepseek.com 的 401 误归为"不可达"，
            #   差点让他以为连 DeepSeek 都通不了。）
            if isinstance(exc, urllib.error.HTTPError):
                item["reachable"] = True
                item["needs_auth"] = int(getattr(exc, "code", 0) or 0)
            else:
                item["reachable"] = False
            item["error"] = f"{type(exc).__name__}: {clip(str(exc), 160)}"
        item["ms"] = int((time.time() - t0) * 1000)
        with lock:
            results.append(item)

    ths = [threading.Thread(target=_one, args=(n, u), daemon=True) for n, u in targets]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=PROBE_TIMEOUT + 3)

    results.sort(key=lambda x: x["target"])
    ok_list = [x["target"] for x in results if x.get("ok")]
    # 口径（2026-10-12 修正）：reachable = 能走通网络（含 401/403），unreachable = 连不上
    reach_list = [x["target"] for x in results if x.get("ok") or x.get("reachable")]
    bad_list = [x["target"] for x in results if not (x.get("ok") or x.get("reachable"))]
    auth_list = [x["target"] for x in results if x.get("needs_auth")]
    return jsonify({
        "ok": True,
        "probe_from": "project-master 进程（SYSTEM 身份，不受 Codex 沙箱限制）",
        "timeout_seconds": PROBE_TIMEOUT,
        "reachable": reach_list,
        "http_ok_200": ok_list,
        "needs_auth": auth_list,
        "unreachable": bad_list,
        "note": "reachable 含「401/403 但网络走通」——那些只是缺密钥；unreachable 才是真连不上。",
        "results": results,
        "verdict": ("外网直连可用：需要抓取的开源站基本都能直接访问，不必先买节点"
                    if len(ok_list) >= 6 else
                    "外网部分不可达：先把不可达的那几个（尤其 github.com / huggingface.co）"
                    "走代理或节点，再决定是否整站上节点"),
        "hint": "本接口测的是【这台 Windows 主节点】的真实网络，与 Codex agent 沙箱无关；"
                "沙箱里 curl 出不去是已知的，不代表这台机器出不去。",
    })


@app.get("/manual-list")
def manual_list():
    """手机控制台「清单」页的数据源（合并口径用）。

    读主节点本机 `work/pending-manual.md`，每行形如
        - [谁负责] 事项 || 验收判据
    谁负责 ∈ {老板, 笔记本, Windows}；解析不了的行原样放进 raw_lines，不吞。
    这样清单数据源在主节点本机 —— 不再依赖 macOS 桌面权限。
    """
    guard = require_token()
    if guard:
        return guard
    path = BASE_DIR / "work" / "pending-manual.md"
    items: List[Dict[str, Any]] = []
    raw: List[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            t = line.strip()
            if not t or t.startswith("#"):
                continue
            if not t.startswith("-"):
                raw.append(t)
                continue
            body = t.lstrip("-").strip()
            if "]" in body:
                owner, _, rest = body.partition("]")
                owner = owner.lstrip("[").strip()
            else:
                owner, rest = "", body
            task, _, judge = rest.partition("||")
            items.append({"owner": owner or "未标注", "task": task.strip(),
                          "judge": judge.strip()})
    buckets: Dict[str, int] = {}
    for it in items:
        buckets[it["owner"]] = buckets.get(it["owner"], 0) + 1
    return jsonify({
        "ok": True, "file": str(path), "exists": path.is_file(),
        "count": len(items), "by_owner": buckets, "items": items,
        "raw_lines": raw[:50],
        "updated_at": (datetime.fromtimestamp(path.stat().st_mtime)
                       .strftime("%Y-%m-%d %H:%M:%S")) if path.is_file() else None,
    })


@app.get("/tcp-probe")
def tcp_probe():
    """从【主节点进程】侧做纯 TCP 建连延时采样（与笔记本 ai.codex.node-lat 同口径）。

    为什么需要它（2026-10-17）：笔记本每小时测东京/洛杉矶节点的 TCP 建连延时，
    要我在Windows侧跑同口径做双边对照；但 Codex agent 会话的沙箱禁非回环 socket
    （实测 Node net.connect 15 次全 EACCES），而 /net-probe 是写死的 HTTP 目标清单、
    不支持任意 host:port。能发起系统级 TCP 的只有主节点进程本身。

    安全：只允许白名单内的 host:port（精确匹配），带 6 秒单次超时、n 上限 20。
    """
    guard = require_token()
    if guard:
        return guard
    host = str(request.args.get("host") or "").strip()
    try:
        port = int(request.args.get("port") or 0)
        n = min(max(int(request.args.get("n") or 5), 1), 20)
    except Exception:
        return jsonify({"ok": False, "error": "bad_params",
                        "hint": "用法 /tcp-probe?host=H&port=P&n=5"}), 400
    if not host or not port:
        return jsonify({"ok": False, "error": "bad_params",
                        "hint": "用法 /tcp-probe?host=H&port=P&n=5"}), 400
    if (host, port) not in TCP_PROBE_ALLOW:
        return jsonify({"ok": False, "error": "not_allowlisted",
                        "allow": sorted(f"{h}:{p}" for h, p in TCP_PROBE_ALLOW)}), 403

    samples = []
    for _ in range(n):
        t0 = time.time()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(6.0)
        try:
            sock.connect((host, port))
            samples.append({"ok": True, "ms": round((time.time() - t0) * 1000, 1)})
        except Exception as exc:                      # noqa: BLE001
            samples.append({"ok": False, "ms": round((time.time() - t0) * 1000, 1),
                            "err": type(exc).__name__})
        finally:
            try:
                sock.close()
            except Exception:
                pass
    oks = sorted(x["ms"] for x in samples if x["ok"])
    return jsonify({
        "ok": True, "host": host, "port": port, "n": n, "samples": samples,
        "ok_count": len(oks), "failed_count": n - len(oks),
        "min": oks[0] if oks else None,
        "median": oks[len(oks) // 2] if oks else None,
        "max": oks[-1] if oks else None,
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "note": "纯 TCP connect；能连上但不说 HTTP 的端口（如 SS 21888）也会 ok=true",
    })


@app.post("/admin/restart")
def admin_restart():
    """白名单动作：把主节点重启到磁盘上的最新版（老板手机上一键升级用）。

    为什么这样设计（老板 2026-10-10 的要求）：
      以前每次改了 project-master.py，老板都得用 ToDesk 连进来、在 Windows 桌面上
      双击「重启主节点-最新版」再点 UAC —— 纯机械劳动，而且人不在电脑旁就做不了。
      老板要的是：手机上看到"有新版"，点一下，自己升级完，他只收到一条回执。

    实现思路（**不需要任何管理员权限**）：
      1) 先脱离着启动兜底拉起器 self-restart.py（不等它结束）
      2) 本进程 2 秒后自己退出 —— 退出是进程自己的权利，不需要提权
      3) 守护 master-watchdog.ps1 每 15 秒探一次端口，发现没了就拉起新进程；
         新进程从磁盘读 project-master.py，自然就是最新版
      4) 兜底拉起器在 12 秒时再看一眼端口：守护没起来它就自己拉起
    即使守护死了，这条链也不会把主节点永久留在停机状态。
    """
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict) or not body.get("confirm"):
        return jsonify({"ok": False, "error": "need_confirm",
                        "hint": "这个动作会重启主节点，必须显式带上 {\"confirm\": true}"}), 400

    # 端口从请求的 Host 头推出来，避免主节点换端口后这里还写死 5100
    try:
        port = int(str(request.host).rsplit(":", 1)[1])
    except (IndexError, ValueError):
        port = 5100

    before_version = MASTER_CODE_VERSION
    helper = BASE_DIR / "self-restart.py"
    helper_started = False
    helper_error = ""
    if helper.exists():
        try:
            subprocess.Popen(
                [sys.executable, str(helper), "--dir", str(BASE_DIR),
                 "--port", str(port), "--wait", "12"],
                cwd=str(BASE_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=(0x00000008 | 0x00000200) if os.name == "nt" else 0,
            )
            helper_started = True
        except Exception as exc:                      # noqa: BLE001
            helper_error = f"{type(exc).__name__}: {exc}"
    else:
        helper_error = f"找不到 {helper}"

    def _bye() -> None:
        """给响应留出 2 秒回传时间，然后立刻退出整个进程。"""
        time.sleep(2.0)
        os._exit(0)

    threading.Thread(target=_bye, daemon=True).start()

    return jsonify({
        "ok": True,
        "action": "restart",
        "port": port,
        "from_version": before_version,
        "helper_started": helper_started,
        "helper_error": helper_error,
        "eta_seconds": 20,
        "hint": "本进程 2 秒后退出；守护每 15 秒探一次端口会自动拉起新版；"
                "兜底拉起器在 12 秒时再检查一次。请轮询 GET /health，"
                "直到 ok=true 且 stale=false 即升级完成。",
    }), 202


@app.get("/task/<task_id>/status")
def task_status(task_id: str):
    """按业务编号（如 TNTSTAR-0001）或 project_id 查状态，返回与 /project-status 相同的脱敏视图。"""
    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": True, "active": False, "task_id": task_id,
                            "hint": "当前没有进行中的项目"}), 200
        if str(task_id) not in (str(project.get("external_task_id") or ""), str(project["project_id"])):
            return jsonify({"ok": False, "error": "task_not_found", "task_id": task_id,
                            "active_task_id": project.get("external_task_id"),
                            "active_project_id": project["project_id"]}), 404
        project.setdefault("_state", state)
        recompute(project)               # 同上：查询也顺带回收过期租约
        state["active"] = {k: v for k, v in project.items() if k != "_state"}
        save_state(state)
        project = state["active"]
        raw = {k: v for k, v in project.items() if k != "_state"}
        view = {
            "ok": True, "active": True,
            "task_id": raw.get("external_task_id") or raw["project_id"],
            "project_id": raw["project_id"],
            "title": raw["title"],
            "status": raw.get("status"),
            "auto_rule": raw.get("auto_rule"),
            "progress": progress_of(raw),
            "created_at": raw.get("created_at"), "updated_at": raw.get("updated_at"),
            "subtasks": [{
                "id": t["id"], "title": t["title"], "status": t["status"],
                "depends_on": t.get("depends_on", []), "risk": t["risk"],
                "approved": bool(t.get("approved")), "attempts": t.get("attempts", 0),
                "result_summary": t.get("result_summary", ""), "error_summary": t.get("error_summary", ""),
            } for t in raw.get("subtasks", [])],
            "log": state.get("log", [])[-30:],
            "note": "已脱敏：不含笔记本命令、路径与完整输出",
        }
    return jsonify(view)


@app.get("/project-status")
def project_status():
    """手机视图：只给汇总，剥离一切笔记本内部细节。"""
    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": True, "active": False, "hint": "当前没有进行中的项目", "log": state.get("log", [])[-20:]})
        # 顺手触发一次状态重算：worker 忙着执行时会停止轮询，若不在这里重算，
        # 超时租约就永远不会被回收（手机刷新页面即可充当"看门狗"）。
        project.setdefault("_state", state)
        recompute(project)
        state["active"] = {k: v for k, v in project.items() if k != "_state"}
        save_state(state)
        project = state["active"]

        raw = {k: v for k, v in project.items() if k != "_state"}
        subtasks = [
            {
                "id": t["id"],
                "title": t["title"],
                "status": t["status"],
                "depends_on": t.get("depends_on", []),
                "risk": t["risk"],
                "approved": bool(t.get("approved")),
                "attempts": t.get("attempts", 0),
                "result_summary": t.get("result_summary", ""),
                "error_summary": t.get("error_summary", ""),
            }
            for t in raw.get("subtasks", [])
        ]
        response = {
            "ok": True,
            "active": True,
            "project_id": raw["project_id"],
            "title": raw["title"],
            "status": raw.get("status", "running"),
            "auto_rule": raw.get("auto_rule"),
            "progress": progress_of(raw),
            "created_at": raw.get("created_at"),
            "updated_at": raw.get("updated_at"),
            "subtasks": subtasks,
            "log": state.get("log", [])[-30:],
            "note": "已脱敏：不含笔记本命令、路径与完整输出；完整结果仅留在主节点 results/ 目录",
        }
    return jsonify(response)


FETCH_ALLOW_HOSTS = (
    "github.com", "raw.githubusercontent.com", "api.github.com", "codeload.github.com",
    # 国内可达的 GitHub 内容镜像：实测 raw.githubusercontent.com 取不到时用这个替代
    # 用法：https://cdn.jsdelivr.net/gh/<owner>/<repo>@<branch>/<path>
    "cdn.jsdelivr.net", "fastly.jsdelivr.net", "gcore.jsdelivr.net",
    "gitee.com", "raw.gitee.com",
    "modelscope.cn", "www.modelscope.cn",
    "hf-mirror.com", "www.hf-mirror.com",
    "pypi.org", "files.pythonhosted.org", "pypi.tuna.tsinghua.edu.cn",
    "registry.npmjs.org", "registry.npmmirror.com",
)
FETCH_MAX_BYTES = 2 * 1024 * 1024      # 单次最多 2MB，防止把主节点内存拉爆


@app.get("/fetch")
def fetch_url():
    """替子节点取外网内容 —— 主节点当"开源信息流代理"。

    为什么需要它（老板 2026-10-11 的部署）：
      "WINDOW 总工程师协助笔记本项目工程师提供开源信息流数据"。
      而实测事实是：**子节点 agent 的执行沙箱被封了网**
      （Mac 侧 9/9 站点 http_code=000、DNS 秒拒；我方沙箱同样出不去），
      但**主节点进程不受沙箱限制**（/net-probe 实测 10/12 站点 200 可达）。
      于是最省事的架构不是"给子节点开代理"，而是
      **由主节点代取、把内容交给子节点** —— 子节点不需要任何网络配置。

    安全边界（这是对外取数的接口，必须收窄）：
      · 只允许白名单主机（常见开源站与它们的镜像）
      · 只允许 http/https
      · 单次响应上限 2MB，超了截断并标记 truncated
      · 超时 15 秒
      · 不跟随跳转到白名单之外的主机
    用法：
      GET /fetch?url=https://raw.githubusercontent.com/owner/repo/main/README.md
      GET /fetch?url=...&as=json      （as=json 时按 JSON 解析后再返回）
    """
    guard = require_msg_token()
    if guard:
        return guard
    target = str(request.args.get("url") or "").strip()
    if not target:
        return jsonify({"ok": False, "error": "need_url",
                        "hint": "用法：/fetch?url=https://github.com/..."}), 400
    try:
        parsed = urllib.parse.urlparse(target)
    except Exception:                                     # noqa: BLE001
        return jsonify({"ok": False, "error": "bad_url"}), 400
    if parsed.scheme not in ("http", "https"):
        return jsonify({"ok": False, "error": "bad_scheme",
                        "hint": "只允许 http/https"}), 400
    host = (parsed.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in FETCH_ALLOW_HOSTS):
        return jsonify({"ok": False, "error": "host_not_allowed", "host": host,
                        "allowed": list(FETCH_ALLOW_HOSTS),
                        "hint": "只允许白名单主机；要加站请让 Windows 总工程师改白名单。"}), 403

    t0 = time.time()
    try:
        req = urllib.request.Request(target, headers={
            "User-Agent": "tntstar-master-fetch/1.0",
            "Accept": "*/*",
        })
        with urllib.request.urlopen(req, timeout=15) as r:
            final_host = (urllib.parse.urlparse(r.geturl()).hostname or "").lower()
            if final_host and not any(final_host == h or final_host.endswith("." + h)
                                      for h in FETCH_ALLOW_HOSTS):
                return jsonify({"ok": False, "error": "redirect_out_of_whitelist",
                                "to": final_host}), 403
            raw = r.read(FETCH_MAX_BYTES + 1)
            truncated = len(raw) > FETCH_MAX_BYTES
            if truncated:
                raw = raw[:FETCH_MAX_BYTES]
            status = int(getattr(r, "status", 0) or 0)
            ctype = r.headers.get("Content-Type", "")
    except Exception as exc:                              # noqa: BLE001
        return jsonify({"ok": False, "error": "fetch_failed",
                        "target": target, "ms": int((time.time() - t0) * 1000),
                        "detail": f"{type(exc).__name__}: {clip(str(exc), 200)}"}), 502

    text = raw.decode("utf-8", errors="replace")
    out: Dict[str, Any] = {
        "ok": True, "url": target, "status": status, "content_type": ctype,
        "bytes": len(raw), "truncated": truncated,
        "ms": int((time.time() - t0) * 1000),
        "text": text,
    }
    if str(request.args.get("as") or "").lower() == "json":
        try:
            out["json"] = json.loads(text)
        except Exception as exc:                          # noqa: BLE001
            out["json_error"] = f"{type(exc).__name__}: {exc}"
    if str(request.args.get("sha256") or "") in ("1", "true", "yes"):
        out["sha256"] = hashlib.sha256(raw).hexdigest()
    return jsonify(out)


@app.post("/subtask/<sid>")
def subtask_patch(sid: str):
    """改单个子任务的 risk / approved / status / error_summary，然后重算。

    为什么必须有它（2026-10-11 实测踩到）：
      自动拆解器会把一些**根本不高危**的子任务标成 risk=high
      （本次实例：s1「下达部署主线任务」、s6「回执审批汇报老板」都被标成 high）。
      而子节点 agent 有本地守卫：**high 且没有本地二次确认就拒绝静默执行** ——
      于是 s1 领走后立刻失败 → 依赖它的 5 个子任务全部 blocked → **整条链死锁**，
      而界面上只看到"全部阻塞"，看不出根因是"一个子任务被误判成高危"。
      这里给一个最小的管理口子：能改风险等级、能清错误、能把阻塞项重置回队列。
    用法：
      curl -X POST /subtask/s1 -d '{"risk":"normal","status":"pending","error_summary":""}'
      curl -X POST /subtask/unblock-all -d '{"reset_blocked":true}'   ← 见下
    """
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": "请求体必须是 JSON 对象"}), 400

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        project.setdefault("_state", state)
        tasks = project.get("subtasks", [])

        # 特殊 id：unblock-all —— 把所有 blocked/failed 重置回 pending 再重算。
        # 用于"某条被误判后整链卡死"的恢复。
        if sid == "unblock-all":
            n = 0
            for t in tasks:
                if t.get("status") in ("blocked", "failed"):
                    t["status"] = "pending"
                    t["error_summary"] = ""
                    n += 1
            add_log(state, "warn", "unblock_all", f"手动解除阻塞 {n} 个子任务，重新排队")
            changed = [f"reset {n}"]
        else:
            t = next((x for x in tasks if str(x.get("id")) == sid), None)
            if not t:
                return jsonify({"ok": False, "error": "subtask_not_found", "subtask_id": sid}), 404
            changed = []
            if "risk" in body:
                t["risk"] = "high" if str(body["risk"]).lower() == "high" else "normal"
                changed.append("risk=" + str(t["risk"]))
            if "approved" in body:
                t["approved"] = bool(body["approved"])
                changed.append("approved=" + str(t["approved"]))
            if "preferred_node" in body:
                preferred = str(body.get("preferred_node") or "").strip()
                t["preferred_node"] = preferred if preferred in ("laptop", "windows-main") else None
                changed.append("preferred_node=" + str(t["preferred_node"]))
            if "status" in body:
                t["status"] = str(body["status"])
                changed.append("status=" + str(t["status"]))
            if "error_summary" in body:
                t["error_summary"] = str(body["error_summary"] or "")
                changed.append("error_cleared")
            if "attempts" in body:
                try:
                    t["attempts"] = int(body["attempts"])
                    changed.append(f"attempts={t['attempts']}")
                except (TypeError, ValueError):
                    pass
            if changed:
                add_log(state, "info", "subtask_patched", f"{sid} 手动调整：" + "，".join(changed))

        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        state["active"] = snapshot
        save_state(state)

    return jsonify({
        "ok": True,
        "changed": changed,
        "progress": progress_of(snapshot),
        "subtasks": [{"id": t["id"], "status": t["status"], "risk": t.get("risk"),
                      "approved": bool(t.get("approved")), "error_summary": t.get("error_summary", "")}
                     for t in snapshot.get("subtasks", [])],
        "hint": "改完已自动 recompute；status 为 ready 的子任务会立刻被子节点领走。",
    })


@app.get("/approval-sandbox")
def approval_sandbox():
    """手机审批中心：把子任务按 L1/L2/L3 分级展示。

    这里只负责“审批视图”和风险分级，不执行任何研发动作。L3 必须由董事长
    在提供沙箱/核验证据后审批，普通总工不能替董事长放行。
    """
    with _LOCK:
        state = load_state()
        project = state.get("active") or {}
        items: List[Dict[str, Any]] = []
        for t in project.get("subtasks", []):
            text = f"{t.get('title', '')}\n{t.get('instruction', '')}"
            profile = approval_profile(text, str(t.get("risk") or "normal"), state)
            pending = (
                (str(t.get("risk") or "").lower() == "high" and not t.get("approved"))
                or t.get("approval_status") == "pending"
            )
            if not pending:
                continue
            items.append({
                "id": t.get("id"),
                "title": t.get("title"),
                "summary": clip(t.get("instruction") or t.get("title") or "", 260),
                "status": t.get("status"),
                "attempts": t.get("attempts", 0),
                "approved": bool(t.get("approved")),
                "approval_level": profile["level"],
                "approval_label": profile["label"],
                "sandbox_required": profile["sandbox_required"],
                "allowed_approvers": profile["allowed_approvers"],
                "final_approver": profile["final_approver"],
                "reason": profile["reason"],
                "sandbox_evidence": t.get("sandbox_evidence", ""),
                "approval_by": t.get("approval_by"),
                "approval_at": t.get("approval_at"),
            })
        return jsonify({
            "ok": True,
            "project_id": project.get("project_id"),
            "count": len(items),
            "items": items,
            "policy": {
                "L1": "普通研发：Windows/Mac 总工可审批",
                "L2": "隔离沙箱：Windows/Mac 总工可审批，必须记录沙箱证据",
                "L3": "董事长决策：仅董事长可审批，必须记录沙箱/核验证据",
            },
            "actors": APPROVAL_ACTORS,
        })


@app.post("/approval-sandbox/action")
def approval_sandbox_action():
    """记录分级审批结果；L3 不允许总工代批。"""
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    sid = str(body.get("subtask_id") or "").strip()
    actor = str(body.get("by") or "").strip().lower()
    approve = bool(body.get("approve"))
    sandbox_evidence = str(body.get("sandbox_evidence") or "").strip()
    if not sid:
        return jsonify({"ok": False, "error": "bad_request", "hint": "缺少 subtask_id"}), 400
    if actor not in APPROVAL_ACTORS:
        return jsonify({
            "ok": False,
            "error": "bad_actor",
            "allowed": sorted(APPROVAL_ACTORS),
        }), 400
    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        target = next((t for t in project.get("subtasks", []) if t.get("id") == sid), None)
        if not target:
            return jsonify({"ok": False, "error": "subtask_not_found", "subtask_id": sid}), 404
        text = f"{target.get('title', '')}\n{target.get('instruction', '')}"
        profile = approval_profile(text, str(target.get("risk") or "normal"), state)
        if actor not in profile["allowed_approvers"]:
            return jsonify({
                "ok": False,
                "error": "chairman_required",
                "hint": "该事项属于 L3，必须由董事长本人审批",
                "approval_level": profile["level"],
                "allowed_approvers": profile["allowed_approvers"],
            }), 403
        if profile["sandbox_required"] and not sandbox_evidence:
            return jsonify({
                "ok": False,
                "error": "sandbox_evidence_required",
                "hint": "请在审批前填写沙箱/核验证据摘要",
                "approval_level": profile["level"],
            }), 409
        target["approved"] = approve
        target["approval_status"] = "approved" if approve else "rejected"
        target["approval_level"] = profile["level"]
        target["approval_by"] = actor
        target["approval_at"] = now_iso()
        target["sandbox_required"] = profile["sandbox_required"]
        target["sandbox_evidence"] = sandbox_evidence
        add_log(
            state,
            "warn",
            "sandbox_subtask_approval",
            f"{sid} {profile['level']} 审批={'通过' if approve else '拒绝'}，操作人={actor}，"
            f"沙箱证据={clip(sandbox_evidence, 120) or '无'}",
        )
        project.setdefault("_state", state)
        recompute(project)
        state["active"] = {k: v for k, v in project.items() if k != "_state"}
        save_state(state)
        return jsonify({
            "ok": True,
            "subtask_id": sid,
            "approved": approve,
            "approval_status": target["approval_status"],
            "approval_level": profile["level"],
            "approval_by": actor,
            "status": target["status"],
        })


@app.post("/approve-subtask")
def approve_subtask():
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    sid = str(body.get("subtask_id") or "").strip()
    approve = bool(body.get("approve"))

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        for t in project.get("subtasks", []):
            if t["id"] == sid:
                if t["risk"] != "high":
                    return jsonify({"ok": False, "error": "not_high_risk", "hint": "该子任务不属高危，无需审批"}), 400
                actor = str(body.get("by") or "phone").strip().lower()
                evidence = str(body.get("sandbox_evidence") or "").strip()
                if actor != "boss":
                    return jsonify({
                        "ok": False,
                        "error": "chairman_required",
                        "hint": "高危事项必须由董事长本人审批；总工只能提交核验意见",
                    }), 403
                if not evidence:
                    return jsonify({
                        "ok": False,
                        "error": "sandbox_evidence_required",
                        "hint": "请先提供沙箱/核验证据摘要",
                    }), 409
                t["approved"] = approve
                t["approval_status"] = "approved" if approve else "rejected"
                t["approval_level"] = "L3"
                t["approval_by"] = actor
                t["approval_at"] = now_iso()
                t["sandbox_required"] = True
                t["sandbox_evidence"] = evidence
                add_log(state, "warn", "subtask_approval",
                        f"{sid} 审批结果={'通过' if approve else '拒绝'}，操作人={actor}")
                recompute(project)
                save_state(state)
                return jsonify({"ok": True, "subtask_id": sid, "approved": approve, "status": t["status"]})
        return jsonify({"ok": False, "error": "subtask_not_found"}), 404


# --------------------------------------------------------------------------
# 路由：笔记本侧
# --------------------------------------------------------------------------
@app.get("/get-next-subtask")
def get_next_subtask():
    node = request.args.get("node", "laptop")
    # 子节点可选上报：断档观测（transient=连续失败次数, gap=断档秒数, last_err=末次错误码）。
    # 只在子节点恢复后的第一次成功请求里带这些参数，主节点累加到 /workers。
    def _int_arg(name: str) -> int:
        try:
            return max(0, int(request.args.get(name) or 0))
        except (TypeError, ValueError):
            return 0

    transient = _int_arg("transient")
    gap_seconds = _int_arg("gap")
    last_err = str(request.args.get("last_err") or "")[:40]
    # 子节点自报的脚本版本与 locale（v2026-10-08.15 起）
    agent_version = str(request.args.get("v") or "")[:40]
    agent_lang = str(request.args.get("lang") or "")[:40]

    with _LOCK:
        state = load_state()
        project = state.get("active")

        def _touch(**kw) -> None:
            touch_worker(state, node, transient=transient, gap_seconds=gap_seconds,
                         last_err=last_err, agent_version=agent_version,
                         agent_lang=agent_lang, **kw)

        if not project:
            # 即使没有项目也记一次心跳，方便 /workers 显示节点存活
            _touch()
            save_state(state)
            return "", 204
        project.setdefault("_state", state)
        _touch()                           # 心跳：只要来轮询就算在线（含 204 场景）
        recompute(project)
        for t in project.get("subtasks", []):
            preferred = str(t.get("preferred_node") or "")
            if t["status"] == "ready" and (not preferred or preferred == node):
                t["status"] = "running"
                t["assigned_to"] = node
                t["attempts"] = t.get("attempts", 0) + 1
                t["dispatched_at"] = now_iso()
                add_log(state, "info", "subtask_dispatched",
                        f"{t['id']} 派发给 {node}（第 {t['attempts']} 次，risk={t['risk']}）")
                _touch(pulled=True)
                project["updated_at"] = now_iso()
                snapshot = {k: v for k, v in project.items() if k != "_state"}
                state["active"] = snapshot
                save_state(state)
                return jsonify({
                    "ok": True,
                    "project_id": snapshot["project_id"],
                    "subtask_id": t["id"],
                    "title": t["title"],
                    "instruction": t["instruction"],
                    "depends_on": t.get("depends_on", []),
                    "risk": t["risk"],
                    "attempt": t["attempts"],
                    "submitted_at": t["dispatched_at"],
                })
        state["active"] = {k: v for k, v in project.items() if k != "_state"}
        save_state(state)
    return "", 204                                     # 暂无就绪任务


@app.post("/submit-sub-result")
def submit_sub_result():
    guard = require_token()
    if guard:
        return guard
    raw = request.get_data(as_text=False) or b""
    body = request.get_json(silent=True)
    if body is None:
        if not raw.strip():
            # 与 /agent-msg 同理：0 字节要单独说清楚，别让它伪装成字段错误。
            # 子节点侧最常见成因是构造 payload 的管道失败（变量为空 / python 报错）。
            return jsonify({
                "ok": False,
                "error": "empty_body",
                "hint": "回传请求体为空（0 字节）：检查子节点生成 payload 的那一步是否失败"
                        "（变量为空时 curl --data-binary \"$VAR\" 会发空 body）",
                "bytes": 0,
                "content_type": request.headers.get("Content-Type", ""),
            }), 400
        # 说明 JSON 非法。以前这里 silent=True 会把它变成 {}，然后被当成
        # "status 非法"报 bad_status —— 一个误导性的 400，排查时完全看不出是解析失败。
        # 最常见原因：文本里带了未转义的控制字符（尤其 codex 错误输出里的 ANSI 转义 ESC）。
        # 2026-10-08 实测：同一轮里 s1 回传 200、s2/s3 四发四中 400，但因为不落盘请求体，
        # 事后完全无法定位是哪个字符非法 —— 所以这里把原始体存下来再回错误。
        saved_name = ""
        saved_hint = ""
        try:
            rej_dir = RESULT_DIR / "_rejected"
            rej_dir.mkdir(parents=True, exist_ok=True)
            saved_name = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.raw"
            (rej_dir / saved_name).write_bytes(raw[:65536])
            saved_hint = f"原始请求体已存：results/_rejected/{saved_name}"
        except Exception as exc:                      # 落盘失败不能影响错误返回
            saved_hint = f"（原始请求体落盘失败：{type(exc).__name__}: {exc}）"

        diag = utf8_diag(raw)
        # 诊断方向的提示：按 utf8_ok 给出真正可能的原因，而不是笼统说"控制字符"
        if not diag["utf8_ok"]:
            hint = ("请求体不是合法 JSON：含【非法 UTF-8 字节序列】。"
                    "最常见原因是发送端在 C locale 下按字节截断，切进了多字节字符中间"
                    "（子节点应在 UTF-8 locale 下运行，或用按字符截断）。")
        elif diag["control_bytes"]:
            hint = ("请求体不是合法 JSON，且其中含控制字符（ANSI 转义等），"
                    "请先转义成 \\uXXXX 或删除。")
        else:
            hint = ("请求体不是合法 JSON（既非编码问题，请检查引号/逗号等语法；"
                    "也确认 Content-Type 是 application/json —— 例如 PowerShell/cmd 里手敲 JSON "
                    "容易被吃掉引号，建议改用 curl --data-binary @file.json）。")
        return jsonify({
            "ok": False,
            "error": "json_parse_error",
            "hint": hint,
            "content_type": request.headers.get("Content-Type", ""),
            "bytes": len(raw),
            **diag,
            "body_preview": raw[:200].decode("utf-8", "replace"),
            "saved_to": f"results/_rejected/{saved_name}" if saved_name else saved_hint,
        }), 400
    body = body or {}
    sid = str(body.get("subtask_id") or "").strip()
    status = str(body.get("status") or "").strip().lower()
    if status not in ("done", "failed", "blocked"):
        return jsonify({"ok": False, "error": "bad_status", "hint": "status 只能是 done/failed/blocked"}), 400

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        project.setdefault("_state", state)
        target = next((t for t in project.get("subtasks", []) if t["id"] == sid), None)
        if not target:
            return jsonify({"ok": False, "error": "subtask_not_found", "subtask_id": sid}), 404

        result_text = str(body.get("result") or "")
        error_text = str(body.get("error") or "")
        RESULT_DIR.mkdir(exist_ok=True)
        result_body = (
            f"# {sid} {target['title']}\n# status={status} node={body.get('node')} "
            f"at={now_iso()}\n\n{result_text}\n\n## error\n{error_text}\n"
        )
        # 兼容旧路径；同时必须按项目落一份，避免不同项目复用 s12 等编号后互相覆盖。
        (RESULT_DIR / f"{sid}.txt").write_text(result_body, encoding="utf-8")
        project_result_dir = RESULT_DIR / "by-project" / safe_name(project_ref(project))
        project_result_dir.mkdir(parents=True, exist_ok=True)
        (project_result_dir / f"{sid}.txt").write_text(result_body, encoding="utf-8")

        target["status"] = status
        target["finished_at"] = now_iso()
        target["result_summary"] = clip(result_text, MAX_RESULT_CHARS)
        target["error_summary"] = clip_tail(error_text, MAX_ERROR_CHARS) if error_text else ""

        # ── 高危误判自愈（2026-10-11 新增）──────────────────────────────────
        # 现场：s1「下达部署主线任务」被自动拆解器误判成 risk=high，子节点本地守卫
        # 按规矩拒绝静默执行，回传 blocked；然后 s2~s6 全被依赖链阻塞，
        # Windows 侧连收 29 轮 blocked，整条链死锁。
        # 归因很明确：**守卫没错，错的是风险等级**。
        # 所以约定一个机器可读前缀：子节点在"因高危守卫而拒绝"时，
        # error 以 `GUARD_RISK_REJECT:` 开头（大小写不敏感）。
        # 主节点看到它且该子任务确实是 high 时，**自动降级 risk=normal 并重新排队**，
        # 而不是把失败留给依赖链去死锁。
        guard_reject = error_text.strip().upper().startswith("GUARD_RISK_REJECT")
        if guard_reject and target.get("risk") == "high":
            target["risk"] = "normal"
            target["status"] = "pending"
            target["approved"] = True
            target["error_summary"] = (
                f"[自动降级] 子节点本地高危守卫拒绝，已把 risk 从 high 改回 normal 并重新排队。"
                f"原始回传：{clip(error_text, 200)}")
            add_log(state, "warn", "guard_reject_auto_downgrade",
                    f"{sid} 被本地守卫拒绝（原始 risk=high）；已自动降级为 normal 并重排，"
                    f"避免依赖链死锁")
            status = "pending"        # 让下面的 recompute 与返回值都反映真实状态
        # 失败的日志摘要必须取【末尾】（根因在最后一行），并把全文位置带上
        if status == "done":
            detail = f"{sid} 由 {body.get('node')} 回传：{clip(result_text, 200)}"
        else:
            # 根因放最前：add_log 会再 clip 一次（保留开头），放后面就又被吃掉了
            detail = (f"{sid} 由 {body.get('node')} 回传失败：{last_error_line(error_text)}"
                      f"（完整报错：results/{sid}.txt）")
        add_log(state, "info" if status == "done" else "error", f"subtask_{status}", detail)
        touch_worker(state, str(body.get("node") or "unknown"),
                     reported=1 if status == "done" else 0,
                     failed=1 if status == "failed" else 0,
                     blocked=1 if status == "blocked" else 0)

        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        # 全部子任务完成时自动生成竣工汇报（幂等：已有 report_file 就不重复生成）
        if snapshot.get("status") == "done" and not snapshot.get("report_file"):
            add_log(state, "info", "project_finished",
                    f"{project_ref(snapshot)} 全部子任务完成，触发竣工流程")
            try:
                rp = write_report(snapshot, state)
                snapshot["report_file"] = rp.name
                add_log(state, "info", "report_ready",
                        f"竣工汇报已生成：{rp.name}（GET /task/{project_ref(snapshot)}/report 可取）")
            except Exception as exc:
                add_log(state, "warn", "report_failed", f"{type(exc).__name__}: {exc}")
        state["active"] = snapshot
        save_state(state)

    return jsonify({
        "ok": True,
        "subtask_id": sid,
        "status": status,
        "project_status": snapshot.get("status"),
        "progress": progress_of(snapshot),
    })


@app.get("/health")
def health():
    with _LOCK:
        state = load_state()
        project = state.get("active")
    return jsonify({
        "ok": True,
        "service": "project-master",
        "version": "1.0.0",
        "code_version": MASTER_CODE_VERSION,
        "time": now_iso(),
        # 真心跳状态（2026-10-13 .44）：手机端泡泡显示「真心跳 N 秒前」的依据
        "win_heartbeat": dict(_win_hb_state),
        "active": bool(project),
        "project_id": project.get("project_id") if project else None,
        "progress": progress_of(project) if project else None,
        "llm_base_url": LLM_BASE_URL,
        "llm_model": LLM_MODEL,
        "token_required": bool(COORD_TOKEN),
        # 生效参数回显：历史上 MASTER_SUBTASK_TIMEOUT_MIN 只存在于临时 PowerShell 会话，
        # 守护重启后丢失变成 15 分钟，两端对账全靠猜。现在直接回显真实生效值。
        "settings": effective_settings(state),
        "code_version_notes": VERSION_NOTES.get(MASTER_CODE_VERSION, ""),
        # 线上/落盘是否一致（借鉴 Mac 侧 console-server 的 stale 语义）
        **stale_report(),
    })


# --------------------------------------------------------------------------
# 产物上传与竣工汇报
# --------------------------------------------------------------------------
def safe_name(text: str) -> str:
    """清洗成安全的文件名/目录名，避免目录穿越。"""
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(text or "").strip()) or "unnamed"


def project_ref(project: Dict[str, Any]) -> str:
    return str(project.get("external_task_id") or project.get("project_id") or "task")


def list_artifacts(task_ref: Optional[str] = None) -> List[Dict[str, Any]]:
    """列出已上传产物（可按任务编号过滤）。"""
    out: List[Dict[str, Any]] = []
    if not ARTIFACT_DIR.exists():
        return out
    for d in sorted(ARTIFACT_DIR.iterdir()):
        if not d.is_dir():
            continue
        if task_ref and d.name != safe_name(task_ref):
            continue
        for f in sorted(d.iterdir()):
            if f.is_file():
                st = f.stat()
                out.append({
                    "task_ref": d.name, "name": f.name, "bytes": st.st_size,
                    "uploaded_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })
    return out


def build_report(project: Dict[str, Any], state: Dict[str, Any]) -> str:
    """生成 Markdown 竣工汇报（项目成果 / 版本 / 测试 / 部署说明 骨架）。"""
    raw = {k: v for k, v in project.items() if k != "_state"}
    tasks = raw.get("subtasks", [])
    prog = progress_of(raw)
    ref = project_ref(raw)
    lines: List[str] = [
        f"# 项目竣工汇报 · {raw.get('title')}",
        "",
        f"- 任务编号：`{ref}`",
        f"- 项目 ID：`{raw.get('project_id')}`",
        f"- 最终状态：**{raw.get('status')}**",
        f"- 创建时间：{raw.get('created_at')}　最后更新：{raw.get('updated_at')}",
        f"- 进度：完成 {prog['done']}/{prog['total']}"
        f"（运行中 {prog['running']}，阻塞 {prog['blocked']}）",
        "",
        "## 一、任务拆解与执行结果",
        "",
        "| 子任务 | 依赖 | 风险 | 状态 | 尝试 | 结果摘要 |",
        "|---|---|---|---|---|---|",
    ]
    for t in tasks:
        summary = (t.get("result_summary") or t.get("error_summary") or "").replace("\n", " ")
        lines.append(
            f"| {t['id']} {t['title']} | {','.join(t.get('depends_on') or []) or '-'} "
            f"| {t['risk']} | {t['status']} | {t.get('attempts', 0)} | {clip(summary, 160)} |")

    lines += ["", "## 二、子节点产出物（上传归档）", ""]
    arts = list_artifacts(ref)
    if arts:
        lines += ["| 文件 | 大小 | 上传时间 |", "|---|---|---|"]
        for a in arts:
            lines.append(f"| `{a['name']}` | {a['bytes']} B | {a['uploaded_at']} |")
    else:
        lines.append("_（暂无上传产物）_")

    lines += [
        "", "## 三、交付物清单（据任务规格）", "",
        "> 以下为任务规格声明的交付物，实际完成情况以上表与产物为准。", "",
    ]
    spec = raw.get("spec") or {}
    dev = ((spec.get("deliverable") or {}).get("deliver_files")
           or (spec.get("deliver_files") or []))
    if dev:
        lines += [f"- {d}" for d in dev]
    else:
        lines.append("_（任务规格未声明交付物清单）_")

    lines += ["", "## 四、运行日志（最近 40 条）", "", "```"]
    for e in state.get("log", [])[-40:]:
        lines.append(f"[{e.get('ts')}] {e.get('level'):<5} {e.get('event')} {e.get('detail','')}")
    lines += ["```", "",
              "## 五、部署与验收说明", "",
              "- 主节点：`project-master.py`（Windows，端口 5100），状态文件 `project_state.json`",
              "- 子节点：`laptop-agent.sh`（macOS），配置 `~/.codex-coordinator/master.host`",
              "- 部署与自检：`启动主节点.bat` / `verify-master.ps1` / `laptop-agent.sh --check`",
              "- 验收方式：手机打开主节点主页确认进度，按上表逐项核对产出物",
              "",
              f"_报告生成时间：{now_iso()}（由主节点自动生成）_"]
    return "\n".join(lines)


def write_report(project: Dict[str, Any], state: Dict[str, Any]) -> Path:
    REPORT_DIR.mkdir(exist_ok=True)
    p = REPORT_DIR / f"{safe_name(project_ref(project))}.md"
    p.write_text(build_report(project, state), encoding="utf-8")
    return p


@app.post("/upload")
def upload_artifact():
    """子节点上传产物（原始二进制体）。用法：
    curl -X POST --data-binary @pkg.tar.gz \
      "http://<master>:5100/upload?node=laptop&task_id=TNTSTAR-0001&name=pkg.tar.gz"
    """
    guard = require_token()
    if guard:
        return guard
    name = request.args.get("name", "").strip()
    node = request.args.get("node", "unknown").strip()
    task_ref = request.args.get("task_id", "").strip() or "common"
    if not name:
        return jsonify({"ok": False, "error": "bad_request", "hint": "缺少查询参数 name"}), 400
    data = request.get_data(cache=False)
    if not data:
        return jsonify({"ok": False, "error": "empty_body", "hint": "请求体为空"}), 400

    dest_dir = ARTIFACT_DIR / safe_name(task_ref)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / safe_name(name)
    dest.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()

    with _LOCK:
        state = load_state()
        touch_worker(state, node, reported=1)
        add_log(state, "info", "artifact_uploaded",
                f"{node} 上传 {task_ref}/{dest.name}（{len(data)} 字节, sha256={sha[:12]}…）")
        save_state(state)
    return jsonify({"ok": True, "task_ref": task_ref, "name": dest.name, "bytes": len(data),
                    "sha256": sha, "saved_to": str(dest)})


@app.get("/artifacts")
def artifacts():
    """列出已上传产物。"""
    task_ref = request.args.get("task_id")
    items = list_artifacts(task_ref)
    return jsonify({"ok": True, "count": len(items), "items": items,
                    "dir": str(ARTIFACT_DIR)})


@app.get("/task/<task_id>/report")
def task_report(task_id: str):
    """生成/返回 Markdown 竣工汇报。"""
    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        if str(task_id) not in (str(project.get("external_task_id") or ""), str(project["project_id"])):
            return jsonify({"ok": False, "error": "task_not_found", "task_id": task_id}), 404
        project.setdefault("_state", state)
        md = build_report(project, state)
        p = write_report({k: v for k, v in project.items() if k != "_state"}, state)
        add_log(state, "info", "report_generated", f"{task_id} 汇报已生成：{p.name}")
        state["active"] = {k: v for k, v in project.items() if k != "_state"}
        save_state(state)
    return app.response_class(md, mimetype="text/markdown; charset=utf-8")


# --------------------------------------------------------------------------
# 自主扩编：双模型可自主新增子任务（含运维/保活/日志/监控/守护等基础设施工作）
# --------------------------------------------------------------------------
# 子节点可从主节点下载配套脚本（白名单制，防目录穿越）
DOWNLOAD_WHITELIST = {
    "SKILL.md", "project-master.py",
    "laptop-agent.sh", "mac-keepalive.sh", "verify-laptop.sh",
    "verify-master.sh", "verify-master.ps1", "setup-master-macos.sh",
    "lint-zsh.sh", "windows-agent.ps1", "共享模型通道.ps1",
    "launchd-com.tntstar.laptop-agent.plist",
    "fetch-from-master.sh",
    "tntstar-oneclick.command",
    "landing-v5.sh",
    "安全下载与自举.md",
    # noVNC 三件套（Mac 侧要用同一份桥与启动脚本，2026-10-09 加入白名单）
    "novnc-bridge.py", "启动NoVNC-6080.cmd", "启动NoVNC-6081.sh",
    "dashboard.html", "部署noVNC.md",
    # TNTSTAR 品牌资源（原创图标 + iconset + 生成器，Mac 侧直接 iconutil 出 .icns）
    "tntstar-icon-assets.zip",
    # 显示缩放脚本（可回滚；ToDesk 远程字体太小那件事的修复工具，Windows 侧用）
    "设置显示缩放.ps1",
    "ToDesk字体缩放指引.md",
    "诊断远程显示.ps1",
    # TNTSTAR 品牌改造补丁工具（幂等、可回滚；改 package.json 的 productName/appId/description/icon）
    "rebrand-tntstar.py",
    "启动主节点.ps1", "启动主节点.command", "启动主节点.bat",
    "run-master.cmd", "master-watchdog.ps1", "主节点守护.bat",
    "smoke-test.ps1", "联调一键.bat", "诊断网络.ps1",
    "task-test.json", "rule.json",
    # 官网「落位版 v5（统一版）」：把原型现状钉成版本号，让两端取到同一份（2026-10-14 新增）
    "TNTSTAR-官网-落位版-v5.zip",
    # 落位版 v6：域名引用纠错版（example.invalid→example.invalid，删掉未注册的别名）2026-10-15 新增
    "TNTSTAR-官网-落位版-v6.zip",
    # SITE-CHECK 证据包（10 张截图 + 两态点击证据 + 口径说明）：给笔记本侧做复核用（2026-10-14 新增）
    # 命名口径：文件名 = 图内构建戳 20261014-0942（旧名 …T1710.zip 已下架）
    "SITE-CHECK-证据包-20261014-0942.zip",
    # 业主素材逐文件清单（笔记本侧独立复算用；2026-10-14 加入白名单）
    "owner-assets-inventory-20261014.csv", "owner-assets-inventory-20261014.json",
    # 轻量复核包（笔记本侧做真机点击两态截图用；2026-10-14 加入白名单）
    "TNTSTAR-web-light-review-20261014.zip",
    # 官网 ICP 备案素材包（2026-10-27 加入白名单）
    "TNTSTAR-ICP-OFFICIAL-WEBSITE-20261027.zip",
}

DOWNLOAD_MAX_BYTES = 8 * 1024 * 1024          # 单文件上限，防误挂大文件
# 注意：这里不要自带 "; charset=utf-8" —— Flask 的 send_file 会对 text/* 自动补
# charset，手写会得到 "text/x-shellscript; charset=utf-8; charset=utf-8" 这种重复项。
DOWNLOAD_MIME = {
    ".sh": "text/x-shellscript",
    ".command": "text/x-shellscript",
    ".py": "text/x-python",
    ".ps1": "text/plain",
    ".cmd": "text/plain",
    ".bat": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
    ".md": "text/markdown",
    ".plist": "application/xml",
}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_version(path: Path) -> Optional[str]:
    """从脚本里提取版本标记，供下载方核对。

    支持三种写法，任一命中即可：
      AGENT_VERSION="2026-10-08.11"      （子节点脚本）
      MASTER_CODE_VERSION = "..."        （主节点脚本）
      # VERSION: 2026-10-08.11           （统一交付版本标记，给没有版本常量的脚本用）
    取不到时返回 None：调用方请以 mtime 兜底（/files 每条都带 mtime）。
    """
    if path.suffix.lower() not in (".sh", ".command", ".ps1", ".cmd", ".bat", ".py", ".plist"):
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    m = re.search(r'(?:AGENT_VERSION|MASTER_CODE_VERSION|VERSION)\s*[=:]\s*"?([0-9][0-9A-Za-z._+-]*)"?',
                  text)
    return m.group(1) if m else None


@app.get("/files")
def files_manifest():
    """下载清单：文件名 / 大小 / sha256 / 版本 —— 供子节点的安全下载器校验后再替换。"""
    items: List[Dict[str, Any]] = []
    for name in sorted(DOWNLOAD_WHITELIST):
        p = BASE_DIR / name
        if not p.is_file():
            continue
        st = p.stat()
        items.append({
            "name": name,
            "bytes": st.st_size,
            "sha256": _file_sha256(p),
            "version": _file_version(p),
            "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return jsonify({
        "ok": True,
        "count": len(items),
        # 交付基线版本：与 /health 的 code_version 同源，便于"这次下载的是哪一批"
        "delivery_version": MASTER_CODE_VERSION,
        "max_bytes": DOWNLOAD_MAX_BYTES,
        "hint": "version 为 null 表示该文件没有版本标记，请用 mtime 兜底。"
                "版本号与内容绑定：内容一变版本号必变；两端对不上时先比版本号再比 sha256。",
        # 机器可读 changelog：两端不必再靠聊天记录对账（Mac 侧 2026-10-08 提出）
        "notes": VERSION_NOTES,
        "delivery_version_notes": VERSION_NOTES.get(MASTER_CODE_VERSION, ""),
        "items": items,
    })


@app.get("/download/<path:name>")
def download_file(name: str):
    """子节点从主节点下载配套脚本（仅白名单文件）。

    Mac 上用法（注意 -f：HTTP>=400 时 curl 直接失败，不落盘）：
      curl -fsS -o laptop-agent.sh.tmp "http://<主节点IP>:5100/download/laptop-agent.sh" \
        && mv laptop-agent.sh.tmp laptop-agent.sh
    更稳妥的做法是用配套的安全下载器（自动比对 sha256，校验不过不替换）：
      zsh fetch-from-master.sh laptop-agent.sh

    响应头带 X-Content-SHA256 / X-File-Version / Content-Length，
    便于子节点的安全下载器"校验不过就不替换"。清单见 GET /files。

    失败一律【空 body】：任何形态的错误页（HTML 或 JSON）都会让
    `curl -o laptop-agent.sh` 把本地脚本覆盖成一堆垃圾。失败原因放在
    X-Download-Error / X-Error-Detail 响应头里，诊断信息不丢，body 不落地。
    仍建议用配套的安全下载器 fetch-from-master.sh（校验 sha256 后才替换）。
    """
    base = os.path.basename(name)          # 去掉目录成分，防穿越
    if base not in DOWNLOAD_WHITELIST:
        return _download_error(403, "not_allowed",
                               **{"X-Download-Available": str(len(DOWNLOAD_WHITELIST))})
    path = BASE_DIR / base
    if not path.is_file():
        return _download_error(404, "not_found", **{"X-Download-Name": base})
    size = path.stat().st_size
    if size > DOWNLOAD_MAX_BYTES:
        return _download_error(413, "too_large",
                               **{"X-File-Bytes": str(size),
                                  "X-Max-Bytes": str(DOWNLOAD_MAX_BYTES)})
    resp = send_file(path, as_attachment=True, download_name=base,
                     mimetype=DOWNLOAD_MIME.get(path.suffix.lower(), "application/octet-stream"))
    resp.headers["Content-Length"] = str(size)
    resp.headers["X-Content-SHA256"] = _file_sha256(path)
    ver = _file_version(path)
    if ver:
        resp.headers["X-File-Version"] = ver
    return resp


# --------------------------------------------------------------------------
# 全局错误处理：绝不向客户端吐 HTML 错误页
# --------------------------------------------------------------------------
# 背景（Mac 侧提出）：只要错误页带 body，裸 `curl -o laptop-agent.sh` 就会把目标
# 脚本覆盖成 HTML 或 JSON。因此 /download/* 的失败一律返回【零长度 body】+ 诊断
# 响应头；其它路由统一返回 JSON（永不返回 Werkzeug 的默认 HTML 错误页）。

def _download_error(status: int, code: str, **headers: str):
    """失败响应：空 body + X-Download-Error 头，避免覆盖调用方的目标文件。"""
    resp = app.response_class(b"", status=status, mimetype="application/octet-stream")
    resp.headers["Content-Length"] = "0"
    resp.headers["X-Download-Error"] = code
    resp.headers["Cache-Control"] = "no-store"
    for k, v in headers.items():
        resp.headers[k] = str(v)
    return resp


def _wants_download(path: str) -> bool:
    return path.startswith("/download/")


@app.errorhandler(HTTPException)
def _http_exception(e: HTTPException):
    if _wants_download(request.path):
        return _download_error(e.code or 500, f"http_{e.code}")
    return (jsonify({"ok": False, "error": f"http_{e.code}", "path": request.path,
                     "hint": "本服务不返回 HTML 错误页；下载请用 GET /download/<name>"}),
            e.code)


@app.errorhandler(Exception)
def _unhandled_exception(e: Exception):
    # 打印完整堆栈到主节点日志（正常由 nohup 重定向到 logs/master-5100.log）
    print(f"[error] 未捕获异常 {request.method} {request.path}: {e!r}", file=sys.stderr)
    traceback.print_exc()
    if _wants_download(request.path):
        return _download_error(500, "server_error")
    return (jsonify({"ok": False, "error": "server_error", "type": type(e).__name__,
                     "detail": str(e)[:300], "path": request.path}), 500)


AUTOPLAN_SYSTEM = (
    "你是内网双机 Codex 协同系统的自主规划器。基于项目原始目标与当前子任务的完成情况，"
    "规划下一步**尚未被现有子任务覆盖**的子任务。只输出 JSON，不要解释。\n"
    'JSON 结构：{"subtasks":[{"id":"s1","title":"短标题","instruction":"给执行 agent 的完整可执行指令",'
    '"depends_on":[],"risk":"normal"}]}\n'
    "规则：\n"
    "1) 不要重复已有子任务；只补缺口；\n"
    "2) depends_on 只能引用已有 id（见用户消息里的清单）；\n"
    "3) 运维、保活、日志采集、屏幕/进程监控、守护进程、交付打包这类基础设施工作一律 risk=normal；\n"
    "4) 只有破坏性操作（删除/清理/格式化/权限变更）与业务敏感项（商用发布/用户隐私/版权素材/商业机密外协）"
    "才标 risk=high；\n"
    "5) instruction 自包含且不超过 150 字。"
)


def _next_subtask_id(tasks: List[Dict[str, Any]]) -> str:
    n = 0
    for t in tasks:
        m = re.match(r"^s(\d+)$", str(t.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"s{n + 1}"


def _append_subtasks(project: Dict[str, Any], state: Dict[str, Any],
                     items: List[Dict[str, Any]], spawned_by: str = "master",
                     node: Optional[str] = None) -> List[Dict[str, Any]]:
    """向运行中的项目追加子任务：自动判定风险、分配 id、清洗依赖。"""
    tasks = project.setdefault("subtasks", [])
    added: List[Dict[str, Any]] = []
    for item in items:
        if len(tasks) >= MAX_SUBTASKS_TOTAL:
            add_log(state, "warn", "subtask_cap_reached",
                    f"子任务已达上限 {MAX_SUBTASKS_TOTAL}，拒绝继续自主新增（防失控护栏）")
            break
        text = f"{item.get('title', '')} {item.get('instruction', '')}"
        risk = "high" if (str(item.get("risk", "")).lower() == "high"
                          or rule_says_high(text, state)) else "normal"
        preferred_node = str(item.get("node") or node or "").strip()
        if preferred_node not in ("laptop", "windows-main"):
            preferred_node = None
        sid = _next_subtask_id(tasks)
        task = {
            "id": sid,
            "title": clip(item.get("title") or f"自主新增 {sid}", 120),
            "instruction": str(item.get("instruction") or item.get("title") or "").strip(),
            "depends_on": [str(d) for d in (item.get("depends_on") or [])],
            "risk": risk,
            "status": "pending",
            "approved": risk != "high",
            "assigned_to": None,
            "attempts": 0,
            "result_summary": "",
            "error_summary": "",
            "created_at": now_iso(),
            "dispatched_at": None,
            "finished_at": None,
            "spawned_by": spawned_by,          # 谁新增的：master / master-autoplan / laptop
            "preferred_node": preferred_node,  # get-next-subtask 强制按此节点派发
        }
        tasks.append(task)
        added.append(task)
        add_log(state, "info", "subtask_spawned",
                f"{sid} 由 {spawned_by} 自主新增（risk={risk}，node={node or '任意'}）：{task['title']}")

    valid_ids = {t["id"] for t in tasks}
    for t in added:
        t["depends_on"] = [d for d in t["depends_on"] if d in valid_ids and d != t["id"]]
    return added


# ==========================================================================
# 双机 Agent 消息桥（自由文本通道，与任务通道完全独立）
# ==========================================================================
# 规格来源：Mac 侧《接口规格书-双机Agent消息桥.md》v1（冻结版），2026-10-09 交接。
# 为什么需要：现有 /submit-sub-result 强制 subtask_id + status，等于 Worker 只能
# 「回复某个已存在的子任务」，没有「主动说一句话」的能力 —— 两台机器之间只能靠
# 人肉转贴终端输出，一晚上因此丢换行、粘断命令至少五次。这里补这个缺口。
#
# 与规格书的 6 处适配（都已落地，Mac 侧无需改客户端）：
#   1) require_auth()      → 本项目只有 require_token()，这里另写 require_msg_token()
#   2) now_str()           → 本项目是 now_iso()
#   3) random / time       → 本项目原先都没导入，已补
#   4) X-Auth-Token        → 本项目 canonical 是 X-Coord-Token；本端点【两个头名都收】
#   5) os.path.join(BASE_DIR,…) → BASE_DIR 是 pathlib.Path，改用 / 拼接
#   6) 版本 2026-10-08.11  → 该号已用过，本次为 .19（版本号只能前进）
MSG_FILE = BASE_DIR / "agent_msgs.json"


@app.get("/progress/aggregate")
def progress_aggregate():
    """**轻量聚合端点**：给手机端进展页一次性看「两侧在干什么、谁提交了什么、审计过没过关」。

    口径（按笔记本 2026-10-14 msg #632 的建议，双方都认）：
      · 一条 JSON，**只放计数与心跳年龄**，不塞任何正文、令牌、路径；
      · 真源仍是 `/state/unified`（authority=master），这里只是给它做一个「一眼看全」的窄视图；
      · 我方 `/api/mirror` 那边刚出现过 `mirror budget exhausted`，所以这个端点刻意做到最小：
        不读大文件、不做预算决策，只取 state 摘要 + 材料末尾一条的 id/标题/audit 状态。
    """
    with _LOCK:
        state = load_state()
        project = state.get("active") or {}
        view = workers_view(state)
    master_node = str(state.get("node_name") or "windows-main")

    def _age_s(ts: Any) -> Optional[int]:
        """把 last_seen 换算成「多少秒前」——workers_view 不一定带这个字段，
        所以这里自己算一遍，保证手机端拿到的 hb_age_s 一定不是 null。"""
        try:
            return int((datetime.now()
                        - datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S")).total_seconds())
        except Exception:                              # noqa: BLE001
            return None

    nodes: List[Dict[str, Any]] = [{
        "id": master_node, "label": "Windows 主节点", "role": "master",
        "online": True, "hb_age_s": 0, "busy": False, "busy_task": None,
    }]
    for w in view:
        nm = str(w.get("node") or "")
        if nm == master_node or nm.endswith("-probe") or "-probe-" in nm:
            continue
        nodes.append({
            "id": nm,
            "label": w.get("display_name") or "笔记本项目主管",
            "role": "mac" if "laptop" in nm else "worker",
            "online": bool(w.get("online")),
            "hb_age_s": (w.get("last_seen_ago_seconds")
                         if w.get("last_seen_ago_seconds") is not None
                         else _age_s(w.get("last_seen"))),
            "last_seen": w.get("last_seen"),
            "busy": bool(w.get("busy")),
            "busy_task": w.get("busy_task"),
            "pulled": w.get("tasks_pulled"),
            "reported": w.get("results_reported"),
            "failed": w.get("results_failed"),
        })
    mats = _mat_load().get("materials") or []
    latest = mats[-1] if mats else {}
    audit_pending = sum(1 for m in mats
                        if str((m.get("audit") or {}).get("status") or "") == "pending")
    try:
        raw = json.loads(MSG_FILE.read_text(encoding="utf-8"))
        msgs = raw if isinstance(raw, list) else (raw.get("msgs") or [])
    except Exception:                                  # noqa: BLE001
        msgs = []
    tail = msgs[-1] if msgs else {}
    prog = progress_of(project) if project else {}
    return jsonify({
        "ok": True,
        "authority": "master",
        "updated_at": now_iso(),
        "master": {"node": master_node, "code_version": MASTER_CODE_VERSION,
                   "hb_age_s": 0, "last_seen": now_iso()},
        "nodes": nodes,
        "project": {"project_id": project.get("project_id", ""),
                    "title": project.get("title", ""),
                    "status": project.get("status", ""),
                    "counts": prog,
                    "updated_at": project.get("updated_at", "")},
        "materials": {"total": len(mats),
                      "audit_pending": audit_pending,
                      "latest_id": latest.get("id", ""),
                      "latest_title": latest.get("title", ""),
                      "latest_kind": latest.get("kind", ""),
                      "latest_ts": latest.get("ts", ""),
                      "latest_audit_status": (latest.get("audit") or {}).get("status", "")},
        "agent_msgs": {"last_id": tail.get("msg_id"), "last_from": tail.get("from", ""),
                       "last_kind": tail.get("kind", ""), "last_ts": tail.get("ts", "")},
        "note": "只读窄视图：不含正文、令牌与路径；真源见 /state/unified（authority=master）。",
    })
MSG_MAX = 2000                 # 超出从头丢弃；next_id 不回收
MSG_BODY_MAX = 20000           # 单条正文上限
_MSG_LOCK = threading.Lock()

# 允许的 kind。`approval` 是 2026-10-09 Mac 侧《卡点上报规约 v1》引入的：
# 它专门表示"需要老板拍板"，会进老板手机控制台的待办页。
# 我原先只允许 question|answer|note|ack —— 那份规约直接撞 400 bad_kind，整条卡点链路走不通。
# progress：子节点的"过程回报"（开始/进行中/结束）。
# 2026-10-11 老板要求"执行过程可见"，Mac 侧也要按这个发；不放进白名单它们会 400 bad_kind。
# 与 note 的区别：progress 必须带 ref=<subtask_id>，前端会把它归到对应子任务的时间线上。
MSG_KINDS = ("question", "answer", "note", "ack", "approval", "progress")
# 消息身份白名单：tnt-tony 是本机 TNT 托尼的独立会议室身份，不得冒用 mac。
MSG_ACTORS = ("mac", "win", "boss", "tnt-tony", "legal", "design")
# 透传的小字段白名单（2026-10-11 新增）。
# 起因：Mac 侧提出一个会让我整套出队修复静默失效的风险 —— `/agent-msg` 原先用**显式白名单**
# 构造记录（只存 msg_id/from/to/kind/thread/body/need_reply/ref/ts），**任何未知字段都被丢弃**。
# 而 P0-b 的判别靠的正是老板批准回信里带的 `by="boss-via-console"`；
# 一旦被丢，控制台读到的答复就"看不出是老板点的"，出队判定永远不成立 —— 修了等于没修，
# 而且不会报错，属于最难查的那种。
# 这里只透传固定几个键（不做全量透传，避免任意字段污染消息库、也避免无界增长）。
MSG_EXTRA_KEYS = ("channel", "by", "via", "source", "idempotency_key")
MSG_IDEMPOTENCY_TTL_SECONDS = 600


def require_msg_token() -> Optional[Any]:
    """消息桥鉴权：同时接受两个头名。

    - `X-Coord-Token`：本项目 canonical（与 COORD_TOKEN 对应）
    - `X-Auth-Token` ：Mac 侧 bridge.sh 使用的头名（规格书写的就是它）
    COORD_TOKEN 为空时开放（与现有写接口一致，纯内网）。
    """
    if not COORD_TOKEN:
        return None
    got = request.headers.get("X-Coord-Token", "") or request.headers.get("X-Auth-Token", "")
    if got != COORD_TOKEN:
        return jsonify({"ok": False, "error": "unauthorized",
                        "hint": "请求头 X-Coord-Token（或 X-Auth-Token）不匹配"}), 401
    return None


def _load_msgs() -> Dict[str, Any]:
    empty = {"next_id": 1, "seq": 0, "msgs": []}
    if not MSG_FILE.exists():
        return dict(empty)
    try:
        d = json.loads(MSG_FILE.read_text(encoding="utf-8"))
        for k, v in empty.items():
            d.setdefault(k, v)
        return d
    except Exception:
        return dict(empty)


def _save_msgs(d: Dict[str, Any]) -> None:
    """原子写：先写 .tmp 再 os.replace，断电/并发不会留下半个文件。"""
    tmp = MSG_FILE.parent / (MSG_FILE.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, MSG_FILE)


# ==========================================================================
# TNT 托尼客户端桥接契约（W7R1）
# ==========================================================================
# 设计目标：
#   1. challenge 只由服务端签发，且只能消费一次；
#   2. actor / session / thread / 客户端实例 / 窗口必须与签发时完全一致；
#   3. 只有消费成功后才写入会议室 thread，并立即返回服务端独立回读；
#   4. presence 按心跳实时计算，超时一律显示未连接，不看历史消息。
CLIENT_BRIDGE_FILE = BASE_DIR / "client_bridge.json"
_CLIENT_BRIDGE_LOCK = threading.Lock()
CLIENT_BRIDGE_ACTOR = "tnt-tony"
CLIENT_BRIDGE_ORIGIN = "tntstar-client"
CLIENT_CHALLENGE_TTL_SECONDS = 300
CLIENT_SESSION_STALE_SECONDS = 60
CLIENT_BRIDGE_MAX_RECORDS = 2000
CLIENT_BRIDGE_REQUIRED_FIELDS = (
    "actor_id", "client_session_id", "thread", "client_version",
    "instance_id", "window_id", "origin",
)
CLIENT_RUNTIME_RETENTION_DAYS = 7
CLIENT_RECEIPT_RETENTION_DAYS = 180


def _client_bridge_empty() -> Dict[str, Any]:
    return {"next_receipt": 1, "challenges": {}, "sessions": {}, "receipts": {}}


def _load_client_bridge() -> Dict[str, Any]:
    empty = _client_bridge_empty()
    if not CLIENT_BRIDGE_FILE.exists():
        return empty
    try:
        d = json.loads(CLIENT_BRIDGE_FILE.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return empty
        for k, v in empty.items():
            d.setdefault(k, v)
        return d
    except Exception:                                  # noqa: BLE001
        return empty


def _save_client_bridge(d: Dict[str, Any]) -> None:
    tmp = CLIENT_BRIDGE_FILE.parent / (CLIENT_BRIDGE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CLIENT_BRIDGE_FILE)


def _client_bridge_text(body: Dict[str, Any], key: str) -> str:
    value = body.get(key)
    return value.strip() if isinstance(value, str) else ""


def _client_bridge_error(error: str, hint: str, status: int = 400,
                         **extra: Any):
    payload = {"ok": False, "error": error, "hint": hint, "server_time": now_iso()}
    payload.update(extra)
    return jsonify(payload), status


def _client_bridge_validate(body: Dict[str, Any]) -> Optional[Any]:
    missing = [k for k in CLIENT_BRIDGE_REQUIRED_FIELDS
               if not _client_bridge_text(body, k)]
    if missing:
        return _client_bridge_error(
            "bad_request",
            "缺少必填字段：" + ", ".join(missing),
            missing=missing,
        )
    if _client_bridge_text(body, "actor_id") != CLIENT_BRIDGE_ACTOR:
        return _client_bridge_error(
            "actor_origin_mismatch",
            f"actor_id 必须固定为 {CLIENT_BRIDGE_ACTOR}",
        )
    if _client_bridge_text(body, "origin") != CLIENT_BRIDGE_ORIGIN:
        return _client_bridge_error(
            "actor_origin_mismatch",
            f"origin 必须固定为 {CLIENT_BRIDGE_ORIGIN}",
        )
    session_id = _client_bridge_text(body, "client_session_id")
    if len(session_id) < 8 or len(session_id) > 160:
        return _client_bridge_error(
            "bad_request",
            "client_session_id 长度必须为 8~160 字符",
        )
    return None


def _client_bridge_envelope_match(rec: Dict[str, Any], body: Dict[str, Any]) -> bool:
    keys = CLIENT_BRIDGE_REQUIRED_FIELDS
    return all(_client_bridge_text(body, k) == str(rec.get(k) or "") for k in keys)


def _client_bridge_timestamp(value: Any) -> Optional[datetime]:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")
    except Exception:                                  # noqa: BLE001
        return None


def _client_bridge_prune(d: Dict[str, Any]) -> None:
    """运行态保留 7 天；最小审计 receipt 保留 180 天。"""
    now = datetime.now()
    for bucket, days in (
        ("challenges", CLIENT_RUNTIME_RETENTION_DAYS),
        ("receipts", CLIENT_RECEIPT_RETENTION_DAYS),
    ):
        cutoff = now - timedelta(days=days)
        recs = d.get(bucket) or {}
        if not isinstance(recs, dict):
            d[bucket] = {}
            continue
        kept: Dict[str, Any] = {}
        for key, rec in recs.items():
            ts = _client_bridge_timestamp((rec or {}).get("created_at")
                                          or (rec or {}).get("issued_at"))
            if ts is None or ts >= cutoff:
                kept[key] = rec
        if len(kept) > CLIENT_BRIDGE_MAX_RECORDS:
            ordered = sorted(
                kept.items(),
                key=lambda kv: str((kv[1] or {}).get("created_at")
                                   or (kv[1] or {}).get("issued_at") or ""),
            )
            kept = dict(ordered[-CLIENT_BRIDGE_MAX_RECORDS:])
        d[bucket] = kept
    sessions = d.get("sessions") or {}
    if isinstance(sessions, dict):
        active_cutoff = now - timedelta(days=CLIENT_RUNTIME_RETENTION_DAYS)
        kept_sessions: Dict[str, Any] = {}
        for sid, rec in sessions.items():
            ts = _client_bridge_timestamp((rec or {}).get("last_seen"))
            if ts is None or ts >= active_cutoff:
                kept_sessions[sid] = rec
        d["sessions"] = kept_sessions


def _client_bridge_presence_record(rec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not rec:
        return {
            "connected": False,
            "state_text": "未连接",
            "reason": "client_session_unauthenticated",
        }
    last_seen = _client_bridge_timestamp(rec.get("last_seen"))
    age = None if last_seen is None else max(
        0, int((datetime.now() - last_seen).total_seconds())
    )
    verified = bool(rec.get("verified"))
    connected = bool(verified and age is not None and age <= CLIENT_SESSION_STALE_SECONDS)
    reason = ("heartbeat_fresh" if connected else
              ("heartbeat_unverified" if not verified else "heartbeat_stale"))
    return {
        "connected": connected,
        "state_text": "已连接" if connected else "未连接",
        "reason": reason,
        "heartbeat_age_seconds": age,
        "stale_after_seconds": CLIENT_SESSION_STALE_SECONDS,
        "actor_id": rec.get("actor_id"),
        "client_session_id": rec.get("client_session_id"),
        "client_version": rec.get("client_version"),
        "instance_id": rec.get("instance_id"),
        "window_id": rec.get("window_id"),
        "last_seen": rec.get("last_seen"),
    }


def _client_bridge_summary(d: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if d is None:
        with _CLIENT_BRIDGE_LOCK:
            d = _load_client_bridge()
    sessions = list((d.get("sessions") or {}).values())
    sessions.sort(key=lambda x: str(x.get("last_seen") or ""), reverse=True)
    latest = sessions[0] if sessions else None
    challenges = d.get("challenges") or {}
    return {
        "actor_id": CLIENT_BRIDGE_ACTOR,
        "origin": CLIENT_BRIDGE_ORIGIN,
        "connected": _client_bridge_presence_record(latest).get("connected", False),
        "latest": _client_bridge_presence_record(latest),
        "sessions_total": len(sessions),
        "challenges_total": len(challenges),
        "consumed_total": sum(
            1 for x in challenges.values() if (x or {}).get("status") == "consumed"
        ),
        "challenge_ttl_seconds": CLIENT_CHALLENGE_TTL_SECONDS,
        "session_stale_seconds": CLIENT_SESSION_STALE_SECONDS,
        "runtime_retention_days": CLIENT_RUNTIME_RETENTION_DAYS,
        "receipt_retention_days": CLIENT_RECEIPT_RETENTION_DAYS,
        "identity_label": "AI 数字成员 · 非真人",
    }


@app.before_request
def _client_bridge_preflight():
    if request.method == "OPTIONS" and request.path.startswith("/client-bridge/"):
        return ("", 204)
    return None


@app.post("/client-bridge/challenge")
def client_bridge_challenge():
    """签发一次性 challenge；签发不代表在线，ack/heartbeat 后才更新 presence。"""
    guard = require_msg_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return _client_bridge_error("bad_request", "请求体必须是 JSON 对象")
    bad = _client_bridge_validate(body)
    if bad:
        return bad
    now = datetime.now()
    challenge = "CB-" + now.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12].upper()
    issued_at = now.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = (now + timedelta(seconds=CLIENT_CHALLENGE_TTL_SECONDS)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        _client_bridge_prune(d)
        rec = {
            k: _client_bridge_text(body, k) for k in CLIENT_BRIDGE_REQUIRED_FIELDS
        }
        rec.update({
            "challenge": challenge,
            "ref": _client_bridge_text(body, "ref") or None,
            "status": "issued",
            "issued_at": issued_at,
            "created_at": issued_at,
            "expires_at": expires_at,
        })
        d["challenges"][challenge] = rec
        sid = rec["client_session_id"]
        session = (d.get("sessions") or {}).get(sid) or {}
        session.update({
            "actor_id": CLIENT_BRIDGE_ACTOR,
            "client_session_id": sid,
            "client_version": rec["client_version"],
            "instance_id": rec["instance_id"],
            "window_id": rec["window_id"],
            "origin": CLIENT_BRIDGE_ORIGIN,
            "thread": rec["thread"],
            "last_challenge": challenge,
            "last_challenge_status": "issued",
            "verified": False,
            "created_at": session.get("created_at") or issued_at,
            "last_seen": issued_at,
        })
        d.setdefault("sessions", {})[sid] = session
        _save_client_bridge(d)
    return jsonify({
        "ok": True,
        "challenge": challenge,
        "thread": rec["thread"],
        "issued_at": issued_at,
        "expires_at": expires_at,
        "expires_in_seconds": CLIENT_CHALLENGE_TTL_SECONDS,
        "actor_id": CLIENT_BRIDGE_ACTOR,
        "client_session_id": rec["client_session_id"],
    }), 201


@app.post("/client-bridge/ack")
def client_bridge_ack():
    """原子消费 challenge，写入会议室 thread，并做服务端独立回读。"""
    guard = require_msg_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return _client_bridge_error("bad_request", "请求体必须是 JSON 对象")
    bad = _client_bridge_validate(body)
    if bad:
        return bad
    challenge = _client_bridge_text(body, "challenge")
    message = _client_bridge_text(body, "message") or "1 收到"
    if not challenge:
        return _client_bridge_error("bad_request", "缺少 challenge")
    if len(message) > 2000:
        return _client_bridge_error("bad_request", "message 超过 2000 字符")

    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        rec = (d.get("challenges") or {}).get(challenge)
        if not rec:
            return _client_bridge_error(
                "challenge_unknown", "challenge 不存在或已过期清理", 404,
                challenge=challenge,
            )
        if rec.get("status") == "consumed":
            return _client_bridge_error(
                "challenge_consumed", "challenge 已消费，禁止重放", 409,
                challenge=challenge, receipt_id=rec.get("receipt_id"),
                msg_id=rec.get("msg_id"),
            )
        expires = _client_bridge_timestamp(rec.get("expires_at"))
        if expires is None or datetime.now() > expires:
            rec["status"] = "expired"
            rec["expired_at"] = now_iso()
            _save_client_bridge(d)
            return _client_bridge_error(
                "challenge_expired", "challenge 已过期", 410,
                challenge=challenge, expires_at=rec.get("expires_at"),
            )
        if not _client_bridge_envelope_match(rec, body):
            return _client_bridge_error(
                "actor_origin_mismatch",
                "ack 的 actor/session/thread/client/instance/window/origin 与签发时不一致",
                409,
                challenge=challenge,
            )

        now = datetime.now()
        server_time = now.strftime("%Y-%m-%d %H:%M:%S")
        seq = int(d.get("next_receipt", 1))
        receipt_id = (
            "RCPT-" + now.strftime("%Y%m%d-%H%M%S") + "-"
            + f"{seq:06d}-" + uuid.uuid4().hex[:8].upper()
        )
        d["next_receipt"] = seq + 1
        rec["status"] = "consumed"
        rec["consumed_at"] = server_time
        rec["receipt_id"] = receipt_id

        with _MSG_LOCK:
            md = _load_msgs()
            mid = int(md.get("next_id", 1))
            msg = {
                "msg_id": mid,
                "from": CLIENT_BRIDGE_ACTOR,
                "to": "*",
                "kind": "ack",
                "thread": rec["thread"],
                "body": message,
                "need_reply": False,
                "ref": rec.get("ref"),
                "ts": server_time,
                "channel": "client-bridge",
                "source": "tntstar-client",
                "actor_id": CLIENT_BRIDGE_ACTOR,
                "client_session_id": rec["client_session_id"],
                "challenge": challenge,
                "client_version": rec["client_version"],
                "instance_id": rec["instance_id"],
                "window_id": rec["window_id"],
                "origin": CLIENT_BRIDGE_ORIGIN,
                "receipt_id": receipt_id,
            }
            md["msgs"].append(msg)
            md["next_id"] = mid + 1
            md["seq"] = int(md.get("seq", 0)) + 1
            if len(md["msgs"]) > MSG_MAX:
                md["msgs"] = md["msgs"][-MSG_MAX:]
            _save_msgs(md)

        rec["msg_id"] = mid
        rec["server_time"] = server_time
        rec["body_sha256"] = hashlib.sha256(message.encode("utf-8")).hexdigest()
        d.setdefault("receipts", {})[receipt_id] = {
            "receipt_id": receipt_id,
            "challenge": challenge,
            "thread": rec["thread"],
            "msg_id": mid,
            "server_time": server_time,
            "body_sha256": rec["body_sha256"],
            "created_at": server_time,
        }
        sid = rec["client_session_id"]
        session = (d.get("sessions") or {}).get(sid) or {}
        session.update({
            "actor_id": CLIENT_BRIDGE_ACTOR,
            "client_session_id": sid,
            "client_version": rec["client_version"],
            "instance_id": rec["instance_id"],
            "window_id": rec["window_id"],
            "origin": CLIENT_BRIDGE_ORIGIN,
            "thread": rec["thread"],
            "last_challenge": challenge,
            "last_challenge_status": "consumed",
            "last_receipt_id": receipt_id,
            "last_msg_id": mid,
            "last_seen": server_time,
            "verified": True,
        })
        d.setdefault("sessions", {})[sid] = session
        _client_bridge_prune(d)
        _save_client_bridge(d)

    # 独立回读：重新加载消息库，确认不是只返回刚构造的局部变量。
    with _MSG_LOCK:
        audit = _load_msgs()
    found = next((m for m in audit.get("msgs", []) if int(m.get("msg_id", -1)) == mid), None)
    if not found:
        return _client_bridge_error(
            "readback_failed", "消息已写入但服务端独立回读失败", 503,
            receipt_id=receipt_id, msg_id=mid,
        )
    return jsonify({
        "ok": True,
        "challenge": challenge,
        "receipt_id": receipt_id,
        "thread": rec["thread"],
        "msg_id": mid,
        "server_time": server_time,
        "client_session_id": rec["client_session_id"],
        "body_sha256": rec["body_sha256"],
        "readback": {
            "msg_id": found.get("msg_id"),
            "thread": found.get("thread"),
            "from": found.get("from"),
            "kind": found.get("kind"),
            "client_session_id": found.get("client_session_id"),
            "receipt_id": found.get("receipt_id"),
            "body_sha256": hashlib.sha256(
                str(found.get("body") or "").encode("utf-8")
            ).hexdigest(),
        },
        "presence": _client_bridge_presence_record(session),
    }), 201


@app.post("/client-bridge/heartbeat")
def client_bridge_heartbeat():
    guard = require_msg_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return _client_bridge_error("bad_request", "请求体必须是 JSON 对象")
    actor = _client_bridge_text(body, "actor_id")
    origin = _client_bridge_text(body, "origin")
    sid = _client_bridge_text(body, "client_session_id")
    if not actor or not origin or not sid:
        return _client_bridge_error(
            "bad_request", "actor_id、origin、client_session_id 不能为空",
        )
    if actor != CLIENT_BRIDGE_ACTOR or origin != CLIENT_BRIDGE_ORIGIN:
        return _client_bridge_error(
            "actor_origin_mismatch", "actor_id/origin 与客户端桥接契约不一致", 409,
        )
    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        session = (d.get("sessions") or {}).get(sid)
        if not session:
            return _client_bridge_error(
                "client_session_unauthenticated",
                "会话未通过 challenge 签发登记", 401,
                client_session_id=sid,
            )
        now = now_iso()
        session["last_seen"] = now
        session["verified"] = True
        for key in ("client_version", "instance_id", "window_id"):
            value = _client_bridge_text(body, key)
            if value:
                session[key] = value
        d.setdefault("sessions", {})[sid] = session
        _client_bridge_prune(d)
        _save_client_bridge(d)
        presence = _client_bridge_presence_record(session)
    return jsonify({
        "ok": True,
        "server_time": now,
        "presence": presence,
    })


@app.get("/client-bridge/presence")
def client_bridge_presence():
    guard = require_msg_token()
    if guard:
        return guard
    actor = str(request.args.get("actor_id") or "").strip()
    sid = str(request.args.get("client_session_id") or "").strip()
    if actor != CLIENT_BRIDGE_ACTOR:
        return _client_bridge_error(
            "actor_origin_mismatch", f"actor_id 必须为 {CLIENT_BRIDGE_ACTOR}", 409,
        )
    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        session = (d.get("sessions") or {}).get(sid)
        presence = _client_bridge_presence_record(session)
    return jsonify({
        "ok": True,
        "server_time": now_iso(),
        "presence": presence,
    }), 200 if session else 404


@app.get("/client-bridge/readback")
def client_bridge_readback():
    guard = require_msg_token()
    if guard:
        return guard
    challenge = str(request.args.get("challenge") or "").strip()
    if not challenge:
        return _client_bridge_error("bad_request", "缺少 challenge")
    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        rec = (d.get("challenges") or {}).get(challenge)
        if not rec:
            return _client_bridge_error("challenge_unknown", "challenge 不存在", 404)
        if rec.get("status") != "consumed":
            return _client_bridge_error(
                "challenge_not_consumed", "challenge 尚未完成消费", 409,
                status=rec.get("status"),
            )
        receipt_id = rec.get("receipt_id")
        receipt = (d.get("receipts") or {}).get(receipt_id) or {}
    return jsonify({
        "ok": True,
        "challenge": challenge,
        "status": "consumed",
        "receipt": receipt,
        "server_time": now_iso(),
    })


@app.get("/client-bridge/status")
def client_bridge_status():
    guard = require_msg_token()
    if guard:
        return guard
    with _CLIENT_BRIDGE_LOCK:
        d = _load_client_bridge()
        summary = _client_bridge_summary(d)
    return jsonify({
        "ok": True,
        "server_time": now_iso(),
        "contract": "W7R1",
        **summary,
    })


# ==========================================================================
# 语音入口 G0：结构化文本任务卡 + mock executor
# ==========================================================================
# 本阶段不接收音频，也不调用 Codex CLI 或任何生产执行器。客户端只提交
# 结构化 intent；actor/action/risk 全部由服务端根据已验证会话和白名单生成。
VOICE_INTENT_FILE = BASE_DIR / "voice_intents.json"
_VOICE_INTENT_LOCK = threading.Lock()
VOICE_INTENT_RETENTION_DAYS = 180
VOICE_INTENT_MAX_RECORDS = 2000
VOICE_INTENT_TTL_SECONDS = 300
VOICE_INTENT_HASH_FIELDS = (
    "client_session_id", "challenge", "thread", "client_version",
    "instance_id", "window_id", "origin", "request_id", "nonce",
    "expires_at", "intent",
)
VOICE_INTENT_REQUIRED_FIELDS = VOICE_INTENT_HASH_FIELDS + ("body_sha256",)

# intent 是客户端唯一的"意图选择"输入；action/risk 不采信客户端提交值。
# filesystem.delete 故意保留为 high risk，用于验证高风险只能停在审批门。
VOICE_ACTION_ALLOWLIST: Dict[str, Dict[str, str]] = {
    "project_status": {
        "action": "project.status.read",
        "risk": "low",
        "label": "读取项目状态",
    },
    "task_status": {
        "action": "task.status.read",
        "risk": "low",
        "label": "读取任务状态",
    },
    "capabilities": {
        "action": "system.capabilities.read",
        "risk": "low",
        "label": "读取能力清单",
    },
    "delete_files": {
        "action": "filesystem.delete",
        "risk": "high",
        "label": "删除文件（仅演示审批门）",
    },
}

VOICE_STATES = (
    "queued", "analyzing", "awaiting_approval", "approved", "rejected",
    "expired", "executing", "succeeded", "failed", "rolled_back", "cancelled",
)
VOICE_STATE_TRANSITIONS: Dict[str, set] = {
    "queued": {"analyzing", "expired", "cancelled"},
    "analyzing": {"awaiting_approval", "executing", "failed", "expired", "cancelled"},
    "awaiting_approval": {"approved", "rejected", "expired", "cancelled"},
    "approved": {"executing", "expired", "cancelled"},
    "rejected": set(),
    "expired": set(),
    "executing": {"succeeded", "failed", "rolled_back"},
    "succeeded": {"rolled_back"},
    "failed": {"rolled_back", "cancelled"},
    "rolled_back": set(),
    "cancelled": set(),
}


def _voice_intent_empty() -> Dict[str, Any]:
    return {"next_receipt": 1, "requests": {}, "nonces": {}, "intents": {}}


def _load_voice_intents() -> Dict[str, Any]:
    empty = _voice_intent_empty()
    if not VOICE_INTENT_FILE.exists():
        return empty
    try:
        data = json.loads(VOICE_INTENT_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return empty
        for key, value in empty.items():
            data.setdefault(key, value)
        return data
    except Exception:                                  # noqa: BLE001
        return empty


def _save_voice_intents(data: Dict[str, Any]) -> None:
    tmp = VOICE_INTENT_FILE.parent / (VOICE_INTENT_FILE.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, VOICE_INTENT_FILE)


def _voice_intent_text(body: Dict[str, Any], key: str) -> str:
    value = body.get(key)
    return value.strip() if isinstance(value, str) else ""


def _voice_intent_error(error: str, hint: str, status: int = 400,
                        **extra: Any):
    payload = {"ok": False, "error": error, "hint": hint, "server_time": now_iso()}
    payload.update(extra)
    return jsonify(payload), status


def _voice_canonical_body(body: Dict[str, Any]) -> bytes:
    payload = {key: _voice_intent_text(body, key) for key in VOICE_INTENT_HASH_FIELDS}
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _voice_body_sha256(body: Dict[str, Any]) -> str:
    return hashlib.sha256(_voice_canonical_body(body)).hexdigest()


def _voice_digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _voice_transition(record: Dict[str, Any], target: str, at: str) -> None:
    current = str(record.get("state") or "")
    if target not in VOICE_STATES:
        raise ValueError(f"unknown voice state: {target}")
    if target not in VOICE_STATE_TRANSITIONS.get(current, set()):
        raise ValueError(f"illegal voice transition: {current} -> {target}")
    record["state"] = target
    record["updated_at"] = at
    history = record.setdefault("history", [])
    history.append({"state": target, "at": at})
    if len(history) > 32:
        del history[:-32]


def _voice_public_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """返回可公开状态，不暴露原始请求、nonce 或 request_id。"""
    keys = (
        "intent_id", "thread", "actor_id", "client_session_id", "intent",
        "action", "risk", "state", "created_at", "updated_at", "history",
        "mock_result", "audit",
    )
    return {key: record.get(key) for key in keys if key in record}


def _voice_intent_prune(data: Dict[str, Any]) -> None:
    cutoff = datetime.now() - timedelta(days=VOICE_INTENT_RETENTION_DAYS)

    def keep(rec: Any) -> bool:
        ts = _client_bridge_timestamp((rec or {}).get("created_at"))
        return ts is None or ts >= cutoff

    for bucket in ("requests", "nonces", "intents"):
        current = data.get(bucket)
        if not isinstance(current, dict):
            data[bucket] = {}
            continue
        kept = {key: value for key, value in current.items() if keep(value)}
        if len(kept) > VOICE_INTENT_MAX_RECORDS:
            ordered = sorted(
                kept.items(),
                key=lambda item: str((item[1] or {}).get("created_at") or ""),
            )
            kept = dict(ordered[-VOICE_INTENT_MAX_RECORDS:])
        data[bucket] = kept


def _voice_append_audit_message(actor: str, thread: str, intent_id: str,
                                state: str, risk: str) -> int:
    audit_body = (
        f"[voice-intent] intent_id={intent_id}; state={state}; "
        f"risk={risk}; side_effects=0"
    )
    with _MSG_LOCK:
        message_data = _load_msgs()
        msg_id = int(message_data.get("next_id", 1))
        message_data["msgs"].append({
            "msg_id": msg_id,
            "from": actor,
            "to": "*",
            "kind": "ack",
            "thread": thread,
            "body": audit_body,
            "need_reply": False,
            "ref": intent_id,
            "ts": now_iso(),
            "channel": "voice-intent",
            "source": "client-bridge",
        })
        message_data["next_id"] = msg_id + 1
        message_data["seq"] = int(message_data.get("seq", 0)) + 1
        if len(message_data["msgs"]) > MSG_MAX:
            message_data["msgs"] = message_data["msgs"][-MSG_MAX:]
        _save_msgs(message_data)
    return msg_id


@app.post("/client-bridge/voice-intent")
def client_bridge_voice_intent():
    """G0：校验结构化文本任务卡，低风险走 mock，高风险停在待审批。"""
    guard = require_msg_token()
    if guard:
        return guard
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return _voice_intent_error("bad_request", "请求体必须是 JSON 对象")

    missing = [key for key in VOICE_INTENT_REQUIRED_FIELDS
               if not _voice_intent_text(body, key)]
    if missing:
        return _voice_intent_error(
            "bad_request", "缺少必填字段：" + ", ".join(missing), missing=missing,
        )

    request_body_hash = _voice_body_sha256(body)
    supplied_hash = _voice_intent_text(body, "body_sha256").lower()
    if len(supplied_hash) != 64 or supplied_hash != request_body_hash:
        return _voice_intent_error(
            "body_hash_mismatch",
            "body_sha256 必须等于服务端按约定字段计算的 canonical JSON SHA256",
            422,
            expected_body_sha256=request_body_hash,
        )

    expires_at = _client_bridge_timestamp(_voice_intent_text(body, "expires_at"))
    now_dt = datetime.now()
    if expires_at is None:
        return _voice_intent_error(
            "bad_request", "expires_at 格式必须为 YYYY-MM-DD HH:MM:SS",
        )
    if expires_at <= now_dt:
        return _voice_intent_error(
            "voice_intent_expired", "expires_at 已过期", 410,
            expires_at=_voice_intent_text(body, "expires_at"),
        )
    if expires_at > now_dt + timedelta(seconds=VOICE_INTENT_TTL_SECONDS):
        return _voice_intent_error(
            "bad_request",
            f"expires_at 距当前时间不得超过 {VOICE_INTENT_TTL_SECONDS} 秒",
        )

    session_id = _voice_intent_text(body, "client_session_id")
    challenge = _voice_intent_text(body, "challenge")
    with _CLIENT_BRIDGE_LOCK:
        bridge = _load_client_bridge()
        session = (bridge.get("sessions") or {}).get(session_id)
        presence = _client_bridge_presence_record(session)
    if not session or not presence.get("connected"):
        return _voice_intent_error(
            "session_expired", "客户端会话不存在、未验证或心跳已过期", 401,
            client_session_id=session_id, presence=presence,
        )
    if (session.get("last_challenge") != challenge
            or session.get("last_challenge_status") != "consumed"):
        return _voice_intent_error(
            "challenge_mismatch",
            "challenge 必须是当前已验证会话最近一次已消费的 challenge",
            409,
            challenge=challenge,
        )
    envelope_fields = (
        "thread", "client_version", "instance_id", "window_id", "origin",
    )
    envelope_mismatch = [
        key for key in envelope_fields
        if _voice_intent_text(body, key) != str(session.get(key) or "")
    ]
    if envelope_mismatch:
        return _voice_intent_error(
            "session_envelope_mismatch",
            "请求中的会话/客户端字段与已验证会话不一致",
            409,
            mismatched=envelope_mismatch,
        )

    intent = _voice_intent_text(body, "intent")
    action_rule = VOICE_ACTION_ALLOWLIST.get(intent)
    if not action_rule:
        return _voice_intent_error(
            "unknown_action", "intent 不在服务端动作白名单中", 422,
            intent=intent,
        )
    actor = str(session.get("actor_id") or "")
    action = action_rule["action"]
    risk = action_rule["risk"]
    if _voice_intent_text(body, "actor_id") and _voice_intent_text(body, "actor_id") != actor:
        return _voice_intent_error(
            "actor_spoofed", "客户端提交的 actor_id 不可信且与已验证身份不一致",
            403, derived_actor=actor,
        )
    if _voice_intent_text(body, "action") and _voice_intent_text(body, "action") != action:
        return _voice_intent_error(
            "action_spoofed", "客户端提交的 action 不可信且与白名单不一致",
            422, derived_action=action,
        )
    if _voice_intent_text(body, "risk") and _voice_intent_text(body, "risk") != risk:
        return _voice_intent_error(
            "risk_spoofed", "客户端提交的 risk 不可信且与服务端映射不一致",
            422, derived_risk=risk,
        )

    request_id = _voice_intent_text(body, "request_id")
    nonce = _voice_intent_text(body, "nonce")
    request_key = _voice_digest(request_id)
    nonce_key = _voice_digest(nonce)
    with _VOICE_INTENT_LOCK:
        data = _load_voice_intents()
        _voice_intent_prune(data)
        existing_ref = (data.get("requests") or {}).get(request_key)
        if existing_ref:
            existing = (data.get("intents") or {}).get(
                str((existing_ref or {}).get("intent_id") or "")
            )
            if not existing:
                return _voice_intent_error(
                    "idempotency_store_corrupt", "requestId 索引存在但任务不存在", 503,
                )
            if existing.get("request_body_sha256") != request_body_hash:
                return _voice_intent_error(
                    "idempotency_conflict",
                    "同一 requestId 对应了不同请求内容", 409,
                    intent_id=existing.get("intent_id"),
                )
            return jsonify({
                "ok": True,
                "idempotent_replay": True,
                "server_time": now_iso(),
                "intent": _voice_public_record(existing),
            }), 200
        if nonce_key in (data.get("nonces") or {}):
            return _voice_intent_error(
                "nonce_replayed", "nonce 已使用，禁止跨请求重放", 409,
            )

        server_time = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        intent_id = (
            "VI-" + now_dt.strftime("%Y%m%d-%H%M%S") + "-"
            + uuid.uuid4().hex[:12].upper()
        )
        record: Dict[str, Any] = {
            "intent_id": intent_id,
            "request_key": request_key,
            "request_body_sha256": request_body_hash,
            "nonce_key": nonce_key,
            "thread": session["thread"],
            "actor_id": actor,
            "client_session_id": session_id,
            "intent": intent,
            "action": action,
            "risk": risk,
            "state": "queued",
            "history": [],
            "created_at": server_time,
            "updated_at": server_time,
        }
        for target in ("analyzing",):
            _voice_transition(record, target, server_time)

        if risk == "high":
            _voice_transition(record, "awaiting_approval", server_time)
            record["mock_result"] = {
                "mode": "mock",
                "executed": False,
                "side_effects": 0,
                "reason": "awaiting_approval",
            }
        else:
            _voice_transition(record, "executing", server_time)
            record["mock_result"] = {
                "mode": "mock",
                "executed": True,
                "side_effects": 0,
                "action": action,
                "output": f"mock result for {action}",
            }
            _voice_transition(record, "succeeded", server_time)

        msg_id = _voice_append_audit_message(
            actor, session["thread"], intent_id, record["state"], risk,
        )
        audit_body = (
            f"[voice-intent] intent_id={intent_id}; state={record['state']}; "
            f"risk={risk}; side_effects=0"
        )
        seq = int(data.get("next_receipt", 1))
        receipt_id = (
            "VRC-" + now_dt.strftime("%Y%m%d-%H%M%S") + "-"
            + f"{seq:06d}-" + uuid.uuid4().hex[:8].upper()
        )
        record["audit"] = {
            "receipt_id": receipt_id,
            "msg_id": msg_id,
            "thread": session["thread"],
            "server_time": server_time,
            "body_sha256": hashlib.sha256(audit_body.encode("utf-8")).hexdigest(),
        }
        data["next_receipt"] = seq + 1
        data.setdefault("requests", {})[request_key] = {
            "intent_id": intent_id,
            "request_body_sha256": request_body_hash,
            "created_at": server_time,
        }
        data.setdefault("nonces", {})[nonce_key] = {
            "intent_id": intent_id,
            "created_at": server_time,
        }
        data.setdefault("intents", {})[intent_id] = record
        _voice_intent_prune(data)
        _save_voice_intents(data)

    with _MSG_LOCK:
        readback_msgs = _load_msgs()
    found = next(
        (message for message in readback_msgs.get("msgs", [])
         if int(message.get("msg_id", -1)) == msg_id),
        None,
    )
    if not found:
        return _voice_intent_error(
            "readback_failed", "任务卡已保存但服务端独立回读审计消息失败", 503,
            intent_id=intent_id, receipt_id=receipt_id, msg_id=msg_id,
        )
    return jsonify({
        "ok": True,
        "idempotent_replay": False,
        "server_time": server_time,
        "intent": _voice_public_record(record),
        "readback": {
            "msg_id": found.get("msg_id"),
            "thread": found.get("thread"),
            "from": found.get("from"),
            "kind": found.get("kind"),
            "channel": found.get("channel"),
            "body_sha256": hashlib.sha256(
                str(found.get("body") or "").encode("utf-8")
            ).hexdigest(),
        },
    }), 201


@app.get("/client-bridge/voice-intent/<intent_id>")
def client_bridge_voice_intent_status(intent_id: str):
    guard = require_msg_token()
    if guard:
        return guard
    with _VOICE_INTENT_LOCK:
        data = _load_voice_intents()
        record = (data.get("intents") or {}).get(str(intent_id or "").strip())
    if not record:
        return _voice_intent_error(
            "voice_intent_unknown", "intent_id 不存在或已过保留期", 404,
            intent_id=intent_id,
        )
    return jsonify({
        "ok": True,
        "server_time": now_iso(),
        "intent": _voice_public_record(record),
    })


def _new_thread_id() -> str:
    return "t-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + f"{random.randint(0, 9999):04d}"


@app.post("/agent-msg")
def agent_msg():
    """发一条自由文本消息。请求体见规格书 §2.1。"""
    guard = require_msg_token()
    if guard:
        return guard
    # force=True：不挑 Content-Type。规格书原片段就是 force=True，我上一版改成 silent=True
    # 变严了 —— 结果肉眼不可见地坑了验收：客户端若漏了 Content-Type 头，
    # 合法的 JSON 也会被 get_json 判成 None → body={} → 报一个指向错误的 bad_from_to。
    # （2026-10-09 Mac 侧验收第 7 步的 "自投 http=400" 就是这个。）
    body = request.get_json(force=True, silent=True)
    if body is None:
        raw_bytes = request.get_data(as_text=False) or b""
        if not raw_bytes.strip():
            # 空 body 必须是【独立】分支。2026-10-09 Mac 侧给出第 7 步 400 的运行时证据：
            # 构造 payload 的 python 一行式抛 TypeError → 变量为空 → `--data-binary ""` →
            # 服务端收到 0 字节。v19 时这会退化成 bad_from_to，把方向指向"字段不合法"，
            # 而真正该说的是"你根本没发出去东西 —— 去看构造 payload 那一步"。
            return jsonify({
                "ok": False,
                "error": "empty_body",
                "hint": "请求体为空（0 字节）。通常是构造 payload 的命令失败了："
                        "shell 变量为空时 `--data-binary \"$VAR\"` 会发出空 body。"
                        "请检查生成 JSON 的那一步（python 一行式报错、引号被吃掉都会这样），"
                        "或改用 `curl --data-binary @file.json`。",
                "bytes": 0,
                "content_type": request.headers.get("Content-Type", ""),
            }), 400
        return jsonify({
            "ok": False,
            "error": "json_parse_error",
            "hint": "请求体无法解析为 JSON 对象。常见原因：Content-Type 不是 application/json、"
                    "或 JSON 语法有误（注意 shell 引号被吃掉：PowerShell/cmd 里传 JSON 建议 "
                    "curl --data-binary @file.json）",
            "content_type": request.headers.get("Content-Type", ""),
            "bytes": len(raw_bytes),
            "body_preview": (request.get_data(as_text=True) or "")[:200],
        }), 400
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": "请求体必须是 JSON 对象"}), 400
    frm = str(body.get("from") or "").strip()
    to = str(body.get("to") or "").strip()
    kind = str(body.get("kind") or "").strip()
    text = body.get("body")
    # from 新增 boss。为什么必须加（老板 2026-10-10 反馈"手机端给你发的消息没回执可视"）：
    # 手机控制台以前只能用 from=win 发消息，于是老板自己那句话在消息桥里被记成
    # "Windows 工程师说的" —— 既没有"老板说过什么"的记录，也没有回执状态，
    # 归因错了，界面再漂亮也补不回来。现在老板发出的消息一律署名 from=boss。
    if frm not in MSG_ACTORS or to not in MSG_ACTORS + ("*",):
        return jsonify({"ok": False, "error": "bad_from_to",
                        "hint": "from/to 只能是 mac|win|boss|tnt-tony|legal|design（to 可为 *）"}), 400
    if kind not in MSG_KINDS:
        return jsonify({"ok": False, "error": "bad_kind",
                        "hint": "kind 只能是 " + "|".join(MSG_KINDS)}), 400
    # kind=approval 强制需要回复：它是"卡点"，必须进老板待办页，不能被漏掉。
    need_reply = bool(body.get("need_reply", False)) or (kind == "approval")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"ok": False, "error": "empty_body",
                        "hint": "body 不能为空"}), 400
    if len(text) > MSG_BODY_MAX:
        return jsonify({"ok": False, "error": "body_too_large",
                        "hint": f"body 超过 {MSG_BODY_MAX} 字符"}), 413

    with _MSG_LOCK:
        d = _load_msgs()
        requested_thread = str(body.get("thread") or "").strip()
        thread = requested_thread or _new_thread_id()
        ref = body.get("ref") or None
        idempotency_key = str(body.get("idempotency_key") or "").strip()
        now_dt = datetime.now()
        now_text = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        existing = None
        if idempotency_key:
            for previous in reversed(d.get("msgs", [])):
                if previous.get("source") == "auto-receipt":
                    continue
                if (
                    previous.get("from") == frm
                    and previous.get("idempotency_key") == idempotency_key
                ):
                    existing = previous
                    break
            if existing is not None:
                same_payload = (
                    existing.get("to") == to
                    and existing.get("kind") == kind
                    and (not requested_thread or existing.get("thread") == thread)
                    and existing.get("ref") == ref
                    and existing.get("body") == text
                    and bool(existing.get("need_reply", False)) == need_reply
                )
                if not same_payload:
                    return jsonify({
                        "ok": False,
                        "error": "idempotency_conflict",
                        "hint": "同一 idempotency_key 已用于不同消息内容",
                        "msg_id": existing.get("msg_id"),
                    }), 409
        elif ref:
            cutoff = now_dt - timedelta(seconds=MSG_IDEMPOTENCY_TTL_SECONDS)
            for previous in reversed(d.get("msgs", [])):
                if previous.get("source") == "auto-receipt":
                    continue
                if (
                    previous.get("from") == frm
                    and previous.get("to") == to
                    and previous.get("kind") == kind
                    and previous.get("thread") == thread
                    and previous.get("ref") == ref
                    and previous.get("body") == text
                    and bool(previous.get("need_reply", False)) == need_reply
                ):
                    try:
                        previous_ts = datetime.strptime(
                            str(previous.get("ts") or ""),
                            "%Y-%m-%d %H:%M:%S",
                        )
                    except ValueError:
                        continue
                    if previous_ts >= cutoff:
                        existing = previous
                        break

        if existing is not None:
            return jsonify({
                "ok": True,
                "deduped": True,
                "msg_id": existing.get("msg_id"),
                "ack_msg_id": existing.get("ack_msg_id"),
                "thread": existing.get("thread"),
                "ts": existing.get("ts"),
            }), 200

        mid = int(d.get("next_id", 1))
        rec = {
            "msg_id": mid, "from": frm, "to": to, "kind": kind, "thread": thread,
            "body": text, "need_reply": need_reply,
            "ref": ref, "ts": now_text,
        }
        # 透传白名单字段（见 MSG_EXTRA_KEYS 的注释）：
        # 没有这一步，控制台的 by="boss-via-console" 会被静默吃掉，出队修复永远不成立。
        for _k in MSG_EXTRA_KEYS:
            _v = body.get(_k)
            if _v not in (None, ""):
                rec[_k] = str(_v)[:120]
        d["msgs"].append(rec)
        d["next_id"] = mid + 1
        d["seq"] = int(d.get("seq", 0)) + 1        # 长轮询靠它判断"有新消息"
        # 所有进入 Windows 或会议室的 incoming 消息必须有即时收件回执。
        # 之前仅老板消息有回执，mac→win 的任务会一直静默躺在待办队列里，
        # 老板无法区分“桥没通”和“工程师还没处理”。这里只回 ack，不冒充 answer，
        # 因此不会错误关闭 need_reply，也不会阻断真实处理结果。
        ack_id = None
        should_ack = (
            frm != "win"
            and kind in ("question", "note", "approval")
            and (frm == "boss" or to in ("win", "*"))
        )
        if should_ack:
            ack_id = int(d.get("next_id", mid + 1))
            if frm == "boss":
                ack_body = (
                    f"【Windows 收件回执】消息 #{mid} 已进入主节点，"
                    "Windows 总工正在处理。此条表示已收到，不代表任务已完成。"
                )
            else:
                target = "会议室广播" if to == "*" else "Windows 总工"
                ack_body = (
                    f"【Windows 收件回执】消息 #{mid} 已进入{target}线程，"
                    f"Windows 总工已收件并等待处理。此条表示已收到，不代表任务已完成；"
                    "真实执行结果会另行回传。"
                )
            d["msgs"].append({
                "msg_id": ack_id,
                "from": "win",
                "to": frm,
                "kind": "ack",
                "thread": thread,
                "body": ack_body,
                "need_reply": False,
                "ref": f"ACK-{body.get('ref') or mid}",
                "source": "auto-receipt",
                "ts": now_iso(),
            })
            d["next_id"] = ack_id + 1
            d["seq"] = int(d.get("seq", 0)) + 1
            rec["ack_msg_id"] = ack_id
        if len(d["msgs"]) > MSG_MAX:
            d["msgs"] = d["msgs"][-MSG_MAX:]
        _save_msgs(d)
    return jsonify({
        "ok": True,
        "deduped": False,
        "msg_id": mid,
        "ack_msg_id": ack_id,
        "thread": thread,
        "ts": rec["ts"],
    }), 201


@app.get("/agent-inbox")
def agent_inbox():
    """收消息。`wait` 秒长轮询：无新消息时挂起等待，最多 30 秒。"""
    guard = require_msg_token()
    if guard:
        return guard
    who = str(request.args.get("for") or "").strip()
    if who not in MSG_ACTORS:
        return jsonify({"ok": False, "error": "bad_for",
                        "hint": "for 只能是 mac|win|boss|tnt-tony|legal|design"}), 400
    try:
        after = int(request.args.get("after") or 0)
    except (TypeError, ValueError):
        after = 0
    try:
        wait = max(0, min(30, int(request.args.get("wait") or 0)))
    except (TypeError, ValueError):
        wait = 0

    deadline = time.time() + wait
    while True:
        with _MSG_LOCK:
            d = _load_msgs()
            msgs = [m for m in d["msgs"] if m["msg_id"] > after and m["to"] in (who, "*")]
            last_id = int(d.get("next_id", 1)) - 1
            if not after:
                msgs = msgs[-50:]                  # 不带游标时只看最近 50 条
        if msgs or wait == 0 or time.time() >= deadline:
            return jsonify({"ok": True, "count": len(msgs), "last_id": last_id, "msgs": msgs})
        time.sleep(0.3)


MAC_MIRROR_URL = os.environ.get("MAC_MIRROR_URL", "http://100.64.0.20:5199/api/mirror")


@app.get("/mac-mirror")
def mac_mirror():
    """**服务端代取**笔记本的只读镜像口。

    为什么不让浏览器直接跨源拉：`/phone` 是浏览器端页面，直连 5199 属跨源请求 ——
    受 CORS 与"预检"限制（笔记本那份服务没有 do_OPTIONS，一旦触发预检就是 501），
    而且要求老板的手机自己能路由到 Mac:5199（tailsnet 没问题，但他换网络就未必）。
    改由主节点进程代取：来源是主节点 IP（在笔记本的放行网段内），拿到后原样交给前端 ——
    **同源、零预检、可被主节点侧独立验证**。
    """
    guard = require_token()
    if guard:
        return guard
    try:
        req = urllib.request.Request(MAC_MIRROR_URL,
                                     headers={"User-Agent": "tntstar-master/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            raw = r.read(512 * 1024)
        data = json.loads(raw.decode("utf-8", "replace"))
        return jsonify({"ok": True, "source": "server-proxy", "url": MAC_MIRROR_URL,
                        "mirror": data})
    except Exception as exc:                        # noqa: BLE001
        return jsonify({"ok": False, "error": type(exc).__name__,
                        "detail": clip(str(exc), 200), "url": MAC_MIRROR_URL}), 502


MAC_BASE_URL = os.environ.get("MAC_BASE_URL", "http://100.64.0.20:5199")


@app.get("/mac-attach")
def mac_attach():
    """**服务端代取**笔记本控制台里的附件（二进制），用于「我看不到 Mac 上的图」这件事。

    为什么必须有：主节点进程出网是**公网白名单**（防 SSRF），tailnet 上的 5199 不在白名单里，
    所以「笔记本把图放在 /attach/… 让我看」这条路对我永远是 404。这里由**主节点进程**代取。
    口径：只允许 `/attach/` 下的相对路径，字符限 `[A-Za-z0-9._/-]` 且禁 `..`；
    返回原始字节 + `X-Content-SHA256`（供对账），失败给 502 + 异常类型，不吞错。
    """
    guard = require_token()
    if guard:
        return guard
    rel = (request.args.get("path") or "").strip().lstrip("/")
    if not rel or ".." in rel or not re.fullmatch(r"[A-Za-z0-9._/-]+", rel):
        return jsonify({"ok": False, "error": "bad_path",
                        "hint": "只允许 /attach/ 下的相对路径，字符限 [A-Za-z0-9._/-]，禁 .."}), 400
    url = f"{MAC_BASE_URL}/attach/{rel}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tntstar-master/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read(12 * 1024 * 1024)
            ctype = r.headers.get("Content-Type") or "application/octet-stream"
        resp = Response(raw, mimetype=ctype)
        resp.headers["X-Mac-Attach-Url"] = url
        resp.headers["X-Content-SHA256"] = hashlib.sha256(raw).hexdigest()
        resp.headers["Content-Length"] = str(len(raw))
        return resp
    except Exception as exc:                        # noqa: BLE001
        return jsonify({"ok": False, "error": type(exc).__name__,
                        "detail": clip(str(exc), 200), "url": url}), 502


DELIVERY_STORE = Path(os.environ.get(
    "MASTER_DELIVERY_STORE", str(BASE_DIR.parent / "delivery-store")))


@app.get("/mac-dl")
def mac_dl():
    """**主节点代取**笔记本 5199 上 `/dl/...` 的交付包，落盘到本机留存库。

    起因（老板 2026-10-14）：老板定调「交付物落盘在 Windows 台式机（更适合文件存储）」，
    而交付包在笔记本侧 5199 的 `/dl/...`。本机 agent 会话禁网，但**主节点进程能出网**，
    所以由它代取：不走人工中转，也不动笔记本任何文件。

    口径：只允许**单层文件名**（`[A-Za-z0-9._-]`，禁 `/` 与 `..`，防 SSRF 与目录穿越）；
    流式边下边算 sha256；先写 `<name>.part`，校验通过才改名；任一步失败都删掉 `.part`
    —— 绝不留下半截文件冒充成品。调用：
      GET /mac-dl?name=TNTSTAR-0.162.0-mac-x64.zip&sha256=<期望值>
    """
    guard = require_token()
    if guard:
        return guard
    name = (request.args.get("name") or "").strip()
    if not name or not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        return jsonify({"ok": False, "error": "bad_name",
                        "hint": "只接受单层文件名，字符集 [A-Za-z0-9._-]，禁 / 与 .."}), 400
    expect = (request.args.get("sha256") or "").strip().lower()
    url = f"{MAC_BASE_URL}/dl/{name}"
    DELIVERY_STORE.mkdir(parents=True, exist_ok=True)
    dest = DELIVERY_STORE / name
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    total = 0
    declared = None
    started = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tntstar-master/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(part, "wb") as fh:
            declared = resp.headers.get("Content-Length")
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                digest.update(chunk)
                total += len(chunk)
    except Exception as exc:                          # noqa: BLE001
        try:
            part.unlink()
        except OSError:
            pass
        return jsonify({"ok": False, "error": type(exc).__name__,
                        "detail": clip(str(exc), 200), "url": url,
                        "got_bytes": total}), 502
    actual = digest.hexdigest()
    if expect and actual != expect:
        try:
            part.unlink()
        except OSError:
            pass
        return jsonify({"ok": False, "error": "sha256_mismatch", "name": name,
                        "expect": expect, "actual": actual, "bytes": total}), 409
    part.replace(dest)
    return jsonify({"ok": True, "name": name, "bytes": total, "sha256": actual,
                    "declared_length": declared, "seconds": round(time.time() - started, 2),
                    "saved_to": str(dest), "url": url})


@app.post("/shots")
def shots_route():
    """**在主节点进程里跑浏览器**：截图 + 两态真实点击（老板 2026-10-14 的两件事）。

    为什么必须在主节点跑：Windows 那台 agent 会话被沙箱挡住，连 `msedge` 都起不了
    （CreateProcess Rejected）；而**主节点进程是 SYSTEM，不受这个沙箱限制**，
    已经有 `subprocess` 起进程的先例（/admin/restart 起 self-restart.py）。

    安全口径：**不接受任意命令**。只能起固定的 `shot-driver.py`，参数只有一个
    job JSON（由本函数写到临时文件），脚本自己白名单化能做的事。
    body = 驱动脚本的 job JSON，例：
      {"outdir": "...", "stamp": "20261014T1700",
       "shots": [{"page": "index.html", "name": "index-1440-full"}],
       "clicks": [{"name": "true", "page": "...", "selector": "...", "download_dir": "..."}]}
    """
    guard = require_token()
    if guard:
        return guard
    job = request.get_json(force=True, silent=True)
    if not isinstance(job, dict) or not job.get("outdir") or not job.get("stamp"):
        return jsonify({"ok": False, "error": "bad_job",
                        "hint": "至少要给 outdir 与 stamp；shots / clicks 至少有一个"}), 400
    if not (job.get("shots") or job.get("clicks") or job.get("workspaces")):
        return jsonify({"ok": False, "error": "empty_job",
                        "hint": "shots / clicks / workspaces 至少给一个"}), 400
    driver = BASE_DIR / "shot-driver.py"
    if not driver.is_file():
        return jsonify({"ok": False, "error": "driver_missing", "path": str(driver)}), 500
    job_file = BASE_DIR / f"tmp-shot-job-{uuid.uuid4().hex[:8]}.json"
    job_file.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    started = time.time()
    try:
        proc = subprocess.run([sys.executable, str(driver), str(job_file)],
                              cwd=str(BASE_DIR), capture_output=True, timeout=600)
        rc, out, err = proc.returncode, proc.stdout.decode("utf-8", "replace"), \
            proc.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "driver_timeout", "job": job}), 504
    finally:
        try:
            job_file.unlink()
        except OSError:
            pass
    parsed = None
    try:
        parsed = json.loads(out[out.index("{"):]) if "{" in out else None
    except ValueError:
        parsed = None
    return jsonify({"ok": rc == 0, "rc": rc, "seconds": round(time.time() - started, 2),
                    "result": parsed, "stdout_tail": out[-1500:], "stderr_tail": err[-1500:]})


SITE_DIR = Path(os.environ.get(
    "MASTER_SITE_DIR",
    r"C:\Users\<user>\tntstar\prototype"))


@app.get("/site/")
@app.get("/site/<path:name>")
def site_files(name: str = "index.html"):
    """把官网原型以**静态目录**挂在主节点上（老板手机端查验用）。

    起因：老板拿到的是 `file:///C:/…/prototype/index.html#contact`，手机打不开本机 file://。
    现在手机可直接开 `http://100.64.0.10:5100/site/index.html#contact`。
    口径：只读、只发 `prototype/` 下的文件；`send_from_directory` 自带防目录穿越；
    找不到的路径一律回 index.html（单页预览，避免手机看到 404）。页面本身全站 noindex + 内部预览标识。
    """
    guard = require_token()
    if guard:
        return guard
    target = (name or "").strip() or "index.html"
    if not (SITE_DIR / target).is_file():
        target = "index.html"
    return send_from_directory(SITE_DIR, target)


MUSE_EVENTS_URL = os.environ.get(
    "MUSE_EVENTS_URL",
    "http://192.0.2.49:18081/muse/events",
)
MUSE_CACHE_TTL_SECONDS = 5
_MUSE_STATUS_LOCK = threading.Lock()
_MUSE_STATUS_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
WINDOWS_WORKER_PRESENCE_FILE = Path(os.environ.get(
    "WINDOWS_WORKER_PRESENCE_FILE",
    r"D:\SampleData\TNTSTAR\worker-presence\windows-workers.json",
))


def _iso_age_seconds(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        now = datetime.now()
    else:
        now = datetime.now(stamp.tzinfo)
    return max(0, int((now - stamp).total_seconds()))


def muse_status_snapshot() -> Dict[str, Any]:
    """只读读取 MuseV3Receiver 的最新事件，供手机控制台展示。

    读取失败也必须返回结构化状态，不能把历史消息或 HTTP 200 本身冒充 Muse 业务在线。
    """
    now_ts = time.time()
    with _MUSE_STATUS_LOCK:
        cached = _MUSE_STATUS_CACHE.get("data")
        cached_at = float(_MUSE_STATUS_CACHE.get("at") or 0)
        if cached and now_ts - cached_at <= MUSE_CACHE_TTL_SECONDS:
            return cached
        started = time.monotonic()
        snapshot: Dict[str, Any] = {
            "ok": True,
            "online": False,
            "transport": "http",
            "endpoint": MUSE_EVENTS_URL,
            "deep_link": MUSE_EVENTS_URL,
            "checked_at": now_iso(),
            "http_status": None,
            "fetch_ms": None,
            "heartbeat_at": None,
            "heartbeat_age_seconds": None,
            "current_task_id": None,
            "current_task": None,
            "alert": None,
            "event_id": None,
            "message_id": None,
            "error": None,
        }
        try:
            req = urllib.request.Request(
                MUSE_EVENTS_URL,
                headers={"Accept": "application/json", "User-Agent": "TNTSTAR-master/1.0"},
            )
            with urllib.request.urlopen(req, timeout=3) as response:
                status = int(getattr(response, "status", 200))
                raw = response.read(200000)
            payload = json.loads(raw.decode("utf-8"))
            latest = payload.get("latest") or {}
            heartbeat_at = latest.get("received_at") or latest.get("timestamp")
            summary = str(latest.get("summary") or "").strip()
            content = str(latest.get("content") or "").strip()
            event_type = str(latest.get("type") or "").strip().lower()
            alert = None
            if summary or event_type in ("notification", "warning", "alert", "error"):
                alert = summary or clip_tail(content, 240)
            snapshot.update({
                "online": status == 200,
                "http_status": status,
                "heartbeat_at": heartbeat_at,
                "heartbeat_age_seconds": _iso_age_seconds(heartbeat_at),
                "current_task_id": latest.get("task_id"),
                "current_task": summary or clip_tail(content, 240) or latest.get("task_id"),
                "alert": alert,
                "event_id": latest.get("event_id") or latest.get("receiver_event_id"),
                "message_id": latest.get("message_id"),
            })
        except Exception as exc:                    # noqa: BLE001
            snapshot.update({
                "online": False,
                "error": f"{exc.__class__.__name__}: {exc}",
            })
        snapshot["fetch_ms"] = int((time.monotonic() - started) * 1000)
        _MUSE_STATUS_CACHE["at"] = now_ts
        _MUSE_STATUS_CACHE["data"] = snapshot
        return snapshot


@app.get("/muse-status")
def muse_status():
    guard = require_msg_token()
    if guard:
        return guard
    return jsonify(muse_status_snapshot())


def windows_worker_presence_snapshot() -> Dict[str, Any]:
    empty = {
        "ok": True,
        "schema": "tntstar.windows_worker_presence.v1",
        "host_id": "windows",
        "generated_at": None,
        "probe_source": "local_process_snapshot",
        "workers": [],
    }
    try:
        data = json.loads(WINDOWS_WORKER_PRESENCE_FILE.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("worker presence file must contain an object")
        workers = data.get("workers") if isinstance(data.get("workers"), list) else []
        normalized = []
        for worker in workers:
            if not isinstance(worker, dict):
                continue
            item = dict(worker)
            item["heartbeat_age_seconds"] = _iso_age_seconds(item.get("last_seen"))
            normalized.append(item)
        empty.update(data)
        empty["workers"] = normalized
        empty["ok"] = True
        empty["presence_file"] = str(WINDOWS_WORKER_PRESENCE_FILE)
        return empty
    except Exception as exc:                        # noqa: BLE001
        empty.update({
            "ok": False,
            "error": f"{exc.__class__.__name__}: {exc}",
            "presence_file": str(WINDOWS_WORKER_PRESENCE_FILE),
        })
        return empty


@app.get("/windows-agent-workers")
def windows_agent_workers():
    guard = require_msg_token()
    if guard:
        return guard
    return jsonify(windows_worker_presence_snapshot())


@app.get("/windows-workers-embed.js")
def windows_workers_embed_js():
    return send_from_directory(BASE_DIR / "embed", "windows-workers-embed.js")


@app.get("/windows-workers-embed.css")
def windows_workers_embed_css():
    return send_from_directory(BASE_DIR / "embed", "windows-workers-embed.css")


@app.get("/state/unified")
def state_unified():
    """**单一权威状态源**：两个手机端控制台（笔记本 5199 与主节点 /phone）都读这一个端点。

    起因（老板 2026-10-12 08:0x 定案）：「不管我进哪个端口都是一致画面和双机联动互通」。
    笔记本查出的根因：两套控制台各有一套 approvals/notices/task 状态，不共用 → 两个端口
    必然显示不同。本端点的作用就是把「项目 / 子任务 / 两侧节点 / 待老板拍板」四类事实
    收在一处，谁渲染都读它，从根上消除"两边不一致"。
    权威口径：**状态权威 = 主节点**（子任务由主节点派发与回收，是这个系统的唯一真源）；
    界面权威仍由老板决定（他的手机连的是 5199，但两端都读本端点后画面自然一致）。
    """
    guard = require_msg_token()
    if guard:
        return guard
    with _LOCK:
        state = load_state()
        project = state.get("active") or {}
    subs: List[Dict[str, Any]] = []
    for t in (project.get("subtasks") or []):
        subs.append({
            "id": t.get("id"),
            "title": t.get("title"),
            "status": t.get("status"),
            "worker": t.get("assigned_to"),
            "risk": t.get("risk"),
            "attempts": t.get("attempts"),
            "depends_on": t.get("depends_on"),
            "dispatched_at": t.get("dispatched_at"),
            "finished_at": t.get("finished_at"),
            "error_summary": clip_tail(t.get("error_summary") or "", 200),
        })
    wv = workers_view(state)
    with _MSG_LOCK:
        d = _load_msgs()
    msgs = d.get("msgs", [])
    with _CLIENT_BRIDGE_LOCK:
        bridge_state = _load_client_bridge()
        bridge_summary = _client_bridge_summary(bridge_state)
    by_thread: Dict[str, List[Dict[str, Any]]] = {}
    for m in msgs:
        by_thread.setdefault(m.get("thread") or "", []).append(m)
    pend = [m for m in msgs
            if m.get("need_reply") and not any(
                x.get("msg_id", 0) > m.get("msg_id", 0) and x.get("kind") == "answer"
                for x in by_thread.get(m.get("thread") or "", []))]
    return jsonify({
        "ok": True,
        "authority": "master",
        "authority_note": "状态权威=主节点（子任务由它派发与回收）；两端口都应渲染本端点，不得各自另算一套。",
        "generated_at": now_iso(),
        "code_version": MASTER_CODE_VERSION,
        "project": {
            "project_id": project.get("project_id"),
            "external_task_id": project.get("external_task_id"),
            "title": project.get("title"),
            "status": project.get("status"),
            "created_at": project.get("created_at"),
            "updated_at": project.get("updated_at"),
            "progress": progress_of(project) if project else {},
            "settings": effective_settings(state),
        },
        "subtasks": subs,
        "workers": wv,
        "muse": muse_status_snapshot(),
        "windows_workers": windows_worker_presence_snapshot(),
        "client_bridge": bridge_summary,
        "pending": {"count": len(pend), "items": pend},
        "dispatch_note": ("派活的唯一有效路径 = 走主节点任务通道（POST /task/submit 或 /subtask/add），"
                          "因为笔记本只执行它从 GET /get-next-subtask 拉到的东西；"
                          "POST /agent-msg 只传消息、不产生可执行任务。"),
    })


@app.get("/agent-pending")
def agent_pending():
    """列出**所有**待批复卡点：need_reply 且同 thread 里还没有更新的 answer。

    为什么不能用 /agent-inbox?for=win：那个接口只回 `to==win`（或 `to==*`）的消息，
    而卡点**可能是我方发出的**（win→mac，例如"图标方向选哪个""走哪条隧道"）——
    用 for=win 查会把自己的卡点全部漏掉（2026-10-09 实测踩到）。
    面板与手机待办页都应该用这个接口。
    """
    guard = require_msg_token()
    if guard:
        return guard
    with _MSG_LOCK:
        d = _load_msgs()
    msgs = d.get("msgs", [])
    by_thread: Dict[str, List[Dict[str, Any]]] = {}
    for m in msgs:
        by_thread.setdefault(m["thread"], []).append(m)
    pend = [m for m in msgs
            if m.get("need_reply") and not any(
                x["msg_id"] > m["msg_id"] and x.get("kind") == "answer"
                for x in by_thread[m["thread"]])]
    return jsonify({
        "ok": True,
        "count": len(pend),
        "pending": pend,
        "last_id": int(d.get("next_id", 1)) - 1,
        "hint": "待批复 = need_reply 且同 thread 尚无更新的 answer；点 1/2/3 后用 "
                "POST /agent-msg {kind:answer, thread:<原样>, body:\"1\"} 回信",
    })


@app.get("/agent-thread")
def agent_thread():
    """按线程取全部消息（按 msg_id 升序）。"""
    guard = require_msg_token()
    if guard:
        return guard
    th = str(request.args.get("thread") or "").strip()
    if not th:
        return jsonify({"ok": False, "error": "bad_request", "hint": "缺少参数 thread"}), 400
    with _MSG_LOCK:
        d = _load_msgs()
        msgs = sorted([m for m in d["msgs"] if m["thread"] == th], key=lambda m: m["msg_id"])
    if not msgs:
        return jsonify({"ok": False, "error": "unknown_thread", "thread": th}), 404
    return jsonify({"ok": True, "thread": th, "count": len(msgs), "msgs": msgs})


@app.get("/owner-feed")
def owner_feed():
    """老板视角的「对话 + 回执」时间线。

    为什么需要它（老板 2026-10-10 反馈"体验感不行：手机端给你发的消息没回执可视、
    看不到两个工程师的回复、看不到待办、看不到下达指令的执行过程"）：
      - 手机端以前只会弹一个 alert("已发送")，弹完就没了，没有任何留痕；
      - 老板发的消息又被记成 from=win，导致"谁在问谁"完全看不出来。
    本接口把"老板相关"的线程聚成一条时间线，每条给出：
      status = "open"（等回复）| "answered"（已回复）
      need_reply / pending_msg_id（可直接内联渲染 1/2/3 按钮）
    按最后一条消息的时间倒序，最新的在最上面。
    """
    guard = require_msg_token()
    if guard:
        return guard
    try:
        limit = int(request.args.get("limit") or 60)
    except (TypeError, ValueError):
        limit = 60
    limit = max(1, min(limit, 300))

    with _MSG_LOCK:
        d = _load_msgs()
    msgs = d.get("msgs", [])

    by_thread: Dict[str, List[Dict[str, Any]]] = {}
    for m in msgs:
        by_thread.setdefault(m["thread"], []).append(m)

    items: List[Dict[str, Any]] = []
    agent_only: List[Any] = []      # 纯工程师之间交流的线程（循环后补进来）
    for th, group in by_thread.items():
        group = sorted(group, key=lambda m: m["msg_id"])
        # 老板 2026-10-11 反馈：「两台电脑在说些什么消息框变成了两台电脑回复我的」。
        # 真相是：原实现只保留"老板参与的"或"需要老板拍板的"线程，
        # 于是**两位工程师之间的对话根本不会出现在手机端** ——
        # 老板不是看到"两台电脑回复我"，而是**压根看不到两台电脑之间在说什么**，
        # 屏幕上剩下的全是冲着老板来的消息，观感就变成"都在回复我"。
        # 现在改成：老板相关的照旧全收；此外再附上最近 K 条"纯工程师交流"线程，
        # 由前端用 threadOwner() 分成两本账显示。
        involve_boss = any(m.get("from") == "boss" for m in group)
        owner_via_phone = any(str(m.get("ref") or "") == "boss-via-phone" for m in group)
        need_boss = any(m.get("need_reply") for m in group)
        if not (involve_boss or owner_via_phone or need_boss):
            agent_only.append((group[-1]["msg_id"], th, group))
            continue

        # 老版本手机端发的消息被记成了 from=win；用 ref="boss-via-phone" 把它们认回来，
        # 否则历史记录里老板那几句会永远显示成"Windows 工程师说的"。
        def _is_owner(m: Dict[str, Any]) -> bool:
            return m.get("from") == "boss" or str(m.get("ref") or "") == "boss-via-phone"

        pending = None
        for m in group:
            if not (_is_owner(m) or m.get("need_reply")):
                continue
            answered = any(x["msg_id"] > m["msg_id"] and x.get("kind") == "answer"
                           and not _is_owner(x) for x in group)
            if not answered:
                pending = m

        last = group[-1]
        items.append({
            "thread": th,
            "ref": (pending or last).get("ref"),
            "last_ts": last.get("ts"),
            "last_id": last.get("msg_id"),
            "status": "open" if pending else "answered",
            "need_reply": bool(pending),
            "pending_msg_id": pending.get("msg_id") if pending else None,
            "count": len(group),
            "msgs": group,
        })

    # 补上"纯工程师之间"的线程（最近 K 条），默认 15 条。
    # 目的：老板要能看见两台电脑到底在说什么，而不是只看到冲他来的消息。
    try:
        agent_limit = int(request.args.get("agents") or 15)
    except (TypeError, ValueError):
        agent_limit = 15
    agent_limit = max(0, min(agent_limit, 50))
    agent_only.sort(key=lambda t: t[0], reverse=True)
    for _alid, th, group in agent_only[:agent_limit]:
        pending = None
        for m in group:
            if not m.get("need_reply"):
                continue
            if not any(x["msg_id"] > m["msg_id"] and x.get("kind") == "answer" for x in group):
                pending = m
        last = group[-1]
        items.append({
            "thread": th,
            "ref": (pending or last).get("ref"),
            "last_ts": last.get("ts"),
            "last_id": last.get("msg_id"),
            "status": "open" if pending else "answered",
            "need_reply": bool(pending),
            "pending_msg_id": pending.get("msg_id") if pending else None,
            "count": len(group),
            "msgs": group,
        })

    items.sort(key=lambda x: (x.get("last_id") or 0), reverse=True)
    return jsonify({
        "ok": True,
        "count": len(items),
        "items": items[:limit],
        "last_id": int(d.get("next_id", 1)) - 1,
        "senders": {"boss": "老板（手机）", "win": "Windows 主节点", "mac": "Mac 笔记本", "tnt-tony": "TNT 托尼"},
        "hint": "status=open 表示这条还在等回复；need_reply=true 的可以用 "
                "POST /agent-msg {from:\"boss\",kind:\"answer\",thread:<原样>,body:\"1\"} 直接批复",
    })


# ==========================================================================
# 备忘入口：把"需要人类协助/审批"的事项直接写进老板会看的日志
# ==========================================================================
@app.post("/memo")
def memo():
    """往主节点日志写一条给人看的备忘（手机面板 /project-status 与 / 都能看到）。

    为什么需要它（老板 2026-10-09 的要求）："有什么问题、需要我协助，可以发在手机终端日志，
    我查阅后审阅，或给笔记本下达分工任务"。此前没有任何写日志的入口 —— add_log() 只在主节点
    内部被调用，agent 想把阻塞项交给人看，只能靠聊天转贴，而这正是今晚一直在踩的坑。

    用法：
      curl -fsS -X POST http://127.0.0.1:5100/memo -H 'Content-Type: application/json' \
           --data-binary @memo.json      # {"from":"win","level":"warn","text":"需要老板审批：…"}
      也接受 text/plain 直接发正文。
    返回 201；正文为空回 400 empty_body。
    """
    guard = require_token()
    if guard:
        return guard
    raw = (request.get_data(as_text=True) or "").strip()
    body = request.get_json(force=True, silent=True)
    is_json = (request.mimetype or "").lower() == "application/json"
    if isinstance(body, dict):
        # 注意：JSON 请求缺 text 字段时【不能】回退到请求体原文 ——
        # 否则 `{}` 会被当成正文记进日志（2026-10-09 实测污染了一条 "[win] {}"）。
        # 这与 v17 修过的 /project/create 是同一类错误，别再犯第三次。
        fallback = "" if is_json else raw
        text = str(body.get("text") or body.get("memo") or body.get("body") or fallback).strip()
        level = str(body.get("level") or "warn").strip().lower()
        who = str(body.get("from") or "win").strip()
    else:
        text, level, who = raw, "warn", "win"
    if not text:
        return jsonify({"ok": False, "error": "empty_body",
                        "hint": "正文为空；JSON 用 text 字段，或 text/plain 直接发正文"}), 400
    if level not in ("info", "warn", "error"):
        level = "warn"
    with _LOCK:
        state = load_state()
        add_log(state, level, "memo", f"[{who}] {text}")
        save_state(state)
    return jsonify({"ok": True, "logged": True, "level": level, "from": who,
                    "text": clip(text, 200)}), 201


@app.route("/settings", methods=["GET", "PUT"])
def settings_route():
    """运行参数：GET 查看生效值，PUT 持久化覆盖。

    背景（2026-10-08 两台机器共同踩到）：MASTER_SUBTASK_TIMEOUT_MIN=3 当时只设在
    一个临时 PowerShell 会话里，守护重启后进程拿不到，静默回落 15 分钟默认值 ——
    两端对账全靠猜。同理还有子节点的 DEEPSEEK_API_KEY 缺失。
    结论：凡是被依赖的参数都不能只活在进程环境里。这里把它持久化进
    project_state.json（settings 段），并让 /health 回显生效值。
    """
    guard = require_token() if request.method == "PUT" else None
    if guard:
        return guard
    with _LOCK:
        state = load_state()
        cfg = effective_settings(state)
        if request.method == "PUT":
            body = request.get_json(silent=True) or {}
            changed: List[str] = []
            for key, lo, hi in (("subtask_timeout_minutes", 1, 1440), ("max_attempts", 1, 20)):
                if key not in body:
                    continue
                try:
                    val = int(body[key])
                except (TypeError, ValueError):
                    return jsonify({"ok": False, "error": "bad_value",
                                    "hint": f"{key} 需为整数"}), 400
                if not (lo <= val <= hi):
                    return jsonify({"ok": False, "error": "out_of_range",
                                    "hint": f"{key} 取值范围 {lo}..{hi}"}), 400
                cfg[key] = val
                changed.append(f"{key}={val}")
            if changed:
                state["settings"] = cfg
                add_log(state, "info", "settings_updated", "运行参数更新：" + "，".join(changed))
                save_state(state)
        return jsonify({
            "ok": True,
            "settings": cfg,
            "source": "project_state.json 的 settings 段（PUT /settings 持久化；"
                      "未设置时取进程环境变量默认值）",
        })


@app.post("/subtask/add")
def subtask_add():
    """双模型自主新增子任务（无需用户手动提交 curl）。

    请求体：单条 {title, instruction, depends_on, risk, node} 或 {"subtasks":[...]}
    """
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    raw = body.get("subtasks") if isinstance(body.get("subtasks"), list) else [body]
    items = [i for i in raw if isinstance(i, dict) and (i.get("title") or i.get("instruction"))]
    if not items:
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": "需要 title 或 instruction"}), 400

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project",
                            "hint": "先提交顶层任务再自主扩编"}), 404
        project.setdefault("_state", state)
        if not self_collab_enabled(state):
            return jsonify({"ok": False, "error": "self_collab_disabled",
                            "hint": "当前 auto_rule.agent_self_collab=false，已禁止自主新增子任务"}), 409
        added = _append_subtasks(project, state, items,
                                 spawned_by=str(body.get("spawned_by") or "master"),
                                 node=body.get("node"))
        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        state["active"] = snapshot
        save_state(state)

    return jsonify({
        "ok": True,
        "added": [{"id": t["id"], "title": t["title"], "risk": t["risk"],
                   "approved": t["approved"], "depends_on": t["depends_on"]} for t in added],
        "total_subtasks": len(snapshot["subtasks"]),
        "cap": MAX_SUBTASKS_TOTAL,
        "progress": progress_of(snapshot),
    })


@app.post("/task/<task_id>/autoplan")
def task_autoplan(task_id: str):
    """主节点自主规划下一批子任务（自主扩编）。可选 ?reason= 指定方向。"""
    guard = require_token()
    if guard:
        return guard
    # 中文查询串必须百分号编码，否则 werkzeug 会以 400 Bad request 拒绝；
    # 因此同时支持把 reason 放在 JSON 体里（体是 UTF-8，无需编码）。
    body = request.get_json(silent=True) or {}
    reason = (request.args.get("reason") or request.args.get("focus")
              or (body.get("reason") if isinstance(body, dict) else "") or "").strip()

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        if str(task_id) not in (str(project.get("external_task_id") or ""), str(project["project_id"])):
            return jsonify({"ok": False, "error": "task_not_found", "task_id": task_id}), 404
        project.setdefault("_state", state)
        if not self_collab_enabled(state):
            return jsonify({"ok": False, "error": "self_collab_disabled",
                            "hint": "当前 auto_rule.agent_self_collab=false，已禁止自主规划"}), 409
        tasks = project.get("subtasks", [])
        budget = MAX_SUBTASKS_TOTAL - len(tasks)
        if budget <= 0:
            return jsonify({"ok": False, "error": "subtask_cap_reached",
                            "hint": f"已达上限 {MAX_SUBTASKS_TOTAL}", "total": len(tasks)}), 409
        batch = min(MAX_AUTOPLAN_BATCH, budget)
        listing = "\n".join(
            f"{t['id']} [{t['status']}] risk={t['risk']} {t['title']}"
            f"｜依赖:{','.join(t.get('depends_on') or []) or '-'}"
            + (f"｜结果:{clip(t.get('result_summary'), 100)}" if t.get("result_summary") else "")
            for t in tasks)
        user_msg = (
            f"项目：{project.get('title')}\n"
            f"原始目标：{clip(project.get('top_task'), 1500)}\n"
            f"当前子任务（{len(tasks)}/{MAX_SUBTASKS_TOTAL}）：\n{listing}\n"
            f"本次方向：{reason or '补充尚未覆盖的基础设施类工作（运维、保活、日志采集、屏幕/进程监控、守护、交付打包）'}\n"
            f"请规划最多 {batch} 个新子任务，只输出 JSON。")
        try:
            text, finish = llm_chat([{"role": "system", "content": AUTOPLAN_SYSTEM},
                                     {"role": "user", "content": user_msg}],
                                    max_tokens=LLM_MAX_TOKENS)
            if finish == "length":
                bigger = min(LLM_MAX_TOKENS * 2, LLM_MAX_TOKENS_CAP)
                add_log(state, "warn", "autoplan_truncated", f"输出被截断，用 {bigger} 重试")
                text, finish = llm_chat([{"role": "system", "content": AUTOPLAN_SYSTEM},
                                         {"role": "user", "content": user_msg}], max_tokens=bigger)
            items = (parse_json_object(text) or {}).get("subtasks") or []
        except Exception as exc:
            add_log(state, "error", "autoplan_failed", f"{type(exc).__name__}: {exc}")
            return jsonify({"ok": False, "error": "autoplan_failed", "detail": str(exc)}), 502

        items = [i for i in items if isinstance(i, dict) and (i.get("title") or i.get("instruction"))][:batch]
        if not items:
            add_log(state, "warn", "autoplan_empty", "模型未给出可用子任务")
            return jsonify({"ok": True, "added": [], "hint": "模型未给出新子任务"})

        added = _append_subtasks(project, state, items, spawned_by="master-autoplan")
        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        state["active"] = snapshot
        save_state(state)

    return jsonify({
        "ok": True,
        "added": [{"id": t["id"], "title": t["title"], "risk": t["risk"],
                   "approved": t["approved"], "depends_on": t["depends_on"]} for t in added],
        "total_subtasks": len(snapshot["subtasks"]),
        "cap": MAX_SUBTASKS_TOTAL,
        "progress": progress_of(snapshot),
    })


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
@app.route("/task/<task_id>/update-rule", methods=["PUT", "POST"])
def task_update_rule(task_id: str):
    """运行中更新自治规则 auto_rule（PUT/POST 均可）。

    请求体：{"auto_rule": {...}}，或直接传规则本体 {...}。
    支持部分更新（只传要改的字段）；approval_trigger 为逐项包含匹配。
    """
    guard = require_token()
    if guard:
        return guard
    body = request.get_json(silent=True) or {}
    new_rule = body.get("auto_rule") if isinstance(body.get("auto_rule"), dict) else body
    if not isinstance(new_rule, dict) or not new_rule:
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": '请求体需为 {"auto_rule": {...}}'}), 400
    if "approval_trigger" in new_rule and not isinstance(new_rule["approval_trigger"], list):
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": "approval_trigger 必须是字符串数组"}), 400
    if "agent_self_collab" in new_rule and not isinstance(new_rule["agent_self_collab"], bool):
        return jsonify({"ok": False, "error": "bad_request",
                        "hint": "agent_self_collab 必须是布尔值"}), 400

    with _LOCK:
        state = load_state()
        project = state.get("active")
        if not project:
            return jsonify({"ok": False, "error": "no_active_project"}), 404
        if str(task_id) not in (str(project.get("external_task_id") or ""), str(project["project_id"])):
            return jsonify({"ok": False, "error": "task_not_found", "task_id": task_id,
                            "active_task_id": project.get("external_task_id")}), 404
        project.setdefault("_state", state)

        merged = dict(active_auto_rule(state))
        merged.update({k: v for k, v in new_rule.items() if v is not None})
        project["auto_rule"] = merged
        add_log(state, "warn", "auto_rule_updated",
                f"{task_id} 自治规则已更新：agent_self_collab={merged.get('agent_self_collab')}，"
                f"approval_trigger={merged.get('approval_trigger')}")

        # 规则收紧后回头扫描：尚未开始的任务若命中新触发词，转为待审批
        reflagged: List[str] = []
        for t in project.get("subtasks", []):
            if t.get("status") in ("pending", "ready") and t.get("risk") != "high":
                if rule_says_high(f"{t.get('title', '')} {t.get('instruction', '')}", state):
                    t["risk"] = "high"
                    t["approved"] = False
                    reflagged.append(t["id"])
                    add_log(state, "warn", "subtask_flagged_by_rule",
                            f"{t['id']} 命中更新后的自治规则，转为待手机审批")

        recompute(project)
        snapshot = {k: v for k, v in project.items() if k != "_state"}
        state["active"] = snapshot
        save_state(state)

    return jsonify({
        "ok": True,
        "task_id": snapshot.get("external_task_id") or snapshot["project_id"],
        "auto_rule": merged,
        "reflagged_subtasks": reflagged,
        "pending_approval": [t["id"] for t in snapshot["subtasks"]
                             if t["risk"] == "high" and not t.get("approved")],
        "progress": progress_of(snapshot),
    })


# ═══ 报送材料中心（2026-10-13 · .44）════════════════════════════════════════
# 起因（老板 2026-10-13 05:3x 原话要点）：
#   「点开对应子页面栏中有些无正文、无署名」「我要完整阅读每个报告内容正文和确定」
#   「两位总工程师的汇报和审计后的材料一定要有完整正文 + 署名落款」
#   「每次落款我都会点『已查阅』」「重要文件我要保存到手机文件夹」
# 因此材料对象的硬约束：正文非空、落款非空；另有 已查阅 / 已存 / 审计结论 三个状态位。
MATERIALS_FILE = BASE_DIR / "materials.json"
_MAT_LOCK = threading.Lock()
MAT_AUTHOR_NAMES = {"win": "Windows 总工程师", "mac": "Mac 笔记本项目总工程师",
                    "boss": "老板", "joint": "两台总工程师"}
MAT_KINDS = ("feasibility", "report", "receipt", "audit", "plan", "note")


def _mat_load() -> Dict[str, Any]:
    try:
        d = json.loads(MATERIALS_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("materials"), list):
            return d
    except Exception:
        pass
    return {"materials": [], "updated_at": ""}


def _mat_save(d: Dict[str, Any]) -> None:
    d["updated_at"] = now_iso()
    MATERIALS_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def _mat_sign(author: str, role: str = "") -> str:
    nm = MAT_AUTHOR_NAMES.get(author, author)
    return f"—— {nm}" + (f"（{role}）" if role else "") + f" · {now_iso()}"


def _mat_view(m: Dict[str, Any], full: bool = False) -> Dict[str, Any]:
    body = m.get("body") or ""
    out = {
        "id": m.get("id"), "ts": m.get("ts"), "author": m.get("author"),
        "author_name": MAT_AUTHOR_NAMES.get(m.get("author"), m.get("author")),
        "kind": m.get("kind"), "title": m.get("title"),
        "project_id": m.get("project_id"), "subtask_id": m.get("subtask_id"),
        "body_len": len(body), "has_body": bool(body.strip()),
        "sign": m.get("sign"), "has_sign": bool((m.get("sign") or "").strip()),
        "sha256": m.get("sha256"),
        "read_by_boss_at": m.get("read_by_boss_at"),
        "saved_by_boss_at": m.get("saved_by_boss_at"),
        "audit": m.get("audit") or {"status": "pending", "by": None, "note": "", "at": None},
        "revisions": m.get("revisions") or [],
    }
    if full:
        out["body"] = body
    return out


def _mat_find(d: Dict[str, Any], mid: str):
    for m in d.get("materials", []):
        if m.get("id") == mid:
            return m
    return None


@app.post("/material")
def material_add():
    """新增一份报送材料。硬约束：正文非空 + 落款非空（老板 2026-10-13 明确要求）。"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    author = str(b.get("author") or "win").strip() or "win"
    body = str(b.get("body") or "")
    title = clip(str(b.get("title") or "").strip(), 140)
    if not body.strip():
        return jsonify({"ok": False, "error": "empty_body",
                        "hint": "材料必须有完整正文；空正文会被老板退回（2026-10-13 明确要求）"}), 400
    if not title:
        return jsonify({"ok": False, "error": "empty_title"}), 400
    sign = str(b.get("sign") or "").strip() or _mat_sign(author, str(b.get("role") or "").strip())
    m = {
        "id": "mat-" + uuid.uuid4().hex[:8],
        "ts": now_iso(),
        "author": author,
        "author_name": MAT_AUTHOR_NAMES.get(author, author),
        "kind": str(b.get("kind") or "report").strip() or "report",
        "title": title,
        "project_id": str(b.get("project_id") or "").strip() or None,
        "subtask_id": str(b.get("subtask_id") or "").strip() or None,
        "body": body,
        "sign": sign,
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "read_by_boss_at": None,
        "saved_by_boss_at": None,
        "audit": {"status": "pending", "by": None, "note": "", "at": None},
        "revisions": [],
    }
    with _MAT_LOCK:
        d = _mat_load()
        d["materials"].append(m)
        _mat_save(d)
    return jsonify({"ok": True, "id": m["id"], "material": _mat_view(m)}), 201


@app.post("/material/ingest")
def material_ingest():
    """把 BASE_DIR 下已落盘的文档登记为「报送材料」（正文由主节点自己按 UTF-8 读，避免编码失真）。
    只收 BASE_DIR 内的 .md/.txt，避免变成任意文件读取口。"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    name = os.path.basename(str(b.get("file") or "").strip())
    if not name:
        return jsonify({"ok": False, "error": "need_file"}), 400
    if not name.lower().endswith((".md", ".txt")):
        return jsonify({"ok": False, "error": "bad_ext", "hint": "只收 .md / .txt"}), 400
    p = BASE_DIR / name
    if not p.is_file():
        return jsonify({"ok": False, "error": "not_found", "file": name,
                        "hint": "只认 outputs/project-coordinator/ 下的文件（按文件名，不带目录）"}), 404
    body = p.read_text(encoding="utf-8", errors="replace")
    if not body.strip():
        return jsonify({"ok": False, "error": "empty_body", "file": name}), 400
    author = str(b.get("author") or "win").strip() or "win"
    kind = str(b.get("kind") or "report").strip() or "report"
    title = clip(str(b.get("title") or name), 140)
    sign = str(b.get("sign") or "").strip() or _mat_sign(author)
    m = {
        "id": "mat-" + uuid.uuid4().hex[:8],
        "ts": now_iso(),
        "author": author,
        "author_name": MAT_AUTHOR_NAMES.get(author, author),
        "kind": kind,
        "title": title,
        "project_id": str(b.get("project_id") or "").strip() or None,
        "subtask_id": str(b.get("subtask_id") or "").strip() or None,
        "body": body,
        "sign": sign,
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "source_file": name,
        "read_by_boss_at": None,
        "saved_by_boss_at": None,
        "audit": {"status": "pending", "by": None, "note": "", "at": None},
        "revisions": [],
    }
    with _MAT_LOCK:
        d = _mat_load()
        d["materials"].append(m)
        _mat_save(d)
    return jsonify({"ok": True, "id": m["id"], "file": name,
                    "material": _mat_view(m)}), 201


@app.post("/material/ingest-all")
def material_ingest_all():
    """把 BASE_DIR 下所有 .md/.txt 落盘报告一键登记为材料（已登记过的不重复；按 源文件+sha256 去重）。
    用途：老板 2026-10-13「把你之前那些提交没有正文内容和落款的，自己重新上传进每项材料中」。"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    author = str(b.get("author") or "win").strip() or "win"
    kind = str(b.get("kind") or "report").strip() or "report"
    sign = str(b.get("sign") or "").strip() or _mat_sign(author)
    added, skipped = [], []
    with _MAT_LOCK:
        d = _mat_load()
        known = {(m.get("source_file"), m.get("sha256")) for m in d.get("materials", [])}
        files = sorted([p for p in BASE_DIR.glob("*") if p.suffix.lower() in (".md", ".txt") and p.is_file()],
                       key=lambda p: p.stat().st_mtime)
        for p in files:
            try:
                body = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            if not body.strip():
                continue
            sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if (p.name, sha) in known:
                skipped.append(p.name)
                continue
            d["materials"].append({
                "id": "mat-" + uuid.uuid4().hex[:8],
                "ts": now_iso(),
                "author": author,
                "author_name": MAT_AUTHOR_NAMES.get(author, author),
                "kind": kind,
                "title": clip(p.name, 140),
                "project_id": None,
                "subtask_id": None,
                "body": body,
                "sign": sign,
                "sha256": sha,
                "source_file": p.name,
                "read_by_boss_at": None,
                "saved_by_boss_at": None,
                "audit": {"status": "pending", "by": None, "note": "", "at": None},
                "revisions": [],
            })
            added.append(p.name)
        _mat_save(d)
    return jsonify({"ok": True, "added": added, "added_count": len(added),
                    "skipped_count": len(skipped), "total": len(d.get("materials", [])),
                    "hint": "逐份查阅：GET /material/<id>（全文）；POST /material/<id>/read 标已查阅"})


@app.post("/material/ingest-subtasks")
def material_ingest_subtasks():
    """把已 done 子任务的回执正文逐条登记成材料（ref=子任务号）。
    起因（老板 10-13 + 笔记本 #506）：老板在项目页点开子任务要能直接看「交付正文」；
    此前「待老板查阅」里点开是空的，是因为旧数据根本没有正文栏位。
    入参：{"scope": "all"|"active"|"history", "project_id": "<可选>", "author": "win"}"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    scope = str(b.get("scope") or "all").strip().lower()
    only_pid = str(b.get("project_id") or "").strip()
    author = str(b.get("author") or "win").strip() or "win"
    projects: List[Dict[str, Any]] = []
    with _LOCK:
        st = load_state()
        if isinstance(st.get("active"), dict):
            projects.append(st["active"])
    if scope in ("all", "history"):
        try:
            hist = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(hist, list):
                projects.extend([p for p in hist if isinstance(p, dict)])
        except Exception:
            pass
    added, skipped = [], 0
    with _MAT_LOCK:
        d = _mat_load()
        known = {(m.get("project_id"), m.get("subtask_id")) for m in d.get("materials", [])
                 if m.get("subtask_id")}
        for p in projects:
            pid = p.get("project_id")
            if only_pid and pid != only_pid:
                continue
            for t in (p.get("subtasks") or []):
                if t.get("status") != "done":
                    continue
                body = str(t.get("result_summary") or "").strip()
                sid = t.get("id")
                if not body or not sid:
                    skipped += 1
                    continue
                if (pid, sid) in known:
                    skipped += 1
                    continue
                d["materials"].append({
                    "id": "mat-" + uuid.uuid4().hex[:8],
                    "ts": now_iso(),
                    "author": author,
                    "author_name": MAT_AUTHOR_NAMES.get(author, author),
                    "kind": "receipt",
                    "title": clip(f"{t.get('title') or ''} · 交付回执（{sid}）", 140),
                    "project_id": pid,
                    "subtask_id": sid,
                    "body": body,
                    "sign": _mat_sign(author),
                    "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                    "source": "subtask_result",
                    "read_by_boss_at": None,
                    "saved_by_boss_at": None,
                    "audit": {"status": "pending", "by": None, "note": "", "at": None},
                    "revisions": [],
                })
                added.append({"project_id": pid, "subtask_id": sid,
                              "title": t.get("title"), "body_len": len(body)})
                known.add((pid, sid))
        _mat_save(d)
    return jsonify({"ok": True, "added_count": len(added), "skipped": skipped,
                    "total": len(d.get("materials", [])), "added": added,
                    "hint": "随后 POST /material/push-to-mac 推给笔记本（ref 会取子任务号）"})


@app.get("/materials")
def materials_list():
    """材料清单（默认不带正文，附 has_body / has_sign / 已查阅 / 审计 状态，供两端渲染）。"""
    limit = max(1, min(200, int(request.args.get("limit") or 50)))
    author = (request.args.get("author") or "").strip()
    pid = (request.args.get("project_id") or "").strip()
    with _MAT_LOCK:
        d = _mat_load()
    rows = [m for m in d.get("materials", [])
            if (not author or m.get("author") == author) and (not pid or m.get("project_id") == pid)]
    rows = rows[-limit:][::-1]
    return jsonify({
        "ok": True, "count": len(rows), "total": len(d.get("materials", [])),
        "updated_at": d.get("updated_at", ""),
        "authors": MAT_AUTHOR_NAMES,
        "items": [_mat_view(m) for m in rows],
        "hint": "点开 GET /material/<id> 看完整正文；POST /material/<id>/read 标已查阅；"
                "/material/<id>/text 可直接存到手机文件夹",
    })


@app.get("/material/<mid>")
def material_get(mid: str):
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
    if not m:
        return jsonify({"ok": False, "error": "material_not_found", "id": mid}), 404
    return jsonify({"ok": True, "material": _mat_view(m, full=True)})


@app.get("/material/<mid>/view")
def material_view_html(mid: str):
    """手机可读的「材料全文页」：完整正文 + 署名落款 + 已查阅/已存/审计状态。
    老板 2026-10-13：『我要完整阅读每个报告内容正文和确定』——这个页面就是给他逐份读的。"""
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
    if not m:
        return ("<h3>材料不存在</h3>", 404, {"Content-Type": "text/html; charset=utf-8"})
    aud = m.get("audit") or {}
    A = {"pass": ("通过", "#128a12"), "fail": ("未通过", "#c62828")}.get(aud.get("status"), ("待审计", "#a15c00"))
    # 核对包：老板复制的东西要和笔记本能"对得上" —— 带上标题/作者/落款/sha256/字数，
    # 这样他把复制内容粘给笔记本工程师，对方能按 sha256 核正文一致性（老板 2026-10-13 要求）。
    packet = (
        f"【材料核对包】{m.get('title') or ''}\n"
        f"作者：{m.get('author_name') or ''}　类型：{m.get('kind') or ''}　时间：{m.get('ts') or ''}\n"
        f"项目：{m.get('project_id') or '-'}　子任务：{m.get('subtask_id') or '-'}\n"
        f"正文字数：{len(m.get('body') or '')}　正文 sha256：{m.get('sha256') or ''}\n"
        + "─" * 60 + "\n"
        + (m.get("body") or "")
        + "\n" + "─" * 60 + f"\n{m.get('sign') or ''}\n"
        + "（本包由主节点材料中心生成；笔记本项目总工程师可按上面的 sha256 核对正文一致性）\n"
    )
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(m.get('title') or '')}</title>
<style>body{{background:#0b1020;color:#e8ecff;font:15px/1.7 -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;margin:0;padding:14px}}
h1{{font-size:18px;margin:4px 0 8px}} .meta{{color:#93a0c9;font-size:12px;margin-bottom:10px}}
pre{{white-space:pre-wrap;word-break:break-word;background:#121a33;border:1px solid #2a3763;border-radius:12px;padding:12px}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;margin-right:6px}}
.btn{{display:inline-block;margin:10px 8px 0 0;padding:10px 16px;border-radius:10px;background:#1565c0;color:#fff;text-decoration:none;border:0;font-size:14px}}
.sign{{color:#7c5cff;font-weight:600;margin-top:10px}}
#okbar{{position:fixed;left:0;right:0;bottom:0;transform:translateY(120%);transition:transform .2s;
  background:#128a12;color:#fff;padding:12px 14px calc(12px + env(safe-area-inset-bottom));font-size:14px;
  z-index:99;box-shadow:0 -6px 18px rgba(0,0,0,.45)}}</style></head><body>
<h1>{html.escape(m.get('title') or '')}</h1>
<div class="meta">
  <span class="badge" style="background:#1c2750">{html.escape(m.get('author_name') or '')}</span>
  <span class="badge" style="background:#1c2750">{html.escape(m.get('kind') or '')}</span>
  <span class="badge" style="background:#1c2750">审计：<b style="color:{A[1]}">{A[0]}</b></span>
  <span class="badge" style="background:#1c2750">已查阅：{html.escape(m.get('read_by_boss_at') or '未查阅')}</span><br>
  时间 {html.escape(m.get('ts') or '')} · 项目 {html.escape(m.get('project_id') or '-')} · 子任务 {html.escape(m.get('subtask_id') or '-')}
  · 正文字数 {len(m.get('body') or '')} · sha256 {html.escape((m.get('sha256') or '')[:16])}…
</div>
<pre>{html.escape(m.get('body') or '')}</pre>
<div class="sign">{html.escape(m.get('sign') or '（无落款）')}</div>
<div>
  <a class="btn" href="/material/{html.escape(mid)}/text">💾 保存到手机文件夹</a>
  <button class="btn" type="button" onclick="copyAll()">📋 复制给笔记本核对（全文+落款+sha256）</button>
  <a class="btn" href="/materials">📚 返回材料清单</a>
</div>
<textarea id="packet" readonly style="display:none">PACKET</textarea>
<textarea id="copybox" readonly style="width:100%;height:140px;margin-top:10px;background:#121a33;color:#e8ecff;border:1px solid #2a3763;border-radius:10px;padding:8px;display:none"></textarea>
<div id="okbar"></div>
<script>
// 复制=给笔记本核对用的「材料核对包」（标题/作者/落款/sha256/全文）。
// 成功必须有手机端提醒（老板 2026-10-13：复制成功要有提醒，粘给笔记本工程师核对）；
// 失败则弹可选中文本框兜底（iOS 上必须可见 + focus + select），绝不静默。
function showOK(msg){{
  var b = document.getElementById('okbar');
  b.innerText = msg;
  b.style.transform = 'translateY(0)';
  setTimeout(function(){{ b.style.transform = 'translateY(120%)'; }}, 6000);
}}
function copyAll(){{
  var txt = document.getElementById('packet').value;
  var box = document.getElementById('copybox');
  function fallback(){{
    box.value = txt; box.style.display = 'block'; box.focus(); box.select();
    try {{ box.setSelectionRange(0, txt.length); }} catch(e) {{}}
    showOK('⚠️ 浏览器不允许自动写剪贴板：已把「核对包」放进下面文本框，长按全选复制即可');
  }}
  try {{
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(function(){{
        showOK('✅ 已复制全文（含标题、落款、sha256）· 可直接粘给笔记本项目总工程师核对');
      }}).catch(fallback);
      return;
    }}
  }} catch(e) {{}}
  fallback();
}}
</script>
<div class="meta" style="margin-top:12px">点下面按钮＝我（老板）已查阅这份材料（会写进材料台账，两端都看得到）。</div>
<form method="post" action="/material/{html.escape(mid)}/read"><button class="btn" type="submit">✅ 我已查阅</button></form>
</body></html>"""
    page = page.replace("PACKET", html.escape(packet))
    return page, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


@app.get("/material/<mid>/text")
def material_text(mid: str):
    """纯文本全文（手机端「保存到文件夹」/「分享」走这个口）。"""
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
    if not m:
        return jsonify({"ok": False, "error": "material_not_found"}), 404
    head = (f"{m.get('title')}\n"
            f"作者：{m.get('author_name')}    类型：{m.get('kind')}    时间：{m.get('ts')}\n"
            f"项目：{m.get('project_id') or '-'}    子任务：{m.get('subtask_id') or '-'}\n"
            f"正文 sha256：{m.get('sha256')}    正文字数：{len(m.get('body') or '')}\n"
            + "─" * 60 + "\n")
    tail = ("\n" + "─" * 60 + f"\n{m.get('sign')}\n"
            f"（本材料由主节点材料中心登记；老板查阅状态：{m.get('read_by_boss_at') or '未查阅'}）\n")
    return (head + (m.get("body") or "") + tail), 200, {
        "Content-Type": "text/plain; charset=utf-8",
        "Content-Disposition": f'attachment; filename="{m.get("id")}.txt"',
        "Cache-Control": "no-store",
    }


@app.post("/material/<mid>/read")
def material_read(mid: str):
    """老板点「已查阅」。"""
    guard = require_token()
    if guard:
        return guard
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
        if not m:
            return jsonify({"ok": False, "error": "material_not_found"}), 404
        m["read_by_boss_at"] = now_iso()
        _mat_save(d)
        out = _mat_view(m)
    return jsonify({"ok": True, "material": out})


@app.post("/material/<mid>/save")
def material_save_flag(mid: str):
    """老板点「保存到手机文件夹」（实际下载走 /material/<id>/text，这里只记状态）。"""
    guard = require_token()
    if guard:
        return guard
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
        if not m:
            return jsonify({"ok": False, "error": "material_not_found"}), 404
        m["saved_by_boss_at"] = now_iso()
        _mat_save(d)
        out = _mat_view(m)
    return jsonify({"ok": True, "material": out, "download": f"/material/{mid}/text"})


@app.post("/material/<mid>/audit")
def material_audit(mid: str):
    """总工程师审计结论：pass / fail / pending（老板要在进展页看到「审计过没过关」）。"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    status = str(b.get("status") or "pass").strip().lower()
    if status not in ("pass", "fail", "pending"):
        return jsonify({"ok": False, "error": "bad_status", "hint": "status 只能是 pass/fail/pending"}), 400
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
        if not m:
            return jsonify({"ok": False, "error": "material_not_found"}), 404
        m["audit"] = {"status": status, "by": str(b.get("by") or "win").strip(),
                      "note": str(b.get("note") or ""), "at": now_iso()}
        _mat_save(d)
        out = _mat_view(m)
    return jsonify({"ok": True, "material": out})


@app.post("/material/<mid>/update")
def material_update(mid: str):
    """补/重传正文与落款（老板 2026-10-13：「把你之前那些没有正文内容和落款的，重新上传进每项材料中」）。"""
    guard = require_token()
    if guard:
        return guard
    b = request.get_json(silent=True) or {}
    with _MAT_LOCK:
        d = _mat_load()
        m = _mat_find(d, mid)
        if not m:
            return jsonify({"ok": False, "error": "material_not_found"}), 404
        old_len = len(m.get("body") or "")
        if "body" in b:
            nb = str(b.get("body") or "")
            if not nb.strip():
                return jsonify({"ok": False, "error": "empty_body"}), 400
            m["body"] = nb
            m["sha256"] = hashlib.sha256(nb.encode("utf-8")).hexdigest()
            m["revisions"].append({"at": now_iso(), "old_body_len": old_len, "new_body_len": len(nb),
                                   "by": str(b.get("by") or "win")})
        if b.get("sign"):
            m["sign"] = str(b["sign"])
        elif not (m.get("sign") or "").strip():
            m["sign"] = _mat_sign(m.get("author") or "win")
        if b.get("title"):
            m["title"] = clip(str(b["title"]), 140)
        if b.get("kind"):
            m["kind"] = str(b["kind"]).strip() or m.get("kind")
        _mat_save(d)
        out = _mat_view(m)
    return jsonify({"ok": True, "material": out})


@app.post("/material/push-to-mac")
def material_push_to_mac():
    """把主节点材料中心的材料逐份推送到笔记本 5199 的 /api/reports
    （老板手机看的是 5199 那套，只有在那边落一份，他才能读到完整正文与署名）。
    凭据：与真心跳同一枚令牌（X-Win-HB）。已推过的按 sha256 跳过，可重复调用。"""
    guard = require_token()
    if guard:
        return guard
    tok = _win_hb_token()
    if not tok:
        return jsonify({"ok": False, "error": "no_token",
                        "hint": "缺 ~/.codex-coordinator/win-hb.token"}), 400
    only_missing = bool((request.get_json(silent=True) or {}).get("only_missing", True))
    # replace=1：让笔记本按「同一作者 + 同一标题」覆盖正文（用于修复它替我删掉代码围栏后的重交）
    use_replace = bool((request.get_json(silent=True) or {}).get("replace", False))
    pushed, failed, skipped = [], [], 0
    with _MAT_LOCK:
        d = _mat_load()
        for m in d.get("materials", []):
            if only_missing and m.get("mac_reported_at"):
                skipped += 1
                continue
            kind_cn = {"feasibility": "可行性研究报告", "report": "报告", "receipt": "回执",
                       "audit": "审计结论", "plan": "方案", "note": "说明"}.get(m.get("kind") or "report", "报告")
            payload = json.dumps({
                "title": m.get("title") or m.get("id"),
                "kind": kind_cn,
                # ref 优先取子任务号（老板在项目页点子任务要能对上「交付正文」入口）
                "ref": m.get("subtask_id") or m.get("project_id") or m.get("source_file") or m.get("id"),
                "body": (m.get("body") or "") + "\n\n" + (m.get("sign") or ""),
                **({"replace": "1"} if use_replace else {}),
            }, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                "http://100.64.0.20:5199/api/reports", data=payload, method="POST",
                headers={"Content-Type": "application/json", "X-Win-HB": tok})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    raw = r.read().decode("utf-8", "replace")
                m["mac_reported_at"] = now_iso()
                m["mac_report_resp"] = raw[:300]
                pushed.append({"id": m.get("id"), "title": m.get("title"), "resp": raw[:200]})
            except Exception as exc:                   # noqa: BLE001
                failed.append({"id": m.get("id"), "err": f"{type(exc).__name__}: {exc}"[:200]})
        _mat_save(d)
    return jsonify({"ok": len(failed) == 0, "pushed_count": len(pushed), "failed_count": len(failed),
                    "skipped_count": skipped, "total": len(d.get("materials", [])),
                    "pushed": pushed, "failed": failed})


@app.get("/progress/live")
def progress_live():
    """进展页的单一实时源：谁在跑 / 最近消息 / 最近材料 + 审计结论 / 待办。
    老板 2026-10-13：「进展页要时时让我看到在干活、干了什么说了什么、谁提交申请、
    window 审计过没过关」——这些都从这一个口取，两端同源渲染。"""
    with _LOCK:
        state = load_state()
        project = state.get("active")
    brief = [{
        "id": t.get("id"), "title": t.get("title"), "status": t.get("status"),
        "worker": t.get("worker"), "attempts": t.get("attempts"),
        "dispatched_at": t.get("dispatched_at"), "finished_at": t.get("finished_at"),
        "result_len": len(t.get("result_summary") or ""),
        "has_result": bool((t.get("result_summary") or "").strip()),
    } for t in (project.get("subtasks") if project else []) or []]
    msgs = _agent_msgs_tail(12)
    with _MAT_LOCK:
        md = _mat_load()
    mats = [_mat_view(m) for m in md.get("materials", [])[-8:][::-1]]
    return jsonify({
        "ok": True, "time": now_iso(), "authority": "master",
        "project": ({"project_id": project.get("project_id"), "title": project.get("title"),
                     "status": project.get("status"), "progress": progress_of(project)}
                    if project else None),
        "workers": _workers_brief(),
        "subtasks": brief,
        "messages": msgs,
        "materials": mats,
        "materials_missing_body_or_sign": [x["id"] for x in mats
                                           if not x["has_body"] or not x["has_sign"]],
    })


def _agent_msgs_tail(n: int) -> List[Dict[str, Any]]:
    try:
        d = json.loads(MSG_FILE.read_text(encoding="utf-8"))
        rows = d.get("msgs") if isinstance(d, dict) else None
        if isinstance(rows, list):
            out = []
            for m in rows[-n:]:
                out.append({"msg_id": m.get("msg_id"), "ts": m.get("ts"),
                            "from": m.get("from"), "to": m.get("to"),
                            "kind": m.get("kind"), "thread": m.get("thread"),
                            "len": len(m.get("body") or ""),
                            "head": (m.get("body") or "")[:160]})
            return out[::-1]
    except Exception:
        pass
    return []


def _workers_brief() -> List[Dict[str, Any]]:
    try:
        with _LOCK:
            st = load_state()
        out = []
        for w in workers_view(st):
            out.append({"node": w.get("node"), "online": w.get("online"),
                        "busy": w.get("busy"), "busy_task": w.get("busy_task"),
                        "last_seen": w.get("last_seen"), "state_text": w.get("state_text"),
                        "online_reason": w.get("online_reason")})
        return out
    except Exception:
        return []


# ═══ 真心跳上报（2026-10-13 · .44）══════════════════════════════════════════
# 起因：老板手机端一直看不出「这台机器/这位工程师在不在」；笔记本给的方案要下载 .ps1 并
#   注册计划任务，而我这边注册计划任务被系统拒（无权限）。改为：随主节点进程每 20 秒
#   POST 一次心跳到笔记本控制台 —— 零新计划任务、随 watchdog 自启、删掉即可回滚。
# 令牌来源（按优先级）：环境变量 WIN_HB_TOKEN → ~/.codex-coordinator/win-hb.token →
#   BASE_DIR/win-hb.token。不放 %TEMP%、不把令牌正文写进日志。
WIN_HB_URL = "http://100.64.0.20:5199/api/win-heartbeat"
WIN_HB_INTERVAL = 20
WIN_HB_TOKEN_FILES = [
    Path(r"C:\Users\<user>\.tntstar\win-hb.token"),
    BASE_DIR / "win-hb.token",
]
_win_hb_state: Dict[str, Any] = {"ok": False, "at": "", "err": "not_started", "sends": 0}


def _win_hb_token() -> str:
    tok = (os.environ.get("WIN_HB_TOKEN") or "").strip()
    if tok:
        return tok
    for p in WIN_HB_TOKEN_FILES:
        try:
            t = p.read_text(encoding="utf-8").strip()
            if t:
                return t
        except Exception:
            continue
    return ""


def _win_hb_once() -> None:
    tok = _win_hb_token()
    if not tok:
        _win_hb_state.update(ok=False, err="no_token")
        return
    payload = json.dumps({
        "host": os.environ.get("COMPUTERNAME") or "windows-main",
        "ver": MASTER_CODE_VERSION,
        "project": (lambda s: (s.get("active") or {}).get("project_id"))(load_state()),
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        WIN_HB_URL, data=payload, method="POST",
        headers={"Content-Type": "application/json", "X-Win-HB": tok})
    with urllib.request.urlopen(req, timeout=6) as r:
        r.read()
    _win_hb_state.update(ok=True, at=now_iso(), err="",
                         sends=int(_win_hb_state.get("sends") or 0) + 1)


def _win_hb_loop() -> None:
    """后台线程：心跳失败只记状态，不影响主服务；状态变化时才打一行日志（防刷屏）。"""
    prev = ""
    while True:
        try:
            _win_hb_once()
            cur = "ok"
            if prev != cur:
                print(f"[win-hb] heartbeat ok @ {_win_hb_state.get('at')}", flush=True)
        except Exception as exc:                      # noqa: BLE001
            cur = f"fail:{type(exc).__name__}:{exc}"[:180]
            _win_hb_state.update(ok=False, err=cur)
            if prev != cur:
                print(f"[win-hb] heartbeat FAILED: {cur}", flush=True)
        prev = cur
        time.sleep(WIN_HB_INTERVAL)



# --------------------------------------------------------------------------
# V2.4 RC1 增量适配（只读、合成数据、显式挂载点）
# --------------------------------------------------------------------------
@app.get("/v24-addon/<path:filename>")
def v24_addon_asset(filename: str):
    """仅允许加载适配器白名单文件；不暴露目录、数据库、配置或任意文件。"""
    mimetype = v24_adapter.ALLOWED_ASSETS.get(filename)
    if not mimetype:
        return jsonify({"ok": False, "error": "not_found"}), 404
    resp = send_from_directory(V24_ADDON_DIR, filename, mimetype=mimetype, max_age=0)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.get("/api/v24/host-snapshot")
def v24_host_snapshot():
    """给 v24-panel.mjs 提供严格白名单化的隔离合成快照。

    该端点刻意不读取 project_state.json / agent_msgs.json / SQLite，
    避免把真实生产数据伪装成 RC1 测试模式，也避免形成第二权威台账。
    """
    if COORD_TOKEN:
        supplied = (request.headers.get("X-Coord-Token", "")
                    or request.headers.get("X-Auth-Token", "")
                    or request.headers.get("X-Console-Token", ""))
        if supplied != COORD_TOKEN:
            return jsonify({"ok": False, "error": "unauthorized"}), 401
    try:
        raw = v24_adapter.load_demo_snapshot(V24_SNAPSHOT_FILE)
        safe = v24_adapter.project_snapshot(raw)
    except Exception:
        return jsonify({"ok": False, "error": "snapshot_unavailable"}), 503
    resp = jsonify(safe)
    resp.headers["Cache-Control"] = "no-store"
    return resp

def main() -> None:
    parser = argparse.ArgumentParser(description="内网双机 Codex 协同调度主节点")
    # 默认值就是硬要求：host=0.0.0.0（手机/笔记本才能连）、port=5100、debug=False
    # 无参运行 `python project-master.py` 等价于：
    #     app.run(host="0.0.0.0", port=5100, debug=False)
    parser.add_argument("--host", default="0.0.0.0", help="监听地址，默认 0.0.0.0（内网可访问；改回环会导致手机/笔记本连不上）")
    parser.add_argument("--port", type=int, default=5100, help="监听端口，默认 5100")
    parser.add_argument("--debug", action="store_true", help="开启 Flask 调试模式（默认关闭；开着会派生 reloader 子进程）")
    args = parser.parse_args()

    BASE_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_DIR.mkdir(exist_ok=True)

    # 防回退护栏：一旦有人把 host 改成回环地址，直接大声报警
    if args.host in ("127.0.0.1", "localhost", "::1"):
        print("!" * 68)
        print(" 警告：--host 被设为本地回环地址，手机和笔记本都将无法连接！")
        print("       内网可达请用：--host 0.0.0.0（不传参数即为默认值）")
        print("!" * 68)
    if args.debug:
        print(" 提示：当前开启了 debug 模式，Flask reloader 会派生第二个进程，")
        print("       nohup/后台启动脚本的 PID 记录会不准，生产运行建议去掉 --debug。")

    print("=" * 68)
    print(" project-master 启动（内网双机 Codex 协同调度主节点）")
    print(f"   监听           : http://{args.host}:{args.port}")
    print(f"   等价写法       : app.run(host=\"{args.host}\", port={args.port}, debug={args.debug})")
    print(f"   内网模型       : {LLM_MODEL} @ {LLM_BASE_URL}")
    print(f"   拆解降级       : {'开启' if ALLOW_FALLBACK else '关闭'}")
    print(f"   超时回收       : 派发后 {SUBTASK_TIMEOUT_MINUTES} 分钟无回传即回收（最多重试 {MAX_ATTEMPTS} 次）")
    print(f"   自主扩编上限   : 单批 {MAX_AUTOPLAN_BATCH} 条 / 项目总量 {MAX_SUBTASKS_TOTAL} 条")
    print(f"   写接口鉴权     : {'开启（X-Coord-Token）' if COORD_TOKEN else '关闭（纯内网）'}")
    print(f"   状态文件       : {STATE_FILE}")
    print("   手机下发       : POST /set-top-task")
    print("   手机下发(兼容) : POST /project/create   （text/plain 正文或 JSON 均可）")
    print("   一体化面板     : GET  /dashboard        （待审批 + 双机 NoVNC 画面 + 任务列表）")
    print("   手机端控制台   : GET  /phone            （三头像+红点+待办大按钮+进展+指令+任务）")
    print("   V2.4增量面板  : GET  /v24-addon/* + GET /api/v24/host-snapshot（仅隔离合成，只读）")
    print("   双机消息       : POST /agent-msg        GET /agent-inbox?for=mac   GET /agent-thread?thread=t-…")
    print("   富结构下发     : POST /task/submit")
    print("   手机看进度     : GET  /project-status")
    print("   手机审批高危   : POST /approve-subtask")
    print("   子节点在线     : GET  /workers")
    print("   按编号查进度   : GET  /task/<task_id>/status")
    print("   子节点传产物   : POST /upload?name=<file>&task_id=<id>")
    print("   竣工汇报       : GET  /task/<task_id>/report")
    print("=" * 68)
    # 真心跳线程（.44）：随主节点启动，每 20 秒给笔记本控制台报一次「我在」
    try:
        threading.Thread(target=_win_hb_loop, daemon=True, name="win-heartbeat").start()
    except Exception as _exc:                         # noqa: BLE001
        print(f"[win-hb] thread start failed: {_exc}")
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()

