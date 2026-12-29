"use strict";

const year = document.querySelector("#year");
const time = document.querySelector("#local-time");
const dialog = document.querySelector("#note-dialog");
const openNote = document.querySelector("#open-note");
const message = document.querySelector("#note-message");
const notes = [
  "不管今天过得怎样，\n都记得给自己留一点温柔。\n你已经做得很好啦。",
  "不必把每一天都过得闪闪发光。\n偶尔躲在自己的小世界里，\n安安静静地充个电，也很好。",
  "愿你今天能遇见一件小小的好事。\n如果还没有，\n就让这张小纸条先替好运来敲门。",
  "慢慢走也没有关系。\n花有花的季节，\n你也会有自己的好时光。"
];
let noteIndex = 0;
function updateTime() {
  const now = new Date();
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hour12: false
  });
  time.textContent = `${clock.format(now)} · CST`;
  year.textContent = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Shanghai", year: "numeric"
  }).format(now);
}
updateTime();
setInterval(updateTime, 30000);

const refreshBrief = document.querySelector("#refresh-brief");
const beijingDay = new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Shanghai"});
const signedOut = new Map(["word", "exam"].map(name => {
  const el = document.getElementById(name + "-brief");
  return [el, el.textContent];
}));
let briefVersion = 0;
let learningVersion = 0;
let briefDay;

function learningToken() {
  try {
    return localStorage.getItem("fluxword_token");
  } catch {
    return null;
  }
}

async function readBrief(path, token) {
  const response = await fetch(path, {
    headers: token ? {Authorization: `Bearer ${token}`} : {},
    cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000)
  });
  if (!response.ok) throw Object.assign(new Error(), {status:response.status});
  return response.json();
}

async function drawBrief() {
  const {draw} = await readBrief("/api/history/overview");
  if (!draw) return {title:"暂无开奖", detail:"等待第一期开奖记录"};
  const states = {matched:"已复盘", date_conflict:"日期待核对"};
  const status = states[draw.status] || (draw.archived ? "待复盘" : "本期无留档");
  return {title:`第 ${draw.issue} 期`, detail:`${draw.date} 开奖 · ${status}`};
}

async function goldBrief() {
  const {items} = await readBrief("/api/gold/history?page_size=2&order=desc");
  if (!items.length) return {title:"暂无日线", detail:"等待首个交易日收盘数据"};
  const close = Number(items[0].close_price);
  const previous = Number(items[1]?.close_price);
  if (!(close > 0)) throw new Error();
  const change = previous > 0 ? (close / previous - 1).toLocaleString("zh-CN", {
    style:"percent", signDisplay:"exceptZero", minimumFractionDigits:2
  }) : "";
  return {
    title:`${close.toFixed(2)} 元 / 克`,
    detail:`${items[0].trade_date} 收盘\nAu99.99` + (change ? ` · 较前收 ${change}` : "")
  };
}

async function wordBrief(token, day) {
  const dayStart = Date.parse(day + "T00:00:00+08:00");
  const params = new URLSearchParams({dayStart, tomorrow:dayStart+86400000, dayAfter:dayStart+172800000});
  const [summary, preferences] = await Promise.all([
    readBrief("/flux-word/api/learning/summary?" + params, token),
    readBrief("/flux-word/api/account/preferences", token)
  ]);
  if (!summary.total) return {title:"选择词书", detail:"加入词书或导入个人单词"};
  return {
    title:`今日 ${summary.today} / ${preferences.dailyGoal} 词`,
    detail:`待练（含新词）\n释义 ${summary.meaning_due} · 拼写 ${summary.spelling_due}`,
    value:summary.today, max:preferences.dailyGoal, label:"今日学习目标"
  };
}

function examProgress(plan, exam, accountId) {
  const detail = document.createDocumentFragment();
  function addGoal(name, count, goal, action, pending = false) {
    if (!goal) return;
    if (detail.hasChildNodes()) detail.append(" · ");
    const progress = `${name} ${count} / ${goal}`;
    if ((count >= goal && !pending) || !action) {
      detail.append(progress);
      return;
    }
    const link = document.createElement("a");
    link.href = "/flux-exam/#" + action;
    link.textContent = pending ? progress + " 核对提交" : progress;
    const label = pending ? "核对" + name + "提交" : "进入今日" + name + "计划";
    link.setAttribute("aria-label", `${label}，已完成 ${count} / ${goal} 题`);
    detail.append(link);
  }
  const pendingChoice = plan.settings.choiceGoal && roundStorage(accountId).forDay("daily", plan.today)?.pending;
  addGoal("行测", plan.choices, plan.settings.choiceGoal,
    (pendingChoice || plan.availableChoices !== 0) && "daily-choice", pendingChoice);
  addGoal("申论", plan.essays, plan.settings.essayGoal, (plan.pendingEssay || plan.nextEssay) && "daily-essay", !!plan.pendingEssay);
  if (!detail.hasChildNodes()) detail.append(`行测 ${plan.choices} 题 · 申论 ${plan.essays} 题`);
  detail.append(exam ? `\n待纠错 ${exam.wrong} 题` : "\n错题数暂不可用");
  return detail;
}

