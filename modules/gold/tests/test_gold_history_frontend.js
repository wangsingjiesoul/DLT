// node --test modules/gold/tests/test_gold_history_frontend.js；仅验证本地交互，不访问线上服务。
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");
const settled = () => new Promise((resolve) => setImmediate(resolve));
class Node {
  constructor() {
    this.textContent = ""; this.value = ""; this.disabled = false;
    this.attrs = {}; this.children = []; this.listeners = {}; this.classes = new Set();
    this.classList = { add: (...v) => v.forEach((x) => this.classes.add(x)), remove: (...v) => v.forEach((x) => this.classes.delete(x)) };
  }
  append(...v) {
    for (const child of v) {
      if (child.parentElement) child.parentElement.children = child.parentElement.children.filter((item) => item !== child);
      child.parentElement = this; this.children.push(child);
    }
  }
  replaceChildren(...v) { this.children = v; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(k, fn) { this.listeners[k] = fn; }
  event(k, v = {}) { return this.listeners[k]?.({ preventDefault() {}, ...v }); }
  setCustomValidity(v) { this.validityMessage = v; }
  getBoundingClientRect() { return { width: 900, left: 0 }; }
  focus() { this.focused = true; }
  showModal() { this.open = true; }
  close() { this.open = false; this.event("close"); }
  setPointerCapture(id) { this.pointerCapture = id; }
  hasPointerCapture(id) { return this.pointerCapture === id; }
  releasePointerCapture() { this.pointerCapture = null; }
}
function page(fetch) {
  const nodes = {}, node = (id) => nodes[id] ||= new Node();
  const periods = ["30", "90", "365", "all"].map((days) => Object.assign(new Node(), { dataset: { days } }));
  node("goldHistoryForm").querySelectorAll = () => periods;
  node("goldHistoryForm").reportValidity = () => !node("goldEndDate").validityMessage;
  node("goldHistoryChart").parentElement = new Node();
  node("goldChartDock").append(node("goldChartFigure"));
  const body = new Node();
  const context = vm.createContext({ document: { body, getElementById: node, createElement: () => new Node(), createElementNS: () => new Node() }, fetch, URLSearchParams, AbortController, window: { addEventListener() {} } });
  vm.runInContext(readFileSync("modules/gold/web/gold-history.js", "utf8"), context);
  return { nodes, periods, body };
}
const records = [
  { trade_date: "2026-12-01", open_price: "780.000000", close_price: "779.990000", high_price: "786.000000", low_price: "768.200000", volume_kg: null, turnover_cny: null },
  { trade_date: "2026-12-02", open_price: "784.000000", close_price: "773.800000", high_price: "787.700000", low_price: "766.510000", volume_kg: null, turnover_cny: null },
  { trade_date: "2026-12-03", open_price: "779.000000", close_price: "786.000000", high_price: "791.000000", low_price: "776.020000", volume_kg: null, turnover_cny: null },
];
function backend(url, empty = false) {
  const data = { instrument: "AU9999-CNY-SPOT", unit: "CNY/gram", items: empty ? [] : records, total: empty ? 0 : 41, total_pages: empty ? 1 : 3 };
  return { ok: true, json: async () => data };
}
test("initial filters drive both views, prices render, and null volume stays missing", async () => {
  const calls = [];
  const { nodes } = page(async (url, opts) => { calls.push([url, opts]); return backend(url); });
  await settled();
  assert.equal(calls.length, 2);
  assert.ok(calls.every(([, opts]) => opts.cache === "no-store"));
  const table = new URL(calls[0][0], "https://local.test"), chart = new URL(calls[1][0], "https://local.test");
  assert.equal(table.searchParams.get("start_date"), chart.searchParams.get("start_date"));
  assert.equal(table.searchParams.get("page_size"), "20");
  assert.equal(nodes.goldHistoryRows.children[0].children[5].textContent, "—");
  assert.equal(nodes.goldHistoryLast.textContent, "786.00");
  assert.equal(nodes.goldHistoryHigh.textContent, "791.00");
  assert.equal(nodes.goldHistoryLow.textContent, "766.51");
  assert.equal(nodes.goldHistoryChange.textContent, "+0.77%");
  assert.equal(nodes.goldHistoryChart.attrs.hidden, undefined);
  assert.equal(nodes.goldHistoryChart.children.filter((v) => v.attrs.class === "gold-candle").length, 3);
  nodes.goldHistoryChart.event("keydown", { key: "Home" });
  assert.ok(nodes.goldChartDetail.textContent.includes("2026-12-01"));
});
test("daily candles use high-low wicks and open-close bodies; switching reuses fetched data", async () => {
  const calls = [];
  const { nodes } = page(async (url) => { calls.push(url); return backend(url); });
  await settled();
  const candles = nodes.goldHistoryChart.children.filter((v) => v.attrs.class === "gold-candle");
  assert.ok(candles[0].children[1].attrs.class.includes("gold-candle-fall"));
  assert.ok(candles[2].children[1].attrs.class.includes("gold-candle-rise"));
  const [wick, body] = candles[2].children;
  assert.ok(Number(wick.attrs.y1) < Number(body.attrs.y));
  assert.ok(Number(wick.attrs.y2) > Number(body.attrs.y) + Number(body.attrs.height));
  nodes.goldHistoryChart.event("keydown", { key: "Home" });
  assert.ok(nodes.goldChartDetail.textContent.includes("开 780.00 / 高 786.00 / 低 768.20 / 收 779.99"));
  nodes.goldChartLine.event("click");
  assert.equal(nodes.goldChartLine.attrs["aria-pressed"], "true");
  assert.equal(nodes.goldChartCandles.attrs["aria-pressed"], "false");
  assert.ok(nodes.goldHistoryChart.children.some((v) => v.attrs.class === "gold-chart-line"));
  assert.ok(nodes.goldChartDetail.textContent.includes("收盘 779.99"));
  assert.equal(calls.length, 2);
  nodes.goldChartCandles.event("click");
  nodes.goldHistoryChart.event("keydown", { key: "End" });
  assert.ok(nodes.goldChartDetail.textContent.includes("2026-12-03"));
  assert.equal(calls.length, 2);
});
test("missing open prices or invalid OHLC reject the chart rather than inventing candles", async () => {
  for (const invalid of [{ ...records[0], open_price: undefined }, { ...records[0], open_price: "800.00" }]) {
    const { nodes } = page(async () => ({ ok: true, json: async () => ({ instrument: "AU9999-CNY-SPOT", unit: "CNY/gram", items: [invalid], total: 1, total_pages: 1 }) }));
    await settled();
    assert.equal(nodes.goldHistoryChart.attrs.hidden, "");
    assert.equal(nodes.goldChartMessage.textContent, "历史图表数据格式异常");
  }
});
test("one flat trading day remains visible and responds to keyboard selection", async () => {
  const item = { ...records[0], open_price: "780.00", close_price: "780.00", high_price: "780.00", low_price: "780.00" };
  const { nodes } = page(async () => ({ ok: true, json: async () => ({ instrument: "AU9999-CNY-SPOT", unit: "CNY/gram", items: [item], total: 1, total_pages: 1 }) }));
  await settled();
  const candle = nodes.goldHistoryChart.children.find((v) => v.attrs.class === "gold-candle");
  assert.ok(candle.children[1].attrs.class.includes("gold-candle-flat"));
  assert.ok(Number(candle.children[1].attrs.height) > 0);
  nodes.goldHistoryChart.event("keydown", { key: "ArrowLeft" });
  assert.ok(nodes.goldChartDetail.textContent.includes("2026-12-01"));
});
test("pagination and page size reload only the table and preserve the complete chart", async () => {
  const calls = [];
  const { nodes } = page(async (url) => { calls.push(url); return backend(url); });
  await settled(); const chartNodes = nodes.goldHistoryChart.children;
  nodes.goldHistoryNext.event("click"); await settled();
  assert.ok(calls.at(-1).includes("page=2"));
  assert.strictEqual(nodes.goldHistoryChart.children, chartNodes);
  nodes.goldHistoryPageSize.value = "50"; nodes.goldHistoryPageSize.event("change"); await settled();
  assert.ok(calls.at(-1).includes("page=1&page_size=50"));
  nodes.goldHistoryOrder.value = "asc"; nodes.goldHistoryOrder.event("change"); await settled();
  assert.ok(calls.at(-1).includes("order=asc"));
  assert.equal(calls.filter((url) => url.includes("/series")).length, 1);
});
test("all range resets page and removes date constraints", async () => {
  const calls = [];
  const { nodes, periods } = page(async (url) => { calls.push(url); return backend(url); });
  await settled(); nodes.goldHistoryNext.event("click"); await settled();
  periods[3].event("click"); await settled();
  assert.equal(nodes.goldStartDate.value, ""); assert.equal(nodes.goldEndDate.value, "");
  assert.ok(calls.at(-2).includes("page=1")); assert.ok(!calls.at(-1).includes("start_date"));
  assert.equal(periods[3].attrs["aria-pressed"], "true");
});
test("empty and failed requests clear prior chart and report useful status", async () => {
  let mode = "normal";
  const { nodes } = page(async (url) => mode === "failed" ? { ok: false, json: async () => ({ error: "历史行情尚未启用" }) } : backend(url, mode === "empty"));
  await settled(); mode = "empty"; nodes.goldHistoryForm.event("submit"); await settled();
  assert.equal(nodes.goldHistoryChart.attrs.hidden, ""); assert.equal(nodes.goldHistoryLast.textContent, "—");
  assert.equal(nodes.goldHistoryNext.disabled, true); assert.ok(nodes.goldHistoryStatus.textContent.includes("共 0"));
  mode = "failed"; nodes.goldHistoryForm.event("submit"); await settled();
  assert.equal(nodes.goldHistoryStatus.textContent, "历史行情尚未启用");
  assert.equal(nodes.goldChartMessage.textContent, "历史行情尚未启用");
});
test("older async responses cannot replace a newer date query", async () => {
  const pending = [];
  const { nodes, periods } = page((url) => new Promise((resolve) => pending.push({ url, resolve })));
  periods[3].event("click");
  pending[2].resolve(backend(pending[2].url, true)); pending[3].resolve(backend(pending[3].url, true)); await settled();
  pending[0].resolve(backend(pending[0].url)); pending[1].resolve(backend(pending[1].url)); await settled();
  assert.equal(nodes.goldHistoryLast.textContent, "—"); assert.ok(nodes.goldHistoryStatus.textContent.includes("共 0"));
});
test("invalid date ordering stops query; editing dates clears custom validity", async () => {
  const calls = [];
  const { nodes } = page(async (url) => { calls.push(url); return backend(url); });
  await settled(); nodes.goldStartDate.value = "2026-12-03"; nodes.goldEndDate.value = "2026-12-01";
  nodes.goldHistoryForm.event("submit"); assert.equal(calls.length, 2);
  assert.equal(nodes.goldEndDate.validityMessage, "结束日期不能早于开始日期");
  nodes.goldEndDate.value = "2026-12-03"; nodes.goldEndDate.event("input"); nodes.goldHistoryForm.event("submit"); await settled();
  assert.equal(calls.length, 4);
});

const longRecords = Array.from({ length: 45 }, (_, i) => ({
  ...records[i % records.length], trade_date: new Date(Date.UTC(2026, 9, 1 + i)).toISOString().slice(0, 10),
}));
const longBackend = async () => ({ ok: true, json: async () => ({
  instrument: "AU9999-CNY-SPOT", unit: "CNY/gram", items: longRecords, total: longRecords.length, total_pages: 3,
}) });
const candles = (nodes) => nodes.goldHistoryChart.children.filter((item) => item.attrs.class === "gold-candle");

test("zoom and pan preserve query metrics, table and loaded data; reset restores all dates", async () => {
  const calls = [];
  const { nodes } = page(async (url) => { calls.push(url); return longBackend(); });
  await settled();
  const table = nodes.goldHistoryRows.children, last = nodes.goldHistoryLast.textContent;
  assert.equal(candles(nodes).length, 45);
  nodes.goldChartZoomIn.event("click");
  assert.equal(candles(nodes).length, 31);
  assert.ok(nodes.goldChartRange.textContent.includes("31 / 45"));
  assert.equal(nodes.goldChartPanRight.disabled, true);
  nodes.goldChartPanLeft.event("click");
  assert.equal(nodes.goldChartPanRight.disabled, false);
  assert.ok(candles(nodes)[0].attrs["data-date"] < longRecords[14].trade_date);
  nodes.goldChartTimeline.value = "0"; nodes.goldChartTimeline.event("input");
  assert.equal(candles(nodes)[0].attrs["data-date"], longRecords[0].trade_date);
  nodes.goldChartLine.event("click");
  assert.ok(nodes.goldChartRange.textContent.includes("31 / 45"));
  nodes.goldChartCandles.event("click");
  for (let i = 0; i < 10; i++) nodes.goldChartZoomIn.event("click");
  assert.equal(candles(nodes).length, 5);
  assert.equal(nodes.goldChartZoomIn.disabled, true);
  nodes.goldChartReset.event("click");
  assert.equal(candles(nodes).length, 45);
  assert.equal(nodes.goldChartReset.disabled, true);
  assert.equal(nodes.goldHistoryLast.textContent, last);
  assert.strictEqual(nodes.goldHistoryRows.children, table);
  assert.equal(calls.length, 2);
});

test("wheel anchors to pointer and only consumes scrolling when zoom changes", async () => {
  const { nodes } = page(longBackend); await settled();
  const chart = nodes.goldHistoryChart;
  let prevented = 0;
  const event = { clientX: 66, deltaY: -10, preventDefault() { prevented++; } };
  chart.event("wheel", { ...event, ctrlKey: true });
  assert.equal(candles(nodes).length, 45); assert.equal(prevented, 0);
  chart.event("wheel", event);
  assert.equal(candles(nodes)[0].attrs["data-date"], longRecords[0].trade_date);
  assert.equal(candles(nodes).length, 36); assert.equal(prevented, 1);
  for (let i = 0; i < 15; i++) chart.event("wheel", event);
  assert.equal(candles(nodes).length, 5);
  const atMinimum = prevented;
  chart.event("wheel", event); assert.equal(prevented, atMinimum);
  chart.event("dblclick"); assert.equal(candles(nodes).length, 45);
  chart.event("wheel", { ...event, deltaY: 10 }); assert.equal(prevented, atMinimum);
});

test("horizontal drag pans while vertical touch movement leaves page scrolling intact", async () => {
  const { nodes } = page(longBackend); await settled();
  const chart = nodes.goldHistoryChart;
  nodes.goldChartZoomIn.event("click");
  const before = candles(nodes)[0].attrs["data-date"];
  let prevented = 0;
  chart.event("pointerdown", { pointerId: 1, button: 0, clientX: 400, clientY: 100 });
  chart.event("pointermove", { pointerId: 1, clientX: 402, clientY: 200, preventDefault() { prevented++; } });
  assert.equal(candles(nodes)[0].attrs["data-date"], before); assert.equal(prevented, 0);
  chart.event("pointercancel");
  chart.event("pointerdown", { pointerId: 2, button: 0, clientX: 400, clientY: 100 });
  chart.event("pointermove", { pointerId: 2, clientX: 600, clientY: 101, preventDefault() { prevented++; } });
  assert.ok(candles(nodes)[0].attrs["data-date"] < before); assert.equal(prevented, 1);
  assert.equal(chart.attrs["data-dragging"], "true");
  chart.event("pointerup");
  assert.equal(chart.attrs["data-dragging"], undefined); assert.equal(chart.pointerCapture, null);
});

test("keyboard moves beyond visible bounds, zooms and resets; new filters reset the window", async () => {
  const { nodes } = page(longBackend); await settled();
  const chart = nodes.goldHistoryChart;
  chart.event("keydown", { key: "+" });
  chart.event("keydown", { key: "Home" });
  const first = candles(nodes)[0].attrs["data-date"];
  chart.event("keydown", { key: "ArrowLeft" });
  assert.ok(candles(nodes)[0].attrs["data-date"] < first);
  assert.ok(nodes.goldChartDetail.textContent.includes(candles(nodes)[0].attrs["data-date"]));
  chart.event("keydown", { key: "End" });
  chart.event("keydown", { key: "ArrowRight" });
  assert.ok(nodes.goldChartDetail.textContent.includes(candles(nodes).at(-1).attrs["data-date"]));
  chart.event("keydown", { key: "0" }); assert.equal(candles(nodes).length, 45);
  nodes.goldChartZoomIn.event("click");
  nodes.goldHistoryForm.event("submit"); await settled();
  assert.equal(candles(nodes).length, 45);
});

test("expanded dialog reuses the chart and restores view, scrolling and entry focus on close", async () => {
  const calls = [];
  const { nodes, body } = page(async (url) => { calls.push(url); return longBackend(); }); await settled();
  nodes.goldChartZoomIn.event("click");
  const range = nodes.goldChartRange.textContent;
  nodes.goldHistoryChart.parentElement.getBoundingClientRect = () => ({ width: 1100, height: 550, left: 0 });
  nodes.goldChartExpand.event("click");
  assert.equal(nodes.goldChartDialog.open, true);
  assert.strictEqual(nodes.goldChartFigure.parentElement, nodes.goldChartDialogBody);
  assert.equal(nodes.goldHistoryChart.attrs.viewBox, "0 0 1100 550");
  assert.ok(body.classes.has("gold-chart-open"));
  assert.equal(nodes.goldChartExpand.attrs["aria-expanded"], "true");
  nodes.goldChartClose.event("click");
  assert.equal(nodes.goldChartDialog.open, false);
  assert.strictEqual(nodes.goldChartFigure.parentElement, nodes.goldChartDock);
  assert.ok(!body.classes.has("gold-chart-open"));
  assert.equal(nodes.goldChartExpand.attrs["aria-expanded"], "false");
  assert.equal(nodes.goldChartExpand.focused, true);
  assert.equal(nodes.goldChartRange.textContent, range); assert.equal(calls.length, 2);
});

test("empty and failed queries disable zoom; a single trading day cannot be over-zoomed", async () => {
  for (const items of [[], [records[0]]]) {
    const { nodes } = page(async () => ({ ok: true, json: async () => ({
      instrument: "AU9999-CNY-SPOT", unit: "CNY/gram", items, total: items.length, total_pages: 1,
    }) }));
    await settled();
    assert.equal(nodes.goldChartZoomIn.disabled, true); assert.equal(nodes.goldChartTimeline.disabled, true);
    nodes.goldHistoryChart.event("wheel", { clientX: 100, deltaY: -1 });
    assert.equal(candles(nodes).length, items.length);
  }
});
