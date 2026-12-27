"use strict";

const choiceTraining = (() => {
  const reasons = {
    retry: "错题回练",
    consolidate: "隔日巩固 · 检验之前订正的错题",
    related: "薄弱考点 · 同类新题",
    speed: "上次答对超过 90 秒 · 提速练习",
    new: "拓展新题",
    review: "巩固已答对的题"
  };

  function summary(due, focus, total, done) {
    if (due) return `有 ${due} 道已订正的错题可以巩固，训练时会穿插安排。`;
    if (focus.length) return "按每题最近一次作答，优先回练错题和答对超过 90 秒的题。";
    if (done === total) return "已完成全部题目，继续巩固已练考点。";
    return done ? "已练题目表现稳定，优先拓展新题。" : "从不同题型开始，作答后按考点调整下一组。";
  }

  function render(rows, total, done) {
    const due = rows.reduce((sum,row) => sum + (row.due || 0), 0);
    const tomorrow = rows.reduce((sum,row) => sum + (row.tomorrow || 0), 0);
    $("consolidate").hidden = !due && !tomorrow;
    $("consolidate").disabled = !due;
    $("dueCount").textContent = due ? `${due} 题` : `明日 ${tomorrow} 题`;
    $("dueHint").textContent = due ? "再答对一次，完成巩固" : "今天订正，明天再练";

    $("adaptive").hidden = course !== "choice" || !total;
    if ($("adaptive").hidden) return;
    const score = row => (2 * row.wrong + row.slow) / (row.done + 2);
    const focus = rows.filter(row => row.wrong || row.slow)
      .sort((a,b) => score(b) - score(a)).slice(0, 3);
    $("planSummary").textContent = summary(due, focus, total, done);
    $("focusPoints").replaceChildren(...focus.map(row => {
      const button = element("button", "", "focus-point");
      const rate = Math.round(100 * (row.done - row.wrong) / row.done);
      const detail = [row.wrong && `错 ${row.wrong} 题`, row.slow && `需提速 ${row.slow} 题`].filter(Boolean);
      button.append(element("strong", row.knowledge_point + " ›"),
        element("small", `${row.category} · ${detail.join(" · ")}`),
        element("span", `已做 ${row.done} 题 · 正确率 ${rate}% · 平均 ${row.seconds} 秒`));
      button.onclick = () => openPractice({category:row.category, point:row.knowledge_point});
      return button;
    }));
    const size = $("planSize");
    const amounts = [...new Set([5,10,20].map(count => Math.min(count,total)))];
    size.replaceChildren(...amounts.map(count => new Option(`${count} 题`, count)));
    size.value = String(amounts.includes(preferredPlanSize) ? preferredPlanSize : Math.min(10,total));
    size.hidden = amounts.length === 1;
    $("startPlan").firstChild.textContent = size.hidden ? `练习全部 ${total} 题` : "开始训练";
  }

  let preferredPlanSize = 10;
  $("planSize").onchange = () => {
    preferredPlanSize = Number($("planSize").value);
  };
  $("startPlan").onclick = () => openPractice({training:"adaptive"});
  $("consolidate").onclick = () => openPractice({
    training:"consolidation", remaining:20,
    checkpoint:roundRecovery.forDay("consolidation", todayCN(), province)
  });

  function showResult(round, scope) {
    const panel = $("planResult");
    const button = $("correctRound");
    button.onclick = null;
    panel.hidden = !round.length || round.some(q => !q.result);
    studyPlan.roundResult(panel.hidden ? null : scope);
    if (panel.hidden) return;
    const mistakes = round.filter(q => !q.result.correct).map(({id, paper_id}) => ({id, paper_id}));
    const right = round.length - mistakes.length;
    const total = round.reduce((sum, q) => sum + q.spent, 0);
    const status = mistakes.length ? "本轮完成" : "本轮全对";
    $("roundScore").textContent = `${status} · 答对 ${right} / ${round.length} 题`;
    $("roundTime").textContent = `总用时 ${durationText(total)} · 平均每题 ${durationText(total / round.length)}`;
    button.hidden = !mistakes.length;
    if (button.hidden) return;
    button.textContent = `重练本轮错题 · ${mistakes.length} 题`;
    button.onclick = () => openPractice({
      training:"correction", mistakes, fromHistory:scope.fromHistory,
      region:scope.random || scope.fromHistory ? "" : scope.region
    }, [0], true);
  }

  async function correctionRows(mistakes) {
    // No event IDs: check visibility and the latest score without restoring previous answers.
    const progress = await api("exam/round/resume", {questions:mistakes});
    const byId = new Map(progress.map(row => [row.id, row]));
    return mistakes.map(item => byId.get(item.id)).filter(row => row?.last_correct === false);
  }

  function questions(scope) {
    if (scope.training === "correction") return correctionRows(scope.mistakes);
    if (scope.training === "consolidation") return api(`exam/consolidation?${new URLSearchParams({province})}`);
    const plan = new URLSearchParams({province, limit:$("planSize").value});
    if (scope.training === "daily") {
      plan.set("province", "");
      plan.set("daily", "true");
      plan.set("limit", Math.min(20, scope.remaining));
    }
    return api(`exam/adaptive?${plan}`);
  }

  function heading(scope, count) {
    let title = "行测自适应训练";
    if (scope.training === "correction") title = "本轮错题订正";
    if (scope.training === "consolidation") title = "隔日巩固";
    if (scope.training === "daily") title = scope.day === todayCN() ? "今日行测计划" : `${scope.day} 行测计划`;
    $("title").textContent = title;
    $("origin").textContent = `${scope.region || "全国"} / 本轮 ${count} 题`;
  }

  return {render, showResult, questions, heading, reasons};
})();
