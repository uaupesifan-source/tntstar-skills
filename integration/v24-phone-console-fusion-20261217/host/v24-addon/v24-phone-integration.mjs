// TNTSTAR 手机控制台 × V2.4 RC1 只读增量面板接入层。
// 说明：本文件只调用宿主授权的只读快照；不写数据库、不改原 DOM、不创建第二台账。
import { mountRC1Panel } from './v24-panel.mjs';

const SLOT_ID = 'v24-addon-slot';
const SNAPSHOT_PATH = '/api/v24/host-snapshot';

function tokenFromLocation() {
  try {
    const q = new URLSearchParams(globalThis.location.search);
    return q.get('token') || q.get('tok') || '';
  } catch {
    return '';
  }
}

export async function fetchHostSnapshot() {
  const token = tokenFromLocation();
  const headers = { Accept: 'application/json' };
  if (token) headers['X-Coord-Token'] = token;
  const res = await fetch(SNAPSHOT_PATH, {
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (!res.ok) throw new Error('host snapshot unavailable');
  return res.json();
}

export function mountPhoneV24({
  doc = globalThis.document,
  win = globalThis.window,
  fetchSnapshot = fetchHostSnapshot,
} = {}) {
  if (!doc || !win) return null;
  const slot = doc.getElementById(SLOT_ID);
  if (!slot) return null;
  // 明确要求宿主提供空槽；已有内容时拒绝覆盖原界面。
  if (slot.firstChild) return null;

  const panel = mountRC1Panel(slot, { getSnapshot: fetchSnapshot });
  const onVisibility = () => {
    if (!doc.hidden) panel.refresh();
  };
  const onRefreshEvent = () => panel.refresh();
  doc.addEventListener('visibilitychange', onVisibility);
  win.addEventListener('tntstar:v24-refresh', onRefreshEvent);

  const dispose = () => {
    panel.dispose();
    doc.removeEventListener('visibilitychange', onVisibility);
    win.removeEventListener('tntstar:v24-refresh', onRefreshEvent);
  };
  win.addEventListener('pagehide', dispose, { once: true });

  panel.refresh();
  return { refresh: () => panel.refresh(), dispose };
}

function autoload() {
  if (!globalThis.window || !globalThis.document) return;
  if (!globalThis.window.TNTSTARV24Addon) {
    globalThis.window.TNTSTARV24Addon = mountPhoneV24();
  }
}

if (globalThis.document) {
  if (globalThis.document.readyState === 'loading') {
    globalThis.document.addEventListener('DOMContentLoaded', autoload, { once: true });
  } else {
    autoload();
  }
}
