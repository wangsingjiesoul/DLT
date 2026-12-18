// 只读留档，不触发核对、生成、通知或模型请求。号码与模型标识一律按文本渲染。
let journalPage = 1;
let journalPages = 1;
let journalController = null;

function journalText(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function renderJournal(data) {
  const summary = data.summary;
  document.getElementById("journalSummary").textContent =
    `共 ${data.total} 份留档 · 事前有效已核对 ${summary.prospective_evaluated_issues} 期 · 一/二等奖命中 ${summary.first_or_second_issues} 期 · 待开奖 ${summary.pending_records} 份`;
  const root = document.getElementById("journalRows");
  root.replaceChildren();
  if (!data.items.length) root.append(journalText("p", "尚无留档。以后生成成功后会先保存本期全部原始号码，再发布或推送。", "subtle"));
  data.items.forEach((item) => {
    const card = document.createElement("article");
    card.className = "journal-card";
    const head = document.createElement("div");
    head.className = "journal-card-head";
    head.append(journalText("h3", `${item.target_issue} 期 · 版本 ${item.version}`),
      journalText("span", item.prospective ? "事前自动留档" : "补录 / 未核验事前时间", "journal-tag"));
    card.append(head, journalText("p", `目标 ${item.target_date} · 基于 ${item.based_on_issue} · ${item.tickets.length} 注 · 模拟 ¥${item.simulated_cost_yuan} / 全追加`, "subtle"));
    card.append(journalText("p", `留档 ${item.recorded_at} · ${item.model_version} · AI ${item.ai_used ? "已参与" : "未参与"}`, "journal-meta"));
    if (item.ai_seed) {
      const source = document.createElement("details");
      source.className = "ai-seed-details";
      source.append(journalText("summary", "AI 原始十组 · 作为参考，不另计投注"));
      item.ai_seed.seeds.forEach((seed, index) => source.append(journalText("p", `${String(index + 1).padStart(2, "0")}. ${seed.front.join(" ")} + ${seed.back.join(" ")}`, "journal-meta")));
      card.append(source);
    }
    const evaluation = item.evaluation;
    if (evaluation) {
      card.append(journalText("p", `实际开奖：${evaluation.actual.front.join(" ")} + ${evaluation.actual.back.join(" ")} · 核对修订 ${item.evaluation_revision}`, "journal-actual"));
      if (evaluation.status !== "matched") card.append(journalText("p", evaluation.message, "error-text"));
    }
    item.tickets.forEach((ticket, index) => {
      const row = document.createElement("div");
      row.className = "journal-ticket";
      row.append(journalText("span", `第 ${index + 1} 注`, "subtle"));
      const numbers = document.createElement("div");
      numbers.className = "journal-numbers";
      const hits = evaluation?.status === "matched" ? evaluation.tickets[index] : null;
      ["front", "back"].forEach((area) => ticket[area].forEach((number) => {
        const node = journalText("span", number, `history-ball ${area}`);
        if (hits && hits[`matched_${area}`].includes(number)) node.classList.add("journal-hit");
        numbers.append(node);
      }));
      row.append(numbers, journalText("strong", hits ? `${hits.front_hits}+${hits.back_hits} · ${hits.first_prize ? "一等奖条件" : hits.second_prize ? "二等奖条件" : "未中一/二等奖"}` : evaluation ? "暂停计分" : "待开奖", "journal-result"));
      card.append(row);
    });
    card.append(journalText("small", item.version === 1 ? item.eligibility_note : "同一期后续版本，仅展示，不替换首版统计。", "subtle"));
    root.append(card);
  });
  document.getElementById("journalReview").textContent = data.review.message;
  const actions = document.getElementById("journalActions");
  actions.replaceChildren();
  data.review.change_proposal.actions.forEach((action) => actions.append(journalText("li", action)));
  journalPage = data.page;
  journalPages = data.total_pages;
  document.getElementById("journalPageMeta").textContent = `第 ${journalPage} / ${journalPages} 页`;
}

async function loadJournal(page = 1) {
  if (journalController) journalController.abort();
  const controller = new AbortController();
  journalController = controller;
  document.getElementById("journalPrevious").disabled = true;
  document.getElementById("journalNext").disabled = true;
  try {
    const response = await fetch(`/api/journal?page=${page}&page_size=5`, { signal: controller.signal });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    renderJournal(data);
  } catch (error) {
    if (error.name !== "AbortError") document.getElementById("journalSummary").textContent = `留档读取失败：${error.message}；未调用 AI。`;
  } finally {
    if (journalController === controller) {
      document.getElementById("journalPrevious").disabled = journalPage <= 1;
      document.getElementById("journalNext").disabled = journalPage >= journalPages;
    }
  }
}

document.getElementById("journalPrevious").addEventListener("click", () => loadJournal(journalPage - 1));
document.getElementById("journalNext").addEventListener("click", () => loadJournal(journalPage + 1));
loadJournal();
