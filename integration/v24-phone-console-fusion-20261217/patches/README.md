# 相对现有手机控制台的最小改动

本目录不保存未脱敏的完整 diff；准确改动点如下，完整候选文件在 `host/`。

## 1. `phone.html`

在 `ops-grid` 之后、原 `#view` 之前加入显式空挂载点：

```html
<div id="v24-addon-wrap" aria-label="V2.4 增量适配区">
  <section id="v24-addon-slot"></section>
</div>
```

在原有 `load()` 的 `render();` 之后触发宿主刷新事件：

```js
try{ window.dispatchEvent(new CustomEvent("tntstar:v24-refresh")); }catch(e){}
```

在 `</body>` 前加载接入模块：

```html
<script type="module" src="/v24-addon/v24-phone-integration.mjs"></script>
```

同时只添加了作用于 `#v24-addon-slot` 的宿主样式；未修改原 tabbar、铃铛、审批沙箱和布局规则。

## 2. `project-master.py`

- 引入同目录 `v24_host_adapter`；
- 增加 `V24_ADDON_DIR`、`V24_SNAPSHOT_FILE`；
- 新增 `GET /v24-addon/<path:filename>`：白名单静态模块；
- 新增 `GET /api/v24/host-snapshot`：只读合成快照，`COORD_TOKEN` 存在时校验令牌。

未改动任何已有任务/消息/审批/Worker 路由的行为。
