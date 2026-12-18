// 页面只调用只读 API。所有动态文本都用 textContent 写入，避免把模型文本当成 HTML 执行。
const factorLabels = {
  trend: "近期热度",
  gap: "遗漏修正",
  structure: "结构合理性",
  diversity: "组合差异度",
  divination: "术数综合分",
  evidence: "近期证据",
  ai_reference: "AI 参考频次",
};

function text(id, value) {
  document.getElementById(id).textContent = value;
}

function ball(number, area) {
  const node = document.createElement("span");
  node.className = `ball ${area}`;
  node.textContent = number;
  return node;
}

// 因子分数来自后端。这里把异常值限制在 0～100，防止进度条溢出。
function renderFactors(factors) {
  const root = document.getElementById("factorList");
  root.replaceChildren();

  Object.entries(factorLabels).filter(([key]) => Object.hasOwn(factors || {}, key)).forEach(([key, label]) => {
    const value = Math.max(0, Math.min(100, Number(factors[key] || 0)));
    const row = document.createElement("div");
    row.className = "factor";

    const head = document.createElement("div");
    head.className = "factor-head";
    const name = document.createElement("span");
    name.textContent = label;
    const score = document.createElement("code");
    score.textContent = String(value);
    head.append(name, score);

    const track = document.createElement("div");
    track.className = "factor-track";
    const fill = document.createElement("i");
    fill.style.width = `${value}%`;
    track.append(fill);
    row.append(head, track);
    root.append(row);
  });
}

function aiStatusText(ai) {
  if (!ai || !ai.enabled) return ai?.message || "AI 未启用 · 当前为本地确定性策略";
  if (ai.used) return ai.stage === "seed_prior"
    ? `AI 十组 → 参考权重 → 系统十注 · ${ai.model || "已配置模型"}`
    : `AI 已参与 · ${ai.model || "已配置模型"}`;
  return "AI 调用失败 · 已回退统计/术数混合排序";
}

function defaultStrategyNote(item, index) {
  const rank = item.candidate_rank ? `候选池第 ${item.candidate_rank} 名` : "本地候选";
  if (item.selection_reason) return `${rank} · AI：${item.selection_reason}`;
  if (index === 0) return "冷热混合 · 三区覆盖";
  if (index === 1) return "近期频率 · 重复惩罚";
  return "遗漏因子 · 多样化";
}

function renderMethodology(data) {
  const method = data.methodology || {};
  const divination = data.divination || {};
  const engines = divination.methods || {};
  const root = document.getElementById("methodList");
  root.replaceChildren();
  const rows = method.policy === "evidence_gated" ? [
    `历史样本：${Number(method.history_used || data.history_count).toLocaleString("zh-CN")} 期`,
    `近期校验：${method.evidence_blocks || 2} 段 × ${method.block_size || 100} 期`,
    `当前模式：${method.gate_mode === "guarded_mixture" ? "优势模型已启用" : "均匀覆盖回退"}`,
    `门控原因：${method.gate_reason || "未提供"}`,
    `通过专家：${(method.eligible_experts || []).map((key) => method.expert_labels?.[key] || key).join(" / ") || "无"}`,
    method.divination_role || "本策略未使用术数排序",
    method.ai_role || "本策略未调用AI",
    method.scientific_limit || data.risk_notice,
  ] : method.policy === "ai_seeded" ? [
    `历史样本：${Number(method.history_used || data.history_count).toLocaleString("zh-CN")} 期`,
    `AI 参考输入：最近 ${method.ai_history_count} 期已知历史；原始十组已通过号码校验`,
    "候选采样：历史统计 75% + AI 先验 25%",
    "参考分布：前、后区分别按十组出现频次加一平滑",
    "最终选择：统计分与组合差异；均衡4注、趋势3注、探索3注",
    method.ai_role,
    method.scientific_limit,
  ] : [
    `历史样本：${Number(method.history_used || data.history_count).toLocaleString("zh-CN")} 期`,
    `统计窗口：${(method.frequency_windows || []).join(" / ") || "未提供"} 期`,
    `结构校准：最近 ${Number(method.structure_sample_size || 0).toLocaleString("zh-CN")} 期经验分布`,
    "混合权重：统计 90% · 术数 10%",
    `起卦时刻：${divination.acquired_at || "旧缓存未记录"}`,
    engines.meihua ? `梅花：${engines.meihua.base?.label || "已计算"} · 动${engines.meihua.moving_line || "—"}爻` : "梅花：旧缓存未提供",
    engines.xiaoliuren ? `小六壬：${engines.xiaoliuren.palace || "已计算"} · ${engines.xiaoliuren.time_branch || "—"}时` : "小六壬：旧缓存未提供",
    engines.liuyao ? `数字六爻：${engines.liuyao.base?.label || "已计算"} · 动爻 ${(engines.liuyao.moving_lines || []).join("/") || "无"}` : "数字六爻：旧缓存未提供",
    engines.bazi_wuxing ? `事件四柱：${Object.values(engines.bazi_wuxing.pillars || {}).join(" ") || "已计算"}` : "事件四柱：旧缓存未提供",
    engines.hetu_luoshu ? `河洛九宫：${(engines.hetu_luoshu.palace_numbers || []).join(" / ") || "已计算"}` : "河洛九宫：旧缓存未提供",
    method.ai_role || "AI 未参与候选选择",
    method.scientific_limit || data.risk_notice,
  ];
  rows.forEach((value) => {
    const item = document.createElement("li");
    item.textContent = value;
    root.append(item);
  });
}

