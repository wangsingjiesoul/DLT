// 独立金价页面只读取报价接口；每次读取均禁用浏览器缓存。
(() => {
  const byId = (id) => document.getElementById(id);
  const button = byId("goldRefresh");
  const markets = [{ market: "international", prefix: "gold", currency: "USD", unit: "troy_ounce" },
    { market: "domestic", prefix: "goldDomestic", currency: "CNY", unit: "gram" }];
  const stamp = (value) => {
    const date = new Date(value);
    if (!value || !Number.isFinite(date.getTime())) return "未知";
    return date.toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) + "（北京时间）";
  };
  function clearMarket(view, message = "当前报价不可用") {
    byId(view.prefix + "Price").textContent = "—";
    byId(view.prefix + "Quality").textContent = message;
    byId(view.prefix + "Computed").textContent = "来源报价时间 —";
    byId(view.prefix + "Fetched").textContent = "本次获取时间 —";
    byId(view.prefix + "Provider").textContent = "来源 —";
  }
  function renderMarket(view, quote) {
    if (quote.quote_currency !== view.currency || quote.unit !== view.unit || typeof quote.price !== "string" || !/^\d+(\.\d+)?$/.test(quote.price) || !(Number(quote.price) > 0)) throw new Error("金价数据格式异常");
    byId(view.prefix + "Price").textContent = Number(quote.price).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 8 });
    const delay = Number.isInteger(quote.delayed_minutes) ? `来源延迟 ${quote.delayed_minutes} 分钟` : "以来源报价时间为准";
    const stale = quote.stale_reason === "quote_age" ? "报价较早 · 可能休市或未更新" : "来源标记陈旧";
    byId(view.prefix + "Quality").textContent = quote.is_stale ? `${delay} · ${stale}` : delay;
    byId(view.prefix + "Computed").textContent = (quote.timestamp_kind === "quote" ? "来源报价时间 " : "来源计算时间 ") + stamp(quote.computed_at);
    byId(view.prefix + "Fetched").textContent = "本次获取时间 " + stamp(quote.fetched_at);
    byId(view.prefix + "Provider").textContent = "来源 " + (quote.provider || "未知");
  }
  async function refreshGold() {
    if (button.disabled) return;
    button.disabled = true;
    byId("goldStatus").textContent = "正在向来源获取报价…";
    byId("goldStatus").classList.remove("error-text");
    try {
      const response = await fetch("/api/gold", { cache: "no-store" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `金价读取失败（HTTP ${response.status}）`);
      if (!Array.isArray(payload.quotes) || !payload.quotes.length) throw new Error("金价数据格式异常");
      let count = 0;
      for (const view of markets) {
        const quote = payload.quotes.find((item) => item.market === view.market);
        if (quote) { renderMarket(view, quote); count++; }
        else { clearMarket(view, (payload.errors || []).find((item) => item.market === view.market)?.error); }
      }
      if (!count) throw new Error("金价数据格式异常");
      const stale = payload.quotes.some((item) => item.is_stale);
      byId("goldStatus").textContent = count < 2 ? "已获取部分报价，另一市场暂不可用。" : stale ? "已重新获取；部分报价较早，请查看来源时间。" : "已向来源重新获取两种报价。";
    } catch (error) {
      markets.forEach((view) => clearMarket(view));
      byId("goldStatus").textContent = error.message || "金价暂不可用，请稍后刷新";
      byId("goldStatus").classList.add("error-text");
    } finally {
      button.disabled = false;
    }
  }
  button.addEventListener("click", refreshGold);
  refreshGold();
})();
