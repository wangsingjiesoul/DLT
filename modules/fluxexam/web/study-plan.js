"use strict";

const studyPlan = (() => {
  const panel = $("studyPlan");
  const dialog = $("studyDialog");
  const edit = $("editPlan");
  const choices = $("dailyChoices");
  const essays = $("dailyEssays");
  const activity = $("recentActivity");
  const error = $("planError");
  let current;
  let retryGoal;
  let revision = 0;
  let editingVersion;
  let saving = false;
  const shortcuts = new Map([["#daily-choice", choices], ["#daily-essay", essays]]);

  function goal(button, done, target, action, available = true, pending = false) {
    button.hidden = !target;
    if (!target) return;
    const remaining = target - done;
    button.querySelector("b").textContent = `${done} / ${target} 题`;
    const meter = button.querySelector("progress");
    meter.max = target;
    meter.value = Math.min(done, target);
    button.disabled = !pending && (remaining <= 0 || !available);
    const label = button.querySelector("small");
    if (pending) label.textContent = "核对提交 ›";
    else if (remaining <= 0) label.textContent = "已完成";
    else if (!available) label.textContent = "今日暂无可练题";
    else label.textContent = action + " ›";
  }

  function activityCell(day, subject, count) {
    const cell = document.createElement("td");
    if (!count) {
      cell.textContent = "0";
      return cell;
    }
    const button = document.createElement("button");
    const name = subject === "choice" ? "行测" : "申论";
    button.textContent = count;
    button.setAttribute("aria-label", `查看 ${day} ${name} ${count} 题的作答记录`);
    button.onclick = () => openRecords(subject, day);
    cell.append(button);
    return cell;
  }

  function showActivity({recent, today}) {
    activity.hidden = !recent?.length;
    if (activity.hidden) return;
    const activeDays = recent.filter(row => row.choices || row.essays).length;
    const choiceCount = recent.reduce((total, row) => total + row.choices, 0);
    const essayCount = recent.reduce((total, row) => total + row.essays, 0);
    const review = $("reviewWeek");
    review.hidden = !activeDays;
    review.onclick = () => {
      let subject = course;
      if (!choiceCount) subject = "essay";
      if (!essayCount) subject = "choice";
      openRecords(subject, today, 7);
    };
    $("recentTotals").textContent = `练习 ${activeDays} 天 · 行测 ${choiceCount} 题 · 申论 ${essayCount} 题`;
    const dates = $("recentDates");
    const choiceRow = $("recentChoices");
    const essayRow = $("recentEssays");
    for (const row of [dates, choiceRow, essayRow]) row.replaceChildren(row.firstElementChild);
    for (const {day, choices, essays} of recent) {
      const header = document.createElement("th");
      header.scope = "col";
      header.title = day;
      if (day === today) {
        header.textContent = "今天";
      } else {
        const month = document.createElement("span");
        month.textContent = Number(day.slice(5, 7)) + "/";
        header.append(month, String(Number(day.slice(8))));
      }
      dates.append(header);
      choiceRow.append(activityCell(day, "choice", choices));
      essayRow.append(activityCell(day, "essay", essays));
    }
  }

  function updateChoices() {
    if (!current) return;
    const {choiceGoal} = current.settings;
    const {remaining, checkpoint} = dailyScope(current);
    const action = checkpoint ? "继续练习" : `练 ${Math.min(20, remaining)} 题`;
    goal(choices, current.choices, choiceGoal, action, remaining > 0, checkpoint?.pending);
  }

  function countdown(left) {
    if (left === 0) return "今天考试";
    if (left < 0) return "考试已结束";
    return `距考试 ${left} 天`;
  }

  function previewDate(input) {
    const hint = input.nextElementSibling;
    hint.hidden = !input.value || !input.validity.valid;
    if (hint.hidden) {
      hint.textContent = "";
      return;
    }
    // Both dates use UTC midnight for subtraction, regardless of the browser's time zone.
    const left = (input.valueAsNumber - Date.parse(todayCN())) / 86400000;
    const text = left < 0 ? `所选日期已过去 ${-left} 天` : countdown(left);
    hint.textContent = text + " · 北京时间";
  }

  function bindDate(input) {
    const hint = element("small", "", "date-preview");
    hint.id = input.id + "Preview";
    hint.setAttribute("role", "status");
    input.setAttribute("aria-label", input.parentElement.textContent);
    input.after(hint);
    input.setAttribute("aria-describedby", hint.id);
    input.oninput = () => previewDate(input);
    previewDate(input);
  }
  bindDate($("examDate"));

  function show(plan) {
    current = plan;
    const {examDate, choiceGoal, essayGoal} = plan.settings;
    $("countdown").textContent = examDate ? countdown(plan.daysLeft) : "今日计划";
    $("targetDate").textContent = examDate ? `${examDate} 考试` : `${plan.today} · 北京时间`;
    const hasGoals = choiceGoal || essayGoal;
    $("planHint").hidden = !!hasGoals;
    $("planHint").textContent = `今日已做行测 ${plan.choices} 题，提交申论 ${plan.essays} 题`;
    updateChoices();
    const essayAction = plan.nextEssay?.draft ? "继续写作" : "去作答";
    goal(essays, plan.essays, essayGoal, essayAction, !!plan.nextEssay, !!plan.pendingEssay);
    showActivity(plan);
    edit.textContent = examDate || hasGoals ? "调整计划" : "设置计划";
    panel.hidden = false;
  }

  function dailyScope(plan) {
    return {
      training:"daily", day:plan.today,
      remaining:plan.availableChoices ?? Math.max(0, plan.settings.choiceGoal - plan.choices),
      checkpoint:roundRecovery.forDay("daily", plan.today)
    };
  }

  function startGoal(button) {
    if (busy || $("catalog").hidden || button.hidden || button.disabled) return;
    if (button === essays) return openEssay([current.pendingEssay || current.nextEssay]);
    openPractice(dailyScope(current));
  }

  const roundDaily = $("roundDaily");
  const essayDaily = $("essayDaily");
  let resultScope;
  let progressRequest = 0;
  let progressDay;

  function roundResult(scope) {
    // Moving between explanations in the same completed round needs no new query.
    if (scope === resultScope) return;
    resultScope = scope;
    progressRequest++;
    roundDaily.hidden = !scope || scope.fromHistory ||
      (scope.training !== "daily" && !current?.settings.choiceGoal);
    if (!roundDaily.hidden) readProgress();
  }

  function essayResult(submitted) {
    progressRequest++;
    essayDaily.hidden = !submitted || !current?.settings.essayGoal;
    if (!essayDaily.hidden) readProgress("essay");
  }

  async function readProgress(subject = "choice") {
    const essay = subject === "essay";
    const label = essay ? "申论" : "行测";
    const progress = $(essay ? "essayProgress" : "roundProgress");
    const next = $(essay ? "continueEssay" : "continueDaily");
    const request = ++progressRequest;
    progressDay = null;
    progress.textContent = `正在核对今日${label}进度…`;
    next.hidden = true;
    let plan;
    try {
      plan = await api(essayStorage.planPath(accountId));
    } catch {
      if (request !== progressRequest) return;
      progress.textContent = `今日${label}进度暂时无法读取`;
      next.textContent = "重新加载";
      next.onclick = () => readProgress(subject);
      next.hidden = false;
      return;
    }
    if (request !== progressRequest || $(essay ? "writing" : "workspace").hidden) return;
    progressDay = plan.today;
    const goal = essay ? plan.settings.essayGoal : plan.settings.choiceGoal;
    if (!goal) {
      progress.textContent = `今日${label}目标已关闭`;
      return;
    }
    const done = essay ? plan.essays : plan.choices;
    const status = done < goal ? `还差 ${goal - done} 题` : "已完成";
    progress.textContent = `今日${label} ${done} / ${goal} 题 · ${status}`;
    if (essay) {
      if (!plan.pendingEssay && done >= goal) return;
      if (!plan.pendingEssay && !plan.nextEssay) {
        progress.textContent = `今日申论 ${done} / ${goal} 题 · 暂无可练题`;
        return;
      }
      next.textContent = plan.pendingEssay ? "核对待确认提交" : "继续今日申论";
      next.onclick = () => run(async () => {
        const question = await readProgress("essay");
        if (question && !returning) await startEssay([question]);
      });
      next.hidden = false;
      return plan.pendingEssay || plan.nextEssay;
    }
    const scope = dailyScope(plan);
    if (!scope.checkpoint?.pending && !scope.remaining) {
      if (done < goal) progress.textContent = `今日行测 ${done} / ${goal} 题 · 暂无可练题`;
      return;
    }
    if (scope.remaining > 0 && scope.remaining < goal - done) {
      progress.textContent = `今日行测 ${done} / ${goal} 题 · 今天还可练 ${scope.remaining} 题`;
    }
    next.textContent = scope.checkpoint?.pending ? "核对待确认提交" : "继续今日计划";
    next.onclick = () => openPractice({training:"daily"}, [0], true);
    next.hidden = false;
    return scope;
  }

  function noMoreChoices() {
    $("continueDaily").hidden = true;
    $("roundProgress").textContent = "今天已练完所有可用的行测题。";
  }

  async function refresh(requested) {
    if (!sessionToken || dialog.open || saving) return;
    const shortcut = shortcuts.get(location.hash);
    if (shortcut) {
      requested = shortcut;
      history.replaceState(history.state, "", location.pathname);
    }
    const request = ++revision;
    try {
      const plan = await api(essayStorage.planPath(accountId));
      if (request !== revision) return;
      retryGoal = null;
      show(plan);
      if (requested) startGoal(requested);
      return plan;
    } catch {
      if (request !== revision) return;
      current = null;
      retryGoal = requested;
      $("countdown").textContent = "今日计划";
      $("targetDate").textContent = "";
      choices.hidden = essays.hidden = activity.hidden = true;
      $("planHint").hidden = false;
      $("planHint").textContent = requested
        ? `计划读取失败，重新加载后继续今日${requested === essays ? "申论" : "行测"}。`
        : "计划暂时无法读取，仍可正常练习。";
      edit.textContent = "重新加载";
      panel.hidden = false;
    }
  }

  function fill(settings) {
    editingVersion = settings.version;
    $("examDate").value = settings.examDate || "";
    previewDate($("examDate"));
    $("choiceGoal").value = settings.choiceGoal;
    $("essayGoal").value = settings.essayGoal;
    error.hidden = $("reloadStudy").hidden = true;
    $("saveStudy").disabled = false;
  }

  edit.onclick = () => {
    if (!current) return refresh(retryGoal);
    revision++;
    fill(current.settings);
    dialog.showModal();
  };
  $("clearStudy").onclick = () => {
    $("examDate").value = "";
    previewDate($("examDate"));
    $("choiceGoal").value = $("essayGoal").value = "0";
  };
  $("closeStudy").onclick = () => dialog.close();
  dialog.addEventListener("cancel", event => {
    if (saving) event.preventDefault();
  });
  $("reloadStudy").onclick = async () => {
    $("reloadStudy").disabled = true;
    const request = ++revision;
    try {
      const latest = await api(essayStorage.planPath(accountId));
      if (request !== revision || !dialog.open) return;
      show(latest);
      fill(latest.settings);
    } catch {
      error.textContent = "读取失败，请重试。";
    } finally {
      $("reloadStudy").disabled = false;
    }
  };
  $("studyForm").onsubmit = async event => {
    event.preventDefault();
    if (saving || $("saveStudy").disabled) return;
    saving = dialog.inert = true;
    error.hidden = true;
    try {
      const plan = await api("exam/plan", {
        examDate: $("examDate").value || null,
        choiceGoal: $("choiceGoal").valueAsNumber,
        essayGoal: $("essayGoal").valueAsNumber,
        version: editingVersion
      }, "PUT");
      show(plan);
      dialog.close();
    } catch (err) {
      const conflict = err.status === 409;
      $("reloadStudy").hidden = !conflict;
      $("saveStudy").disabled = conflict;
      error.hidden = false;
      error.textContent = conflict
        ? "计划已在其他页面更新。载入最新计划会替换这里的输入。"
        : "保存未确认，请检查网络后重试。";
    } finally {
      saving = dialog.inert = false;
    }
    if (!dialog.open && current?.settings.essayGoal && essayStorage.catalog(accountId).size) refresh();
  };

  // Another device may have finished the goal since the catalog was opened.
  function start(subject) {
    return refresh(subject === "essay" ? essays : choices);
  }
  choices.onclick = () => start("choice");
  essays.onclick = () => start("essay");
  const visible = () => !document.hidden && !$("catalog").hidden;
  function refreshCatalog() {
    if (!visible() || dialog.open || saving) return;
    if (course === "choice" && current && current.today !== todayCN()) {
      run(() => loadCatalog(province), true);
    } else {
      refresh();
    }
  }
  function refreshVisible() {
    if (document.hidden) return;
    if (!$("writing").hidden && !essayDaily.hidden && !busy) {
      readProgress("essay");
    } else if (!$("workspace").hidden && !roundDaily.hidden && !busy) {
      readProgress();
    } else {
      refreshCatalog();
    }
  }
  document.addEventListener("visibilitychange", refreshVisible);
  window.addEventListener("pageshow", event => {
    if (event.persisted) refreshVisible();
  });
  let previewDay = todayCN();
  setInterval(() => {
    const today = todayCN();
    if (previewDay !== today) {
      previewDay = today;
      const input = document.querySelector("dialog[open] :is(#examDate, #routeExamDate)");
      if (input) previewDate(input);
    }
    const day = $("catalog").hidden ? progressDay : current?.today;
    if (day && day !== today) refreshVisible();
  }, 30000);
  return {bindDate, refresh, start, updateChoices, roundResult, essayResult, readProgress, noMoreChoices};
})();