function renderAiSeeds(data) {
  const reference = data.ai_seed;
  const panel = document.getElementById("aiSeedPanel");
  panel.hidden = !reference;
  if (!reference) return;
  text("aiSeedSummary", "AI 先提供十组合法号码。系统将其转为前、后区参考权重，以历史统计 75% + AI 先验 25% 重新采样，再独立筛出上方最终十注，合计 30 元。");
  const root = document.getElementById("aiSeedRows");
  root.replaceChildren();
  reference.seeds.forEach((seed, index) => {
    const row = document.createElement("div");
    row.className = "journal-ticket";
    const label = document.createElement("span");
    label.className = "subtle";
    label.textContent = `AI 参考 ${String(index + 1).padStart(2, "0")}`;
    const numbers = document.createElement("div");
    numbers.className = "journal-numbers";
    ["front", "back"].forEach((area) => seed[area].forEach((number) => {
      const node = document.createElement("span");
      node.className = `history-ball ${area}`;
      node.textContent = number;
      numbers.append(node);
    }));
    row.append(label, numbers);
    root.append(row);
  });
  [["front", "aiFrontWeights"], ["back", "aiBackWeights"]].forEach(([area, id]) => {
    const list = document.getElementById(id);
    list.replaceChildren();
    Object.entries(reference.frequencies[area]).sort(([a, countA], [b, countB]) => countB - countA || a.localeCompare(b)).forEach(([number, count]) => {
      const item = document.createElement("div");
      item.className = "ai-weight-item";
      const label = document.createElement("strong");
      label.textContent = number;
      const value = document.createElement("small");
      value.textContent = `${count} 次 · ${(reference.priors[area][number] * 100).toFixed(1)}%`;
      item.append(label, value);
      list.append(item);
    });
  });
}

