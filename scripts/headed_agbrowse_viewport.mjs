const [port, widthText, heightText, origin] = process.argv.slice(2);
const width = Number(widthText);
const height = Number(heightText);
const timeoutMs = 10000;
if (!port || !Number.isInteger(width) || !Number.isInteger(height) || !origin) {
  throw new Error('usage: node headed_agbrowse_viewport.mjs <port> <width> <height> <origin>');
}

const tabs = await fetch(`http://127.0.0.1:${port}/json/list`, {
  signal: AbortSignal.timeout(timeoutMs),
}).then((response) => response.json());
const tab = tabs.find((item) => item.type === 'page' && String(item.url || '').startsWith(origin));
if (!tab?.webSocketDebuggerUrl) throw new Error(`no owned page found for ${origin}`);

const socket = new WebSocket(tab.webSocketDebuggerUrl);
const pending = new Map();
let nextId = 1;
const send = (method, params = {}) => {
  const id = nextId;
  nextId += 1;
  socket.send(JSON.stringify({id, method, params}));
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`${method}: CDP response timeout after ${timeoutMs}ms`));
    }, timeoutMs);
    pending.set(id, {resolve, reject, method, timer});
  });
};
socket.onmessage = (event) => {
  const message = JSON.parse(event.data);
  const entry = pending.get(message.id);
  if (!entry) return;
  pending.delete(message.id);
  clearTimeout(entry.timer);
  if (message.error) entry.reject(new Error(`${entry.method}: ${message.error.message}`));
  else entry.resolve(message.result || {});
};
await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error(`WebSocket open timeout after ${timeoutMs}ms`)), timeoutMs);
  socket.onopen = () => {
    clearTimeout(timer);
    resolve();
  };
  socket.onerror = (error) => {
    clearTimeout(timer);
    reject(error);
  };
});
await send('Emulation.setDeviceMetricsOverride', {
  width,
  height,
  deviceScaleFactor: 1,
  mobile: width <= 500,
});
await send('Emulation.setTouchEmulationEnabled', {enabled: width <= 500});
socket.close();
console.log(JSON.stringify({width, height, deviceScaleFactor: 1, targetId: tab.id, url: tab.url}));
