// 历史日线独立于即时报价。筛选提交后，表格分页与整段曲线共用同一日期范围。
(() => {
  const byId = (id) => document.getElementById(id);
  const form = byId("goldHistoryForm");
  if (!form) return;
  const svg = byId("goldHistoryChart");
  const periods = Array.from(form.querySelectorAll("[data-days]"));
  const ns = "http://www.w3.org/2000/svg";
  const money = (value) => value == null ? "—" : Number(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 6 });
  let filters = {}, page = 1, totalPages = 1, pageSize = 20, order = "desc";
  let tableRequest = 0, chartRequest = 0, tableController, chartController;
  let points = [], focusIndex = 0, chartGeometry, chartMode = "candles";
  let viewStart = 0, viewCount = 0, drag;
  const figure = byId("goldChartFigure"), dialog = byId("goldChartDialog");

  function chartControls() {
    const zoomed = viewCount > 0 && viewCount < points.length;
    byId("goldChartZoomIn").disabled = viewCount <= Math.min(5, points.length);
    byId("goldChartZoomOut").disabled = !zoomed;
    byId("goldChartReset").disabled = !zoomed;
    byId("goldChartPanLeft").disabled = !zoomed || viewStart === 0;
    byId("goldChartPanRight").disabled = !zoomed || viewStart + viewCount === points.length;
    const timeline = byId("goldChartTimeline");
    timeline.disabled = !zoomed; timeline.max = Math.max(0, points.length - viewCount); timeline.value = viewStart;
    timeline.setAttribute("aria-valuetext", points.length ? `${points[viewStart].trade_date} 至 ${points[viewStart + viewCount - 1].trade_date}` : "暂无行情");
    svg.setAttribute("data-zoomed", String(zoomed));
  }

  function setWindow(start, count) {
    if (!points.length) return false;
    const nextCount = Math.max(Math.min(5, points.length), Math.min(points.length, Math.round(count)));
    const nextStart = Math.max(0, Math.min(points.length - nextCount, Math.round(start)));
    if (viewStart === nextStart && viewCount === nextCount) return false;
    viewStart = nextStart; viewCount = nextCount;
    focusIndex = Math.max(viewStart, Math.min(viewStart + viewCount - 1, focusIndex));
    drawChart(); return true;
  }

  function zoom(factor, position) {
    if (!points.length) return false;
    const anchor = position ?? (focusIndex - viewStart + .5) / viewCount;
    const count = Math.max(Math.min(5, points.length), Math.min(points.length, Math.round(viewCount * factor)));
    return setWindow(viewStart + anchor * (viewCount - count), count);
  }

  function resetWindow() { setWindow(0, points.length); }
  function pan(direction) { setWindow(viewStart + direction * Math.max(1, Math.round(viewCount / 3)), viewCount); }

  function pointerPosition(event) {
    const bounds = svg.getBoundingClientRect(), g = chartGeometry;
    const localX = (event.clientX - bounds.left) / bounds.width * g.width;
    return Math.max(0, Math.min(1, (localX - g.left) / (g.right - g.left)));
  }

  function chartHint() {
    return chartMode === "candles" ? "移动到 K 线或使用左右方向键查看开高低收" : "移动到曲线或使用左右方向键查看收盘价";
  }

  function text(id, value) { byId(id).textContent = value; }
  function params(extra = {}) {
    return new URLSearchParams({ ...filters, ...extra }).toString();
  }
  function tableMessage(message) {
    const row = document.createElement("tr"), cell = document.createElement("td");
    cell.colSpan = 7; cell.className = "gold-table-message"; cell.textContent = message;
    row.append(cell); byId("goldHistoryRows").replaceChildren(row);
  }
  function controls(loading = false, failed = false) {
    byId("goldHistoryPrev").disabled = loading || failed || page <= 1;
    byId("goldHistoryNext").disabled = loading || failed || page >= totalPages;
    byId("goldHistoryJump").disabled = loading || failed || totalPages <= 1;
    byId("goldHistoryPageNumber").max = totalPages;
    byId("goldHistoryPageNumber").value = page;
    text("goldHistoryPageInfo", `第 ${page} / ${totalPages} 页`);
  }
  async function jsonRequest(url, signal) {
    const response = await fetch(url, { cache: "no-store", signal });
    let payload;
    try { payload = await response.json(); } catch { throw new Error("历史行情响应异常，请稍后重试"); }
    if (!payload || typeof payload !== "object") throw new Error("历史行情响应异常，请稍后重试");
    if (!response.ok) throw new Error(payload.error || `历史行情读取失败（HTTP ${response.status}）`);
    if (!Array.isArray(payload.items) || payload.instrument !== "AU9999-CNY-SPOT" || payload.unit !== "CNY/gram") throw new Error("历史行情格式异常");
    return payload;
  }
  async function loadTable(nextPage = 1) {
    const request = ++tableRequest;
    tableController?.abort(); tableController = new AbortController();
    page = nextPage; controls(true); tableMessage("正在查询…");
    byId("goldHistoryRows").setAttribute("aria-busy", "true");
    byId("goldHistoryStatus").classList.remove("error-text");
    text("goldHistoryStatus", "正在读取每日行情…");
    try {
      const data = await jsonRequest(`/api/gold/history?${params({ page, page_size: pageSize, order })}`, tableController.signal);
      if (request !== tableRequest) return;
      if (!Number.isInteger(data.total_pages) || data.total_pages < 1 || !Number.isInteger(data.total) || data.total < 0) throw new Error("历史分页信息异常");
      totalPages = data.total_pages;
      // 筛选结果可能在翻页前发生变化，越过末页时重新取最后一页。
      if (page > totalPages) { loadTable(totalPages); return; }
      if (!data.items.length) tableMessage("这个日期范围内暂无已入库行情，换个时间看看。");
      else {
        const rows = data.items.map((item) => {
          const row = document.createElement("tr");
          [item.trade_date, ...["open_price", "high_price", "low_price", "close_price", "volume_kg", "turnover_cny"].map((key) => money(item[key]))].forEach((value, index) => {
            const cell = document.createElement(index === 0 ? "th" : "td");
            if (index === 0) cell.scope = "row";
            if (index === 4) cell.className = "gold-table-close";
            cell.textContent = value; row.append(cell);
          });
          return row;
        });
        byId("goldHistoryRows").replaceChildren(...rows);
      }
      const start = data.total ? (page - 1) * pageSize + 1 : 0;
      text("goldHistoryStatus", `共 ${data.total.toLocaleString("zh-CN")} 个交易日 · 当前 ${start}–${Math.min(page * pageSize, data.total)} 条`);
      controls();
    } catch (error) {
      if (request !== tableRequest || error.name === "AbortError") return;
      tableMessage("行情暂未加载，请稍后点击「查询」重试。");
      text("goldHistoryStatus", error.message); byId("goldHistoryStatus").classList.add("error-text");
      totalPages = 1; page = 1; controls(false, true);
    } finally {
      if (request === tableRequest) byId("goldHistoryRows").setAttribute("aria-busy", "false");
    }
  }
  function clearChart(message) {
    points = []; chartGeometry = null; viewStart = 0; viewCount = 0; endDrag();
    svg.replaceChildren(); svg.setAttribute("hidden", "");
    byId("goldChartMessage").hidden = false; text("goldChartMessage", message);
    ["goldHistoryLast", "goldHistoryChange", "goldHistoryHigh", "goldHistoryLow"].forEach((id) => text(id, "—"));
    byId("goldHistoryChange").classList.remove("gold-rise", "gold-fall");
    text("goldHistoryLastDate", "等待历史数据"); text("goldChartRange", "—");
    text("goldChartDetail", chartHint());
    chartControls();
  }
  function element(tag, attrs = {}, content) {
    const node = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    if (content != null) node.textContent = content;
    return node;
  }
  function highlight(index) {
    if (!points.length || !chartGeometry) return;
    focusIndex = Math.max(viewStart, Math.min(viewStart + viewCount - 1, index));
    const item = points[focusIndex], { x, y, top, bottom, cursor, dot } = chartGeometry;
    cursor.setAttribute("x1", x(item)); cursor.setAttribute("x2", x(item));
    cursor.setAttribute("y1", top); cursor.setAttribute("y2", bottom);
    dot.setAttribute("cx", x(item)); dot.setAttribute("cy", y(Number(item.close_price)));
    text("goldChartDetail", chartMode === "candles"
      ? `${item.trade_date} · 开 ${money(item.open_price)} / 高 ${money(item.high_price)} / 低 ${money(item.low_price)} / 收 ${money(item.close_price)} 元 / 克`
      : `${item.trade_date} · 收盘 ${money(item.close_price)} 元 / 克`);
  }
  function drawChart() {
    if (!points.length) return;
    const visible = points.slice(viewStart, viewStart + viewCount);
    const width = Math.max(280, Math.round(svg.parentElement.getBoundingClientRect().width || 900));
    const height = dialog.open ? Math.max(160, Math.round(svg.parentElement.getBoundingClientRect().height || 400)) : width < 600 ? 250 : 320;
    const left = 66, right = width - 16, top = 20, bottom = height - 34;
    // K 线的价格轴必须包含最高/最低价，不能只按收盘价缩放而裁掉影线。
    const min = Math.min(...visible.map((p) => Number(chartMode === "candles" ? p.low_price : p.close_price)));
    const max = Math.max(...visible.map((p) => Number(chartMode === "candles" ? p.high_price : p.close_price)));
    const padding = (max - min) * 0.16 || max * 0.01;
    const lo = min - padding, hi = max + padding;
    // 交易日等距，周末和休市不生成虚构蜡烛；保留全部数据，不暗中截断或聚合。
    const step = (right - left) / visible.length;
    const indices = new Map(visible.map((item, index) => [item.trade_date, index]));
    const x = (item) => left + (indices.get(item.trade_date) + .5) * step;
    const y = (price) => bottom - (price - lo) / (hi - lo) * (bottom - top);
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    const candleMode = chartMode === "candles";
    svg.setAttribute("aria-label", `${visible[0].trade_date} 至 ${visible.at(-1).trade_date}，${visible.length} 个交易日的 Au99.99 ${candleMode ? "日K线" : "收盘价"}，人民币每克。左右方向键查看，Home/End 跳到可见首末日，加减号缩放，0 还原。`);
    text("goldChartRange", `${visible[0].trade_date} — ${visible.at(-1).trade_date} · ${visible.length === points.length ? points.length : `${visible.length} / ${points.length}`} 个交易日`);
    chartControls();
    const children = [element("title", {}, candleMode ? "Au99.99 每日日K线" : "Au99.99 每日收盘价"), element("desc", {}, `区间${candleMode ? "最低价" : "最低收盘"} ${money(min)}，${candleMode ? "最高价" : "最高收盘"} ${money(max)}，人民币每克。休市不补值。`)];
    const defs = element("defs"), gradient = element("linearGradient", { id: "goldHistoryFill", x1: "0", y1: "0", x2: "0", y2: "1" });
    gradient.append(element("stop", { offset: "0%", "stop-color": "#d6c28d", "stop-opacity": ".18" }), element("stop", { offset: "100%", "stop-color": "#d6c28d", "stop-opacity": "0" }));
    defs.append(gradient); children.push(defs);
    for (let i = 0; i <= 4; i++) {
      const value = lo + (hi - lo) * i / 4, py = y(value);
      const label = value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      children.push(element("line", { x1: left, x2: right, y1: py, y2: py, class: "gold-chart-grid" }), element("text", { x: left - 10, y: py + 4, "text-anchor": "end", class: "gold-chart-axis" }, label));
    }
    const ticks = width < 600 ? 3 : 5;
    const labels = new Set();
    for (let i = 0; i < ticks; i++) {
      const index = Math.round((visible.length - 1) * i / (ticks - 1));
      if (labels.has(index)) continue;
      labels.add(index);
      children.push(element("text", { x: x(visible[index]), y: height - 8, "text-anchor": i === 0 ? "start" : i === ticks - 1 ? "end" : "middle", class: "gold-chart-axis" }, visible[index].trade_date));
    }
    if (candleMode) {
      const candleWidth = Math.max(.1, Math.min(12, step * .66));
      for (const item of visible) {
        const open = Number(item.open_price), close = Number(item.close_price);
        const color = close > open ? "gold-candle-rise" : close < open ? "gold-candle-fall" : "gold-candle-flat";
        const group = element("g", { class: "gold-candle", "data-date": item.trade_date });
        group.append(element("line", { x1: x(item), x2: x(item), y1: y(Number(item.high_price)), y2: y(Number(item.low_price)), class: `gold-candle-wick ${color}` }));
        group.append(element("rect", { x: x(item) - candleWidth / 2, y: y(Math.max(open, close)), width: candleWidth, height: Math.max(.8, Math.abs(y(open) - y(close))), class: `gold-candle-body ${color}` }));
        children.push(group);
      }
    } else {
      const path = visible.map((item, i) => `${i ? "L" : "M"}${x(item).toFixed(2)},${y(Number(item.close_price)).toFixed(2)}`).join(" ");
      if (visible.length > 1) children.push(element("path", { d: `${path} L${x(visible.at(-1))},${bottom} L${x(visible[0])},${bottom} Z`, fill: "url(#goldHistoryFill)" }));
      children.push(element("path", { d: path, class: "gold-chart-line" }));
    }
    const cursor = element("line", { class: "gold-chart-cursor" }), dot = element("circle", { r: 4, class: "gold-chart-dot" });
    children.push(cursor, dot); svg.replaceChildren(...children);
    chartGeometry = { x, y, top, bottom, left, right, width, cursor, dot };
    highlight(focusIndex);
  }
  async function loadChart() {
    const request = ++chartRequest;
    chartController?.abort(); chartController = new AbortController();
    clearChart("正在读取历史行情…"); byId("goldChartFigure").setAttribute("aria-busy", "true");
    try {
      const data = await jsonRequest(`/api/gold/history/series?${params()}`, chartController.signal);
      if (request !== chartRequest) return;
      if (!data.items.length) { clearChart("这个日期范围内暂无已入库行情，换个时间看看。"); text("goldHistoryLastDate", "暂无交易日"); return; }
      if (data.items.some((p, i) => !/^\d{4}-\d{2}-\d{2}$/.test(p.trade_date) || !Number.isFinite(Date.parse(p.trade_date)) ||
          ![p.open_price, p.close_price, p.high_price, p.low_price].every((v) => typeof v === "string" && /^\d+(\.\d+)?$/.test(v) && Number.isFinite(Number(v)) && Number(v) > 0) ||
          Number(p.low_price) > Math.min(Number(p.open_price), Number(p.close_price)) ||
          Number(p.high_price) < Math.max(Number(p.open_price), Number(p.close_price)) ||
          (i && p.trade_date <= data.items[i - 1].trade_date))) throw new Error("历史图表数据格式异常");
      points = data.items; focusIndex = points.length - 1; viewStart = 0; viewCount = points.length;
      const first = points[0], last = points.at(-1), change = Number(last.close_price) - Number(first.close_price);
      const percent = change / Number(first.close_price) * 100, sign = change > 0 ? "+" : "";
      text("goldHistoryLast", money(last.close_price)); text("goldHistoryLastDate", last.trade_date);
      text("goldHistoryChange", points.length === 1 ? "—" : `${sign}${percent.toFixed(2)}%`);
      if (points.length > 1) byId("goldHistoryChange").classList.add(change >= 0 ? "gold-rise" : "gold-fall");
      text("goldHistoryHigh", money(Math.max(...points.map((p) => Number(p.high_price)))));
      text("goldHistoryLow", money(Math.min(...points.map((p) => Number(p.low_price)))));
      text("goldChartRange", `${first.trade_date} — ${last.trade_date} · ${points.length} 个交易日`);
      byId("goldChartMessage").hidden = true; svg.removeAttribute("hidden"); drawChart();
    } catch (error) {
      if (request !== chartRequest || error.name === "AbortError") return;
      clearChart(error.message); text("goldHistoryLastDate", "暂未加载");
    } finally {
      if (request === chartRequest) byId("goldChartFigure").setAttribute("aria-busy", "false");
    }
  }
  function applyFilters() {
    const start = byId("goldStartDate").value, end = byId("goldEndDate").value;
    byId("goldEndDate").setCustomValidity(start && end && start > end ? "结束日期不能早于开始日期" : "");
    if (!form.reportValidity()) return;
    filters = { ...(start ? { start_date: start } : {}), ...(end ? { end_date: end } : {}) };
    loadTable(1); loadChart();
  }
  function preset(days) {
    // 使用北京时间的自然日，避免浏览者所在时区改变交易日期筛选。
    const today = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    byId("goldEndDate").value = days === "all" ? "" : today;
    byId("goldStartDate").value = days === "all" ? "" : new Date(Date.parse(today) - (Number(days) - 1) * 86400000).toISOString().slice(0, 10);
    periods.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.days === String(days))));
    applyFilters();
  }
  form.addEventListener("submit", (event) => { event.preventDefault(); applyFilters(); });
  ["goldStartDate", "goldEndDate"].forEach((id) => byId(id).addEventListener("input", () => {
    byId("goldEndDate").setCustomValidity(""); periods.forEach((button) => button.setAttribute("aria-pressed", "false"));
  }));
  periods.forEach((button) => button.addEventListener("click", () => preset(button.dataset.days)));
  function changeChartMode(mode) {
    chartMode = mode;
    byId("goldChartCandles").setAttribute("aria-pressed", String(mode === "candles"));
    byId("goldChartLine").setAttribute("aria-pressed", String(mode === "line"));
    text("goldChartLegend", mode === "candles" ? "红涨 · 绿跌 · 开高低收" : "每日收盘价 · 人民币 / 克");
    if (points.length) drawChart();
    else text("goldChartDetail", chartHint());
  }
  byId("goldChartCandles").addEventListener("click", () => changeChartMode("candles"));
  byId("goldChartLine").addEventListener("click", () => changeChartMode("line"));
  byId("goldChartZoomIn").addEventListener("click", () => zoom(.7));
  byId("goldChartZoomOut").addEventListener("click", () => zoom(1 / .7));
  byId("goldChartReset").addEventListener("click", resetWindow);
  byId("goldChartPanLeft").addEventListener("click", () => pan(-1));
  byId("goldChartPanRight").addEventListener("click", () => pan(1));
  byId("goldChartTimeline").addEventListener("input", () => setWindow(Number(byId("goldChartTimeline").value), viewCount));
  byId("goldChartExpand").addEventListener("click", () => {
    if (dialog.open) return;
    // 移动同一个图表，保留可见窗口、选中日期及已加载行情；原生 dialog 处理焦点和 Esc。
    byId("goldChartDialogBody").append(figure); dialog.showModal();
    document.body.classList.add("gold-chart-open");
    byId("goldChartExpand").hidden = true; byId("goldChartExpand").setAttribute("aria-expanded", "true");
    drawChart();
  });
  byId("goldChartClose").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    endDrag(); byId("goldChartDock").append(figure); document.body.classList.remove("gold-chart-open");
    byId("goldChartExpand").hidden = false; byId("goldChartExpand").setAttribute("aria-expanded", "false");
    drawChart(); byId("goldChartExpand").focus();
  });
  byId("goldHistoryPrev").addEventListener("click", () => { if (page > 1) loadTable(page - 1); });
  byId("goldHistoryNext").addEventListener("click", () => { if (page < totalPages) loadTable(page + 1); });
  byId("goldHistoryPageSize").addEventListener("change", () => { pageSize = Number(byId("goldHistoryPageSize").value); loadTable(1); });
  byId("goldHistoryOrder").addEventListener("change", () => { order = byId("goldHistoryOrder").value; loadTable(1); });
  byId("goldPageForm").addEventListener("submit", (event) => {
    event.preventDefault(); const target = Number(byId("goldHistoryPageNumber").value);
    if (Number.isInteger(target) && target >= 1 && target <= totalPages) loadTable(target);
  });
  svg.addEventListener("pointerdown", (event) => {
    if (!chartGeometry || (event.button != null && event.button !== 0) || drag) return;
    highlight(viewStart + Math.min(viewCount - 1, Math.floor(pointerPosition(event) * viewCount)));
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY, start: viewStart, count: viewCount, active: false };
  });
  svg.addEventListener("pointermove", (event) => {
    if (!chartGeometry) return;
    if (drag && drag.id === event.pointerId && viewCount < points.length) {
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      // 保留触屏纵向滚动，只有明确的横向拖动才接管手势。
      if (!drag.active && Math.abs(dx) > 6 && Math.abs(dx) > Math.abs(dy)) {
        drag.active = true; svg.setPointerCapture?.(event.pointerId); svg.setAttribute("data-dragging", "true");
      }
      if (drag.active) {
        event.preventDefault();
        const bounds = svg.getBoundingClientRect(), g = chartGeometry;
        const plotWidth = (g.right - g.left) / g.width * bounds.width;
        setWindow(drag.start - dx / plotWidth * drag.count, drag.count); return;
      }
    }
    highlight(viewStart + Math.min(viewCount - 1, Math.floor(pointerPosition(event) * viewCount)));
  });
  function endDrag() {
    const previous = drag; drag = null; svg.removeAttribute("data-dragging");
    if (previous?.active && svg.hasPointerCapture?.(previous.id)) svg.releasePointerCapture(previous.id);
  }
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((name) => svg.addEventListener(name, endDrag));
  svg.addEventListener("pointerleave", () => { if (!drag?.active) endDrag(); });
  svg.addEventListener("wheel", (event) => {
    if (!chartGeometry || event.ctrlKey || event.metaKey || !event.deltaY || drag?.active) return;
    // 只有实际改变时间窗口时才阻止页面滚动；边界处把滚动交还给浏览器。
    if (zoom(event.deltaY < 0 ? .8 : 1 / .8, pointerPosition(event))) event.preventDefault();
  }, { passive: false });
  svg.addEventListener("dblclick", resetWindow);
  svg.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || !points.length) return;
    if (["+", "=", "-", "0"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "0") resetWindow(); else zoom(event.key === "-" ? 1 / .7 : .7);
      return;
    }
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = Math.max(0, Math.min(points.length - 1, event.key === "Home" ? viewStart : event.key === "End" ? viewStart + viewCount - 1 : focusIndex + (event.key === "ArrowLeft" ? -1 : 1)));
    if (next < viewStart) setWindow(next, viewCount);
    else if (next >= viewStart + viewCount) setWindow(next - viewCount + 1, viewCount);
    highlight(next);
  });
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(drawChart).observe(svg.parentElement);
  else window.addEventListener("resize", drawChart);
  preset("90");
})();
