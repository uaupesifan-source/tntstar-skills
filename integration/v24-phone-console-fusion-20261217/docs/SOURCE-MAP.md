# 源码基线与准确路径

## 私有仓证据基线

- repo：`uaupesifan-source/tntstar`（private）
- base branch：`main`
- base commit：`083e374eecdb218c95e2e09c4a244283dfc5b968`
- 12/14 证据 commit：`a19e011e9f4ca744492c82987f8cb5f14c7eb898`
- 证据分支：`codex/win01-integration-evidence-20261214`
- W00 契约子路径：`docs/contracts/W00_INTERFACE_CONTRACT.md`
- W00 契约 SHA256：`66A5DC3E6682D24C1CBA1619905BF4C8ECFC31748D24BB12A94D906DE75F58F6`

总部侧反馈该私有仓读取返回 404，因此本公开目录提供脱敏后的可读副本；完整未脱敏原件仍以私有仓与 Windows 本机为准。

## 手机控制台源码（原件基线）

| 文件 | 私有/本机原件路径 | 字节 | SHA256 |
|---|---|---:|---|
| `phone.html` | `C:\Users\<user>\Documents\Codex\2026-10-08\za\outputs\project-coordinator\phone.html` | 169,972 | `1D5850DE0BF0E83BA5330DF736A20E6A8D024171713D58FD660D036054158167` |
| `dashboard.html` | 同目录 `dashboard.html` | 19,799 | `2F95F4B15FA0259BACA34D5736B4AE3043BC87C73E485E726DB69185ED1F16BE` |
| `project-master.py` | 同目录 `project-master.py` | 328,908 | `612D96E7800D389AEE980B913721B5E8AED00D510B1A196C8BBEB614C6A72A52` |
| `tntstar-phone-bells.js` | 同目录 `tntstar-phone-bells.js` | 7,456 | `D9F564EE9C1BB8D93A1DDE27142CBD7E6A715482A8F257C5A731407B2EA2836D` |

## 总部 V2.4 RC1 增量适配包

- 原始 ZIP：`TNTSTAR-V2.4-RC1-incremental-adapter.zip`
- ZIP SHA256：`E9C5CEAF488AB0B66DF08C3A15F8F9FA2FE53F3EF2FE92B911CB0EE2B0937B84`
- `v24-panel.mjs`：4,020 B，SHA256 `ABB7BBA83D247EAF62A2ADD01594D274D0903196063E43753E6097D2369069B9`
- 接入合同：`mountRC1Panel(existingExplicitEmptySlot, { getSnapshot })`；不 fetch、不写 storage、不建 timer、不覆盖原 DOM、不注入全局样式。

## Windows 0.172.0 实际客户端与渲染层入口

| 项目 | 路径或子路径 | 字节 | SHA256 |
|---|---|---:|---|
| 安装包 | `TNTSTAR-0.172.0-win-x64.zip` | 108,454,038 | `19BA6D71023AB2A9EB9DB823ADFFADB1B861C10845074015BC4AFADE1151E7B4` |
| 打包 ASAR | `resources/app.asar` | 3,755,306 | `CBB083D5E03014D8E034DE82471FC4B4C4133599BC5C3D92565077856E8EE499` |
| 主进程入口 | `resources/app.asar/main.js` | 52,254 | `458A32B4870C052FBB67A7D696D039F6FB21EE787C303F2BDB00642BA4845164` |
| 渲染层入口 | `resources/app.asar/index.html` | 24,919 | `039CFFDBB9787D9F5CAC258997CDA012B2E9A203E9D2393319EAD617D9BD9E7C` |
| 渲染逻辑 | `resources/app.asar/renderer.js` | 116,857 | `140B63A718D0E9628E3890963609F2C6E97EB9A8D248E7CFC4B8AFBAFED3798B` |
| 预加载桥 | `resources/app.asar/preload.js` | 5,849 | `919D22D98F1C80C38041498ECF9936A980D7F6DC0D198DC5CA2688B02170C49C` |
| 版本声明 | `resources/app.asar/package.json` | 356 | `D2B5A7E8E971E4B4799D9870BFF9D78AD329C80AC0460647B11A3DB045EBCE4A` |

`main.js` 使用 `BrowserWindow` + `mainWindow.loadFile(path.join(__dirname, 'index.html'))` 加载渲染层；`preload.js` 通过 `contextBridge` 暴露受控 API。0.172.0 实际运行截图见邮件附件与 `evidence/` 说明，截图显示“应用 TNTSTAR v0.172.0（已打包）”。

## 实际运行版本

- 手机控制台当前 `/health.code_version`：`2026-11-19.1`
- 手机控制台运行入口：Tailnet 内 `http://<tailnet-host>:5100/phone`（本公开副本已脱敏）
- 手机控制台 `/phone` 与根路径 `/`（302）已经同源到 `phone.html`；运维面板仍为 `/dashboard`