function renderPipeline(data) {
  const policy = data.methodology?.policy;
  const steps = policy === "ai_seeded"
    ? [["历史校验", "只用已知开奖"], ["AI 十组", "一次请求"], ["参考权重", "前后区分别统计"], ["系统候选", "75%统计 + 25%AI"], ["差异筛选", "均衡4 / 趋势3 / 探索3"], ["最终十注", "全部追加 · 30元"]]
    : policy === "evidence_gated"
      ? [["历史校验", "只用已知开奖"], ["近期证据", "2段 × 100期"], ["门控检查", "通过 / 回退"], ["本地生成", "本期不调用AI"], ["差异复核", "十组前区不重复"], ["最终十注", "全部追加 · 30元"]]
      : [["历史校验", "日期 · 号码"], ["滚动特征", "30 / 100 / 300"], ["候选池", "统计90% / 术数10%"], ["AI 重排", "只选择候选ID"], ["本地复核", "十组前区不重复"], ["最终十注", "全部追加 · 30元"]];
  const root = document.getElementById("pipelineSteps");
  root.replaceChildren();
  steps.forEach(([title, detail], index) => {
    if (index) {
      const arrow = document.createElement("b");
      arrow.textContent = "→";
      root.append(arrow);
    }
    const step = document.createElement("span");
    if (index === steps.length - 1) step.className = "pipeline-final";
    step.textContent = title;
    const note = document.createElement("small");
    note.textContent = detail;
    step.append(note);
    root.append(step);
  });
}

function renderPrediction(data) {
  renderCoverage(data.portfolio);
  const evidenceGated = data.methodology?.policy === "evidence_gated";
  const aiSeeded = data.methodology?.policy === "ai_seeded";
  renderAiSeeds(data);
  renderPipeline(data);
  text("predictionScoringNote", aiSeeded
    ? "AI十组转为参考权重后，系统重新生成十注；采样使用75%历史统计、25%AI先验，最终按统计分和差异筛选。"
    : evidenceGated
    ? "十注前区组合互不重复。当前证据门控策略不使用术数或外部 AI；内部评分不等同于中奖概率。"
    : "十注按均衡 4 注、趋势 3 注、探索 3 注分配；混合分使用统计 90%、术数 10%，仅用于排序。");
  text("explanationCopy", aiSeeded
    ? "选择任意一注，查看统计与差异因子、AI参考频次。评分及采样权重都不是中奖概率。"
    : evidenceGated
    ? "选择任意一注，查看近期证据与组合差异度；门控未通过时使用均匀覆盖基线。"
    : "选择任意一注，查看热度、遗漏、结构、差异度和术数综合分。");
  text("syncState", "数据已读取");
  text("syncBadge", "READY");
  text("targetIssue", data.target_issue);
  text("targetDate", `预计日期 ${data.target_date}`);
  text("modelVersion", `选号模型 ${data.model_version}`);
  text("aiStatus", aiStatusText(data.ai));
  text("syncMeta", `${Number(data.history_count).toLocaleString("zh-CN")} 期 · 最新 ${data.based_on_issue}`);
  text("basedOn", `数据截至 ${data.based_on_issue} / ${data.based_on_date}`);
  text("hotFront", data.signals.hot_front_30.join(" · "));
  text("frontGap", `${data.signals.front_largest_gap.number} / ${data.signals.front_largest_gap.periods}期`);
  text("backGap", `${data.signals.back_largest_gap.number} / ${data.signals.back_largest_gap.periods}期`);
  renderMethodology(data);

  const root = document.getElementById("recommendations");
  root.replaceChildren();
  data.recommendations.forEach((item, index) => {
    // 使用 button 让键盘用户也能切换右侧的因子说明。
    const card = document.createElement("button");
    card.type = "button";
    card.className = `recommendation${index === 0 ? " active" : ""}`;
    card.setAttribute("aria-label", `第 ${index + 1} 注 · ${item.label}策略候选号码`);
    card.setAttribute("aria-pressed", String(index === 0));

    const copy = document.createElement("div");
    copy.className = "strategy-copy";
    const name = document.createElement("span");
    name.className = "strategy-name";
    name.textContent = `第 ${String(index + 1).padStart(2, "0")} 注 · ${item.label}`;
    const title = document.createElement("strong");
    title.textContent = item.title || ({balanced: "均衡组合", trend: "趋势组合", explore: "探索组合"}[item.strategy] || "独立候选");
    const note = document.createElement("small");
    note.textContent = item.note || defaultStrategyNote(item, index);
    copy.append(name, title, note);

    const balls = document.createElement("div");
    balls.className = "balls";
    const fronts = document.createElement("div");
    fronts.className = "ball-group";
    item.front.forEach((number) => fronts.append(ball(number, "front")));
    const backs = document.createElement("div");
    backs.className = "ball-group back-group";
    item.back.forEach((number) => backs.append(ball(number, "back")));
    balls.append(fronts, backs);

    const score = document.createElement("div");
    score.className = "score";
    const scoreLabel = document.createElement("small");
    scoreLabel.textContent = item.score_label || "混合排序分";
    const scoreValue = document.createElement("strong");
    scoreValue.textContent = String(item.score);
    const scoreSplit = document.createElement("em");
    scoreSplit.textContent = Number.isFinite(Number(item.statistical_score)) && Number.isFinite(Number(item.divination_score))
      ? `统计 ${item.statistical_score} / 术数 ${item.divination_score}`
      : (item.score_detail || "旧版综合分");
    score.append(scoreLabel, scoreValue, scoreSplit);

    card.append(copy, balls, score);
    card.addEventListener("click", () => {
      document.querySelectorAll(".recommendation").forEach((node) => {
        node.classList.remove("active");
        node.setAttribute("aria-pressed", "false");
      });
      card.classList.add("active");
      card.setAttribute("aria-pressed", "true");
      renderFactors(item.factors);
    });
    root.append(card);
  });

  if (data.recommendations[0]) renderFactors(data.recommendations[0].factors);
}

