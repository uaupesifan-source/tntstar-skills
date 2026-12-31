# 真实浏览器联调记录

验证环境：本机隔离副本 `127.0.0.1:5102`，与生产 5100 完全分离。

步骤：

1. 启动带 `COORD_TOKEN=local-test-token` 的隔离 Flask 副本。
2. Chromium 打开 `http://127.0.0.1:5102/phone?token=local-test-token`。
3. 页面加载后 `#v24-addon-slot` 出现内容，文本包含：
   - `智能体协作 · V2.4`
   - `隔离演示 · 非真实在线/费用 · 审批：主 Grok`
   - `TEST-DEMO-001 · WIN-01 · DONE · v6`
4. 原页面关键元素仍存在：`#avatars`、`#tabbar`、`script#tntstar-phone-bells`、`#muse-status-card`、`#win-worker-card`。
5. 430×932 视口下 `scrollWidth=430`，无横向溢出。

截图：`evidence/ui-smoke-desktop.png`、`evidence/ui-smoke-mobile.png`、`evidence/ui-smoke-mobile-panel.png`。
