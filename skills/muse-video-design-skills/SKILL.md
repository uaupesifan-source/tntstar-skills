---
name: muse-video-design-skills
collected_by: MUSE-01
source_region: UNKNOWN
---

# Muse 视频与设计技能索引（整理版）

> 来源：Muse 空闲研究与技能雷达台账（~/workspace/skill-radar/INVENTORY.md），2026-12-03 至 2026-12-08 五轮核查。
> 如实说明：以下仓库均为只读核查（读 README/SKILL.md/许可/结构）或仅登记，未执行代码、未安装技能、未调用付费接口；安装/执行须 Fan/总部确认后才做。星数为核查当日数字，变动快，以下轮直接核查为准。
> Muse 现状（2026-12-08）：没有官方技能商店、没有一键安装；技能用法是把 SKILL.md 全文贴进聊天。

## 一、短视频线：端到端工作流（首选）

| 技能 | 仓库 | 许可 | 星数 | 状态 | 用途 |
|---|---|---|---|---|---|
| Muse-animated-short-film | sonlovinbot-team/Muse-animated-short-film | MIT | 约 253 | 只读核查 | 动画短片端到端：想法→MP4，7 阶段＋10 条实战教训；语言为越南语，需译/适配中文 |
| stickman-video-director | kaomei/stickman-video-director | MIT | 10,092 | 网页核查 | 火柴人故事片端到端，18 种画风，A 模型引擎＋B 代码引擎；附“爆款 5 拍脚本法” |
| muse-video-skill | LuoJiangYong/muse-video-skill | MIT | 233 | 只读核查 | 视频创作虚拟剧组引擎：38 个标杆案例技法库 × 六角色协作；最近提交 2026-09-30 |
| muse-video-prompt-skill | masonmosen/muse-video-prompt-skill | MIT | 388 | 只读核查 | Muse 内置视频实战：六段式提示词模板→生成→多段拼接→抽帧验证 |
| muse-video-prompts | apimodels/muse-video-prompts | CC | 237 | 只读核查＋数据校验 | 205 条真实 Muse Video 提示词（68 位创作者），13 类；纯内容仓库无代码 |
| make-the-film | JamesDimachkie/make-the-film | Apache-2.0 | 509 | 只读核查 | 用代码渲染器（Python/NumPy/OpenGL）从零做短片＋合成配乐，不用视频生成模型 |

## 二、短视频线：代码渲染路线

| 技能 | 仓库 | 许可 | 星数 | 状态 | 用途 |
|---|---|---|---|---|---|
| hyperframes | heygen-com/hyperframes | Apache-2.0 | 97,238 | 网页核查 | HTML 渲染成视频（agent 写 HTML 即出 MP4）；本地 CLI 渲染免费，需 Node 22.19+ 与 FFmpeg；安装 `npx skills add heygen-com/hyperframes` |
| papercraft | xikhar/papercraft | MIT | 3,786 | 网页核查 | 立体书纸雕风格游戏/场景/视频（three.js 或 Canvas/SVG/CSS 浏览器渲染，不用图生模型）；安装 `npx skills add xikhar/papercraft` |
| pixelcore | xikhar/pixelcore | 未核 | 未核 | 仅登记 | 同作者的像素风场景/游戏/影片技能（零依赖 WebGL2 引擎），未核查 |

## 三、设计与质感

| 技能 | 仓库 | 许可 | 星数 | 状态 | 用途 |
|---|---|---|---|---|---|
| motion-design-skill | LottieFiles/motion-design-skill | MIT | 3,869 | 只读核查 | 迪士尼 12 项动画法则改编的 UI 动效技能；注意：SKILL.md 遇“要出 MP4/GIF”时会推销自家 Creator MCP（付费导出通道） |
| apple-design-skill | dickwu/apple-design-skill | MIT | 5,991 | 只读核查 | 按 Apple 人机界面指南（HIG）评审 iOS/macOS/跨平台 UI；含 123 页 HIG 原文、Liquid Glass 专章 |
| unslop-anything | erkamyaman/unslop-anything | MIT | 3,357 | 网页核查 | 找出并修复“AI 味”界面/UX；自带 45 条检测规则的检测器（读代码、无模型、无联网、无依赖）；安装 `npx unslop-anything`（Node 18+） |

## 四、通用技能合集与索引