function showError(error) {
  document.getElementById("aiSeedPanel").hidden = true;
  text("syncState", "预测暂不可用");
  text("syncMeta", "请检查服务配置或稍后重试");
  text("syncBadge", "ERROR");
  text("coverageStatus", "未获得已校验的十注方案");
  const root = document.getElementById("recommendations");
  root.replaceChildren();
  const message = document.createElement("div");
  message.className = "error";
  message.textContent = `读取预测失败：${error.message}`;
  root.append(message);
}

function renderCoverage(portfolio) {
  if (!portfolio) throw new Error("预测缺少组合覆盖信息，请重新生成");
  if (portfolio.additional_enabled !== true || !Number.isFinite(portfolio.total_cost_yuan)) {
    throw new Error("预测缺少每注追加的成本信息，请重新生成");
  }
  text("portfolioBudget", `¥${portfolio.total_cost_yuan}`);
  text("portfolioCostDetail", `基本 ¥${portfolio.basic_cost_yuan} + 追加 ¥${portfolio.additional_cost_yuan}`);
  const valid = portfolio.ticket_count === 10 && portfolio.unique_front_combinations === 10;
  text("coverageStatus", valid ? "10 / 10 前区组合不重复 · 校验通过" : "组合未满足十注覆盖约束");
  [["first", portfolio.first_prize], ["second", portfolio.second_prize], ["top", portfolio.first_or_second_prize]].forEach(([key, value]) => {
    const denominator = value.one_in;
    const isExact = Number.isInteger(denominator);
    text(`${key}Probability`, denominator ? `${isExact ? "" : "≈ "}1 / ${Math.round(denominator).toLocaleString("zh-CN")}` : "0");
    text(`${key}Exact`, `精确值 ${value.fraction}`);
  });
}

// 历史开奖和预测使用两个独立请求。用户翻页时不会再次调用可能产生费用的 AI。
const historyState = {
  page: 1,
  pageSize: 30,
  totalPages: 1,
  controller: null,
};

function historyBall(number, area) {
  const node = document.createElement("span");
  node.className = `history-ball ${area}`;
  node.textContent = number;
  return node;
}

