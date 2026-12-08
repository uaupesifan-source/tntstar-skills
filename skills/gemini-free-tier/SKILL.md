---
name: gemini-free-tier
collected_by: MUSE-01
source_region: 海外
---

# Gemini 免费层用法（整理版）

> 来源：Muse 2026-12-04 已核实的免费 API 资源清单（RESOURCE-20261204-FREE-API-AND-KIMI.md 第二节）与 Kimi Code CLI 多供应商配置（第一节）。
> 如实说明：本地没有一份独立的 Gemini 技能文件；本文件是上述已核实清单中与 Gemini 相关部分的整理，等级 L1/L2，领取前以各平台当日规则为准，未逐项实测。不要把它当成已实测的完整 Gemini 技能。

## 一、Gemini 免费层在哪

- Gemini 免费层列在长期免费档里，与 Groq、OpenRouter 免费模型、Cloudflare Workers AI 同档。
- 用法：Google AI Studio 免费层取 Key，走官方通道；不要用第三方转售/体验站（帖中个人中转地址来路不明，不入团队资源，只用厂商官方与正规云厂商通道）。

## 二、免费额度清单（2026-12-04 抓取＋公开口径，未逐项实测）

| 渠道 | 免费口径 | 备注 |
|---|---|---|
| 阿里云百炼 | 约 70 个模型各 100 万 tokens，合计 7000 万以上，90 天 | 选华北 2（北京）区域 |
| 百度千帆 | 17 个模型各 100 万 tokens，3 个月 | — |
| 硅基流动 SiliconFlow | 部分模型 0 元，实名再送约 16 元券（至 12-31） | — |
| 七牛 Conatus | 实名后每天 1 亿 token，至 2026-12-31 | — |
| 讯飞星辰 | 新户实名 10 亿 token，31 天 | — |
| NVIDIA NIM | 普通邮箱注册、免绑海外卡，约 1000 次免费调用，可调 DeepSeek/Llama 等 | Key 填进 Cherry Studio 使用 |
| Groq / OpenRouter 免费模型 / Gemini 免费层 / Cloudflare Workers AI | 长期免费档 | 以各平台当日规则为准 |
| 智谱 GLM-4.7-Flash | 定价页标免费，200K 上下文 | — |

## 三、把免费额度用起来的实际入口

- 通用客户端：Cherry Studio、Chatbox（桌面＋手机）可填任意 OpenAI 兼容 API Key，是把免费额度用起来的实际入口。
- Kimi Code CLI（官方现役工具，命令 `kimi`）：`~/.kimi-code/config.toml` 的 providers 里可同时配置多家供应商：`type=kimi`（Moonshot 开放平台 Key）、`type=openai`（OpenAI 兼容，DeepSeek、Qwen 等改 base_url 即可）、`type=anthropic`（Claude 系列）；TUI 里输 `/provider` 可交互添加。注意：凭证只认 config.toml，shell 里 export 环境变量不生效（官方文档专门警告）。
- Kimi 消费端（手机 App、PC 客户端、网页版 kimi.com）：不能绑第三方 API，没有填第三方 API Key 或切换外部模型的入口，只能用 Kimi 自家模型与会员额度；Kimi 抽奖额度只能在 Kimi 自家端内用，不能导出为 API。

## 四、禁区

- 第三方转售/体验站来路不明，不用。
- 绑卡与验证码步骤由 Fan 本人完成，Muse 不经手。
- 免费额度以平台当日规则为准，领取前复核。