async function examBrief(token) {
  let accountId;
  try {
    accountId = JSON.parse(localStorage.getItem("fluxword_user"))?.id;
  } catch {}
  const [overview, study] = await Promise.allSettled([
    readBrief("/flux-word/api/exam/overview", token),
    readBrief("/flux-word/api/" + essayStorage.planPath(accountId), token)
  ]);
  for (const result of [overview, study]) {
    if (result.reason?.status === 401) throw result.reason;
  }
  const exam = overview.value;
  const plan = study.value;
  if (plan) {
    const {examDate, choiceGoal, essayGoal} = plan.settings;
    if (examDate || choiceGoal || essayGoal || !exam) {
      let title = "今日计划";
      if (examDate) {
        if (plan.daysLeft === 0) title = "今天考试";
        else if (plan.daysLeft < 0) title = "考试已结束";
        else title = `距考试 ${plan.daysLeft} 天`;
      }
      return {
        title, detail:examProgress(plan, exam, accountId),
        value:Math.min(plan.choices, choiceGoal) + Math.min(plan.essays, essayGoal),
        max:choiceGoal + essayGoal, label:"今日备考计划"
      };
    }
  }
  if (!exam) throw overview.reason;
  if (!exam.total) return {title:"暂无行测题", detail:"进入知岸查看申论与答题记录"};
  return {
    title:`今日行测 ${exam.today} 题`,
    detail:`全国已练 ${exam.done} / ${exam.total} 题\n待纠错 ${exam.wrong} 题`,
    value:exam.done, max:exam.total, label:"行测练习进度"
  };
}

function clearPrivateBrief() {
  learningVersion++;
  for (const [el, text] of signedOut) el.textContent = text;
}

async function fillBrief(name, request, current) {
  const el = document.getElementById(name + "-brief");
  if (!el.querySelector("strong")) el.textContent = "读取中…";
  try {
    const data = await request;
    if (!current()) return;
    const title = document.createElement("strong");
    title.textContent = data.title;
    el.replaceChildren(title, data.detail);
    if (data.max) {
      const progress = document.createElement("progress");
      progress.max = data.max;
      progress.value = Math.min(data.max, data.value);
      progress.setAttribute("aria-label", data.label);
      el.append(progress);
    }
  } catch (error) {
    if (!current()) return;
    el.textContent = error.status === 401 ? "登录已过期，请重新登录" : "暂时无法读取，可刷新重试";
  }
}

function loadLearningBrief() {
  const token = learningToken();
  if (!token) return clearPrivateBrief();
  const version = ++learningVersion;
  const current = () => version === learningVersion && token === learningToken();
  return Promise.all([
    fillBrief("word", wordBrief(token, briefDay), current),
    fillBrief("exam", examBrief(token), current)
  ]);
}

async function loadBrief() {
  const version = ++briefVersion;
  const current = () => version === briefVersion;
  const day = beijingDay.format(new Date());
  if (day !== briefDay) clearPrivateBrief();
  briefDay = day;
  document.getElementById("brief-date").textContent = briefDay + " · 北京时间";
  refreshBrief.hidden = false;
  refreshBrief.disabled = true;
  refreshBrief.textContent = "更新中…";
  await Promise.all([
    fillBrief("draw", drawBrief(), current),
    fillBrief("gold", goldBrief(), current),
    loadLearningBrief()
  ]);
  if (!current()) return;
  refreshBrief.disabled = false;
  refreshBrief.textContent = "刷新概览";
}

refreshBrief.onclick = loadBrief;
window.addEventListener("storage", event => {
  if (!event.key || event.key === "fluxword_token") {
    clearPrivateBrief();
    if (!document.hidden && briefDay) loadLearningBrief();
  }
});
window.addEventListener("pagehide", () => {
  briefVersion++;
  briefDay = null;
  clearPrivateBrief();
});
window.addEventListener("pageshow", loadBrief);
function checkBriefDay() {
  if (!document.hidden && briefDay && briefDay !== beijingDay.format(new Date())) loadBrief();
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden || !briefDay) return;
  if (briefDay === beijingDay.format(new Date())) loadLearningBrief();
  else loadBrief();
});
setInterval(checkBriefDay, 30000);

if (typeof dialog.showModal === "function") {
  openNote.hidden = false;
  openNote.addEventListener("click", () => dialog.showModal());
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
  document.querySelector("#another-note").addEventListener("click", () => {
    noteIndex = (noteIndex + 1) % notes.length;
    message.textContent = notes[noteIndex];
  });
}