function renderHistoryRows(items) {
  const root = document.getElementById("historyRows");
  root.replaceChildren();
  if (!items.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "history-message";
    cell.textContent = "这一页没有开奖记录。";
    row.append(cell);
    root.append(row);
    return;
  }

  items.forEach((draw) => {
    const row = document.createElement("tr");
    const issue = document.createElement("td");
    issue.className = "history-issue";
    issue.textContent = draw.issue;
    const date = document.createElement("td");
    date.className = "history-date";
    date.textContent = draw.date;
    const front = document.createElement("td");
    const frontBalls = document.createElement("div");
    frontBalls.className = "history-balls";
    draw.front.forEach((number) => frontBalls.append(historyBall(number, "front")));
    front.append(frontBalls);
    const back = document.createElement("td");
    const backBalls = document.createElement("div");
    backBalls.className = "history-balls";
    draw.back.forEach((number) => backBalls.append(historyBall(number, "back")));
    back.append(backBalls);
    row.append(issue, date, front, back);
    root.append(row);
  });
}

function setHistoryLoading(loading) {
  document.getElementById("historyTableWrap").setAttribute("aria-busy", String(loading));
  document.getElementById("historyPrevious").disabled = loading || historyState.page <= 1;
  document.getElementById("historyNext").disabled = loading || historyState.page >= historyState.totalPages;
  document.getElementById("historyPageSize").disabled = loading;
}

function updateHistoryControls(data) {
  historyState.page = data.page;
  historyState.pageSize = data.page_size;
  historyState.totalPages = data.total_pages;
  text("historyTotal", `共 ${Number(data.total).toLocaleString("zh-CN")} 期`);
  text("historyPageMeta", `第 ${data.page} / ${data.total_pages} 页`);
  const input = document.getElementById("historyPageInput");
  input.value = String(data.page);
  input.max = String(data.total_pages);
}

async function loadHistory(page = historyState.page) {
  // 快速连续翻页时取消旧请求，避免较慢的旧响应覆盖新页面。
  if (historyState.controller) historyState.controller.abort();
  const controller = new AbortController();
  historyState.controller = controller;
  historyState.page = page;
  setHistoryLoading(true);
  text("historyStatus", "正在加载…");
  try {
    const query = new URLSearchParams({ page: String(page), page_size: String(historyState.pageSize) });
    const response = await fetch(`/api/history?${query}`, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    // 数据量发生变化后，旧页码可能越界；自动回到新的最后一页。
    if (data.page > data.total_pages) {
      await loadHistory(data.total_pages);
      return;
    }
    updateHistoryControls(data);
    renderHistoryRows(data.items);
    text("historyStatus", `已显示第 ${data.page} 页`);
  } catch (error) {
    if (error.name === "AbortError") return;
    const root = document.getElementById("historyRows");
    root.replaceChildren();
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "history-message error-text";
    cell.textContent = `读取历史开奖失败：${error.message}`;
    row.append(cell);
    root.append(row);
    text("historyStatus", "加载失败，请稍后重试");
  } finally {
    if (historyState.controller === controller) setHistoryLoading(false);
  }
}

document.getElementById("historyPrevious").addEventListener("click", () => {
  if (historyState.page > 1) loadHistory(historyState.page - 1);
});

document.getElementById("historyNext").addEventListener("click", () => {
  if (historyState.page < historyState.totalPages) loadHistory(historyState.page + 1);
});

document.getElementById("historyPageSize").addEventListener("change", (event) => {
  historyState.pageSize = Number(event.target.value);
  loadHistory(1);
});

document.getElementById("historyJumpForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const requested = Number(document.getElementById("historyPageInput").value);
  if (!Number.isInteger(requested)) return;
  loadHistory(Math.max(1, Math.min(historyState.totalPages, requested)));
});

async function predictionResponse(response) {
  // 即使失败也先读取后端安全错误；反向代理返回 HTML 时用 HTTP 状态兜底。
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = data && typeof data.error === "string" ? data.error : `HTTP ${response.status}`;
    throw new Error(message);
  }
  if (!data || typeof data !== "object") throw new Error("服务器未返回有效的预测 JSON");
  return data;
}

fetch("/api/prediction", { headers: { Accept: "application/json" } })
  .then(predictionResponse)
  .then(renderPrediction)
  .catch(showError);

loadHistory();
