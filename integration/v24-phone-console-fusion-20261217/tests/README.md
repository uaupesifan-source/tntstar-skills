# 测试说明

```powershell
# 需要安装 Flask 的 Python 3.12 运行；Node 24+
python tests\run_tests.py
```

覆盖：

- `test_panel.mjs`：总部 RC1 面板 8 项测试（投影、拒绝覆盖、卸载、并发响应、XSS 文本等）
- `test_host_snapshot.py`：快照白名单、非法模式拒绝、宿主关键 DOM 保留、公开副本脱敏扫描
- `test_flask_routes.py`：`/phone`、`/v24-addon/*` 白名单、`/api/v24/host-snapshot` 鉴权
- `node --check` 与 Python `py_compile` 语法检查