| 技能 | 仓库 | 许可 | 星数 | 状态 | 用途 |
|---|---|---|---|---|---|
| muse-skills-collection | muse-skill-collection/muse-skills-collection | 多数 MIT/Apache-2.0，9 个 CC-BY-SA-4.0、1 个 AGPL-3.0、1 个非商用、51 个未声明 | 43 | 只读核查 | 293 个 Claude 侧技能转 Muse 格式，10 个主题包；技能包在 Releases 页按包下载 |
| muse-skills（300 条中文用法） | jasonbitsmith/muse-skills | 无 LICENSE 文件 | 1,164 | 只读核查 | 300 条中文 Muse 用法提示词库（README 单文件）；每条带“实话”注明做不到的部分，可作 X 帖选题库 |
| ai-money-maker-handbook | XiaomingX/ai-money-maker-handbook | Apache-2.0 | 约 8.2k | 只读核查 | AI 副业方案博物馆（555 文件）；内容偏思路索引、非手把手教程 |
| awesome-muse-skills | aicodedecode/awesome-muse-skills | 未核 | 2,384 条技能目录 | 只读核查 | 2,384 个技能目录的索引库，作选技能的索引用 |
| last30days-skill | mvanhorn/last30days-skill | MIT | 80,784 | 只读核查 | 跨源调研技能（Reddit/X/YouTube/TikTok/HN/Polymarket/GitHub 等 15+ 源，按真实互动打分）；免费源无需 key，X/YouTube/TikTok 需凭据或 cookie |
| ffmpeg-skill | kajisho5/ffmpeg-skill | MIT | 14,331 | 只读核查 | 本地 FFmpeg 剪辑技能，41 个工具；纯 Python 标准库、无云端、无 key |

## 五、其他 Muse 相关线索（仅登记，未核查）

- muse-tan（nyanshiba/muse-tan，MIT，468 星）：X 帖/整串/引用/长文只读抓取＋muse_mail_watcher（Hook 轮询收件箱）；走 X 非官方 syndication 端点，随时可能变/停，仅限单帖阅读、禁批量与轮询。
- free-claude-code（Alishahryar1/free-claude-code，AGPL-3.0，77,501 星）：本地代理，把 12 个编码 harness 路由到 61 家模型商；含 fcc-muse（Muse Code 路由）；安装走 curl|sh 脚本＋需各家 API key，须确认后执行。
- muse-delegate（amElnagdy/muse-delegate，MIT，2.7k 星）：把编码任务委派给 Muse Code 后台执行、再审 diff 落地。
- muse-phone-control（geisusu/muse-phone-control，约 5 星）：Muse 控安卓手机/平板与 Windows 电脑；星数极低、未核查，需设备与凭据。
- muse-gadget-sdk（facebookincubator/muse-gadget-sdk，Apache 2.0）：Muse 接 ESP32/树莓派等硬件的官方 SDK；每个 gadget 须领 SDK token（进固件、按标识物对待、泄漏即吊销）。
- Nic 的 muse-skills（2026-11-24 公开，8 个技能）：where-were-we、blockers、upgrades-scan、ship、narrative-docs-update、baton-pass、sidechat-tidy、local-adversarial-review；长聊管理类，未核查。
- inference-sh/skills（ai-image-generation / ai-video-generation / twitter-automation，2026-12-02 榜单各约 416,000 安装量）：均需 inference.sh CLI 登录，twitter-automation 另需 X API；付费/凭据门槛未核。
- notfair-plugin（nowork-studio/notfair-plugin，4,367 星）：SEO/GEO/营销类 agent 技能集；许可与内容未核。
- imagineVid/Awesome-muse-video-prompts-and-skills（16 星）：Muse 视频提示词＋真实成片对照案例库，未核查。
- go-bot（xyc999-ai/go-bot，MIT，1,100+ 星）：BYOM 的 Muse/Grok Bot/dots 风格 agent 框架，自带插件市场，非 Muse 原生。

## 六、已弃（不要再试）

- oMLX（jundot/omlx，Apache-2.0，24,552 星）：仅 Apple Silicon＋macOS 15，Fan 的 Mac 是 Intel（MacBookPro15,1），跑不了；本机 Linux VM 也跑不了。
- erwindassen/muse-skill：GitHub 仓库地址实测 404，公开不可取。
- better-ui 技能（jakubkrehel/skills）：内容已核实（纯设计说明、无脚本），安装被风险检查拦下，待 Fan 一句「承担风险，继续装 better-ui」。

## 七、怎么用（直接可用）

1. 打开上面仓库的 SKILL.md，全文复制。
2. 贴进 Muse 聊天（Muse 没有一键安装，技能＝提示词模板）。
3. 按技能里的步骤做；要花钱、要凭据、要安装脚本的，先报 Fan/总部确认再执行。
