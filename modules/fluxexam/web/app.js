"use strict";

const $ = id => document.getElementById(id);
const modes = document.querySelectorAll("[data-mode]");
const letters = ["A", "B", "C", "D"];
const sessionToken = localStorage.getItem("fluxword_token");
let papers = [], questions = [], queue = [], mode = "all", index = 0;
let course = "choice", essayRows = [];
let expanded = "", province = "", homeScroll = 0, returning = false;
const kinds = {shared:"共享练习", original:"原创练习", recalled:"考生回忆版", official:"官方样题", mock:"模拟题"};
const subjects = new Map([
  ["政治理论","landmark"], ["常识判断","globe"], ["言语理解与表达","book-open-text"],
  ["数量关系","calculator"], ["判断推理","shapes"], ["资料分析","chart-column-increasing"]
]);
let registering = false, busy = false;
let paperLimit = 8, cursors = [0], selection, imageVersion = 0, imagePending = false;
let activeCategory = "";

function message(text = "", reload = false) {
  $("notice").hidden = !text;
  $("notice").textContent = text;
  $("reload").hidden = !reload;
}

async function api(path, data, method = "POST") {
  const headers = { "Content-Type": "application/json" };
  const auth = ["auth/login","auth/register","auth/code","auth/reset"].includes(path);
  if (!auth && sessionToken) headers.Authorization = `Bearer ${sessionToken}`;
  const response = await fetch(`/flux-word/api/${path}`, {
    headers, method: data ? method : "GET", body: data ? JSON.stringify(data) : undefined,
    signal: AbortSignal.timeout(path.startsWith("exam/essays/review/") ? 29000 : 15000), cache: "no-store"
  });
  if (localStorage.getItem("fluxword_token") !== sessionToken) {
    location.reload();
    throw new Error("账号已切换");
  }
  if (response.status === 401 && !auth) {
    logout();
    throw new Error("请重新登录");
  }
  if (!response.ok) {
    if (response.status === 401) throw new Error(path === "auth/register" ?
      "注册失败，请检查信息或改用其他用户名和邮箱" : "用户名或密码有误");
    if (response.status === 404 && path.startsWith("exam/mock")) throw new Error("当前暂无可用试题，请稍后再试。");
    if (response.status === 409) throw Object.assign(new Error(auth ? "用户名或邮箱已被使用" :
      path.startsWith("exam/essays/") ? "草稿已在其他设备更新" : "记录已更新，请重新打开后再试"), {status:409});
    if (response.status === 429) throw new Error("操作频繁或已达到今日额度，请稍后再试");
    if (response.status === 400) throw new Error("请检查填写的内容");
    throw new Error(`服务暂不可用（${response.status}），请稍后重试`);
  }
  return path.includes("/assets/") ? response.blob() : response.json();
}

async function run(task, reload = false) {
  if (busy) return;
  busy = true;
  $("historyPage").inert = $("writing").inert = $("catalog").inert = $("workspace").inert = $("auth").inert = true;
  message();
  try {
    await task();
  } catch (error) {
    message(error instanceof TypeError || error instanceof DOMException
      ? "连接中断，请检查网络后重试" : error.message, reload);
    $("notice").scrollIntoView({block:"nearest"});
  } finally {
    $("historyPage").inert = $("writing").inert = $("catalog").inert = $("workspace").inert = $("auth").inert = busy = false;
    if (returning) {
      returning=false;
      if (writing) leaveEssay();
      else returnHome();
    }
  }
}

function logout() {
  if (sessionToken === localStorage.getItem("fluxword_token")) {
    localStorage.removeItem("fluxword_token");
    localStorage.removeItem("fluxword_user");
  }
  location.reload();
}

$("logout").onclick = logout;
$("reload").onclick = () => location.reload();
window.addEventListener("storage", e => {
  if (!e.key || e.key === "fluxword_token") location.reload();
});
window.addEventListener("pageshow", () => {
  if (sessionToken !== localStorage.getItem("fluxword_token")) location.reload();
});
$("switchAuth").onclick = () => {
  registering = !registering;
  message();
  $("mail").hidden = $("login").elements.email.disabled = !registering;
  $("login").elements.email.required = registering;
  const password = $("login").elements.password;
  password.autocomplete = registering ? "new-password" : "current-password";
  password.minLength = registering ? 8 : 1;
  password.maxLength = registering ? 72 : 255;
  password.placeholder = registering ? "8 至 72 位" : "";
  $("authTitle").textContent = registering ? "注册学习账号" : "登录学习账号";
  $("submit").textContent = registering ? "注册并登录" : "登录";
  $("switchAuth").textContent = registering ? "已有账号，去登录" : "注册新账号";
};
$("login").onsubmit = event => {
  event.preventDefault();
  const fields = Object.fromEntries(new FormData(event.currentTarget));
  run(async () => {
    if (registering) await api("auth/register", fields);
    const session = await api("auth/login", fields);
    localStorage.setItem("fluxword_user", JSON.stringify(session.user));
    localStorage.setItem("fluxword_token", session.token);
    location.reload();
  });
};

function element(tag, text, className = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  return el;
}

function renderPapers(more = false) {
  paperLimit = more === true ? paperLimit+12 : 8;
  const search = $("paperSearch").value.trim().toLowerCase();
  const visible = papers.filter(p => (!province || p.province === province) &&
    (!$("year").value || String(p.exam_year) === $("year").value) &&
    [p.title,p.province,p.exam_type,p.level,p.exam_year].join(" ").toLowerCase().includes(search));
  $("paperCount").textContent = `${visible.length} 套`;
  $("morePapers").hidden = visible.length <= paperLimit;
  $("paperList").replaceChildren(...visible.slice(0,paperLimit).map(p => {
    const button = element("button", "", "paper-link");
    const info = element("span", "");
    info.append(element("strong", p.title), element("small",
      `${kinds[p.kind]} · ${p.total} 题${p.personal ? " · 私有" : ""}`));
    button.append(icon("files"), info, icon("chevron-right"));
    button.onclick = () => course==="essay" ? openEssay(essayRows.filter(q=>q.paper_id===p.id)) : openPractice({paper:p});
    return button;
  }));
  if (!visible.length) $("paperList").append(element("p","没有符合条件的试卷","muted"));
}
$("morePapers").onclick = () => renderPapers(true);
$("paperSearch").oninput = () => renderPapers();

function subjectRow(category, points) {
  const total = points.reduce((n,p) => n+p.total,0);
  const done = points.reduce((n,p) => n+p.done,0);
  const wrong = points.reduce((n,p) => n+p.wrong,0);
  const section = element("div","","subject");
  const button = element("button","","subject-head");
  const title = element("span","");
  title.append(element("strong",category), element("small",points.map(p=>p.knowledge_point).join("、")));
  const progress = element("span","","subject-progress");
  const meter = document.createElement("progress");
  meter.max = total;
  meter.value = done;
  meter.setAttribute("aria-label",`${category}进度`);
  progress.append(`${done} / ${total} 题`, meter);
  button.append(icon(subjects.get(category) || "layers"), title, progress,
    element("span", done ? `正确率 ${Math.round(100*(done-wrong)/done)}%` : "未练习","accuracy"),
    icon("chevron-right"));
  const details = element("div","","points");
  const toggle = open => {
    details.hidden = !open;
    button.setAttribute("aria-expanded",open);
  };
  toggle(expanded === category);
  button.onclick = () => {
    expanded = details.hidden ? category : "";
    for (const other of $("subjects").querySelectorAll(".subject-head[aria-expanded=true]")) {
      other.setAttribute("aria-expanded","false");
      other.nextElementSibling.hidden = true;
    }
    toggle(expanded === category);
    if (button.getBoundingClientRect().top < 0) button.scrollIntoView();
  };
  const all = element("button",total>50 ? `分组练习 · 共 ${total} 题` : `练习全部 ${total} 题`,"start-all");
  all.append(icon("arrow-right"));
  all.onclick = () => openPractice({category});
  details.append(all);
  if (points.length>10) {
    const search = document.createElement("input");
    search.type="search";
    search.placeholder="搜索知识点";
    search.setAttribute("aria-label",`${category}知识点`);
    search.oninput = () => {
      for (const item of details.querySelectorAll(".point")) {
        item.hidden = !item.firstChild.textContent.includes(search.value.trim());
      }
    };
    details.append(search);
  }
  for (const point of points) {
    const item = element("button",point.knowledge_point,"point");
    item.append(element("span",`${point.done} / ${point.total} 题`),icon("chevron-right"));
    item.onclick = () => openPractice({category,point:point.knowledge_point});
    details.append(item);
  }
  section.append(button,details);
  return section;
}

async function loadCatalog(region) {
  const rows = course==="essay" ? [] : await api(`exam/catalog?${new URLSearchParams({province:region})}`);
  if (province !== region) {
    $("paperSearch").value = "";
    $("year").value = "";
    expanded = "";
  }
  province = region;
  $("province").value = ["","河南","国考"].includes(region) ? "-" : region;
  for (const b of document.querySelectorAll("[data-region]")) b.setAttribute("aria-pressed",b.dataset.region===province);
  const grouped = new Map(Array.from(subjects.keys(), name => [name,[]]));
  let total = 0, done = 0, wrong = 0, saved = 0;
  for (const row of rows) {
    if (!grouped.has(row.category)) grouped.set(row.category,[]);
    grouped.get(row.category).push(row);
    total += row.total;
    done += row.done;
    wrong += row.wrong;
    saved += row.saved;
  }
  const groups = [...grouped].filter(([,points])=>points.length);
  $("subjects").replaceChildren(...groups.map(([name,points])=>subjectRow(name,points)));
  $("scope").textContent = `${province || "全国"} / 公务员考试`;
  $("summary").textContent = `${groups.length} 个专项 · 已做 ${done} / ${total} 题`;
  $("wrongCount").textContent = `${wrong} 题`;
  $("savedCount").textContent = `${saved} 题`;
  $("reviewWrong").disabled = !wrong;
  $("reviewSaved").disabled = !saved;
  choiceTraining.render(rows, total, done);
  $("catalogTitle").textContent = course==="essay" ? "申论题库" : "行测题库";
  $("choiceReview").hidden = course==="essay";
  $("essayReview").hidden = course!=="essay";
  if (course==="essay") renderEssayCatalog();
  const years = new Set(papers.filter(p=>!province || p.province === province).map(p=>p.exam_year));
  const selectedYear = $("year").value;
  $("year").replaceChildren(new Option("全部年份",""),...[...years].sort((a,b)=>b-a).map(y=>new Option(y,y)));
  if (years.has(Number(selectedYear))) $("year").value = selectedYear;
  $("year").hidden = years.size < 2;
  $("paperSearch").hidden = papers.length<2;
  renderPapers();
  $("catalog").hidden = false;
  roundRecovery.show();
  studyPlan.refresh();
  return new Set(rows.map(row => row.category));
}

const randomBatchSize = 20;

async function loadRandomBatch(round, question) {
  if (!question || Object.hasOwn(question,"stem")) return;
  const offset = Math.floor(round.indexOf(question)/randomBatchSize)*randomBatchSize;
  const missing = round.slice(offset,offset+randomBatchSize).filter(q=>!Object.hasOwn(q,"stem"));
  const rows = await api("exam/random/batch",{questions:missing.map(q=>({id:q.id,paper_id:q.paper_id}))});
  const byId = new Map(rows.map(q=>[q.id,q]));
  if (missing.some(q=>byId.get(q.id)?.paper_id!==q.paper_id || typeof byId.get(q.id).stem!=="string")) {
    throw new Error("题目加载不完整，请重试");
  }
  for (const q of missing) Object.assign(q,byId.get(q.id));
}

function openPractice(scope, pages = [0], reuseEntry = false) {
  const {paper,category="",point="",review="all"} = scope;
  run(async () => {
    const params = new URLSearchParams({province,category,point,mode:review,after:pages.at(-1)});
    let rows = scope.rows;
    let restored;
    const daily = scope.training === "daily";
    if (daily && reuseEntry) {
      scope = await studyPlan.readProgress();
      if (!scope || returning) return;
    }
    if (scope.training && course !== "choice") scope.sourcePapers = await api("exam/papers");
    if (scope.checkpoint) {
      restored = await roundRecovery.restore(scope.checkpoint, scope.remaining);
      if (!restored) scope.checkpoint = null;
    }
    if (restored) {
      rows = restored.rows;
    } else if (scope.training) {
      rows = await choiceTraining.questions(scope);
    } else if (scope.fromHistory) {
      rows = await records();
      if (!rows.length) return message("这段时间的错题已全部订正。");
    } else if (!scope.random) {
      rows = await api(paper ? `exam/papers/${paper.id}` : `exam/practice?${params}`);
    }
    if (!rows.length) {
      if (daily && reuseEntry) return studyPlan.noMoreChoices();
      if (scope.training === "correction") {
        $("correctRound").hidden = true;
        $("roundTime").append(element("span", "本轮错题已订正或已不可用。"));
        return;
      }
      if (!reuseEntry) await loadCatalog(province);
      if (scope.training === "consolidation") return message("当前地区的隔日巩固已完成。");
      return message(daily ? "今天已练完所有可用的行测题。" : "当前范围已没有可练习的题目。");
    }
    const round = rows.map((q,i) => paper ? {...q,paper_id:paper.id} : {...q,position:i+1});
    const freshRound = !!scope.training || scope.fromHistory || scope.receipt;
    if (freshRound) {
      for (const q of round) q.last_correct = q.result?.correct ?? null;
    }
    if (scope.random || freshRound) {
      const first = restored ? round.find(q => q.id === restored.target) : round[0];
      await loadRandomBatch(round, first);
    }
    if (returning) return;
    if (!reuseEntry) {
      if (!scope.fromHistory) homeScroll = window.scrollY;
      history.pushState({practice:true},"",location.pathname);
    }
    pause();
    roundRecovery.save();
    selection = {...scope, freshRound, checkpoint:roundRecovery.begin(scope),
      day:scope.day || todayCN(), region:scope.region ?? (daily ? "" : province)};
    cursors = pages;
    $("batches").hidden = paper || (!rows.at(-1).has_more && pages.length===1);
    $("earlier").disabled = pages.length===1;
    $("later").disabled = !rows.at(-1).has_more;
    $("batchNo").textContent = `第 ${pages.length} 组`;
    questions = round;
    $("origin").textContent = paper ? [paper.exam_year, paper.level, kinds[paper.kind], paper.label,
      paper.personal ? "仅自己可见" : ""].filter(Boolean).join(" / ") :
      [province || "全国", category || "我的复习", `${rows.length} 题`].join(" / ");
    $("title").textContent = scope.random ? "行测随机练习" : paper?.title || point || category || (review === "wrong" ? "错题本" : "我的收藏");
    if (scope.random) $("origin").textContent = drawLabel(scope.random,rows.length);
    if (scope.training) choiceTraining.heading(selection, rows.length);
    if (scope.receipt) {
      $("title").textContent = "核对行测提交";
      $("origin").textContent = `${scope.day} · 原卷第 ${round[0].source_position} 题`;
    }
    if (scope.fromHistory) {
      if (!scope.training) $("title").textContent = "行测错题重练";
      const focus = historyTopic ? `${historyTopic.category} · ${historyTopic.point}` : "";
      $("origin").textContent = [historyPeriod.label, focus, `本轮 ${rows.length} 题`].filter(Boolean).join(" / ");
    }
    $("backLabel").textContent = scope.fromHistory ? "返回答题记录" : "返回题库";
    $("historyPage").hidden = true;
    $("again").hidden = !scope.random;
    $("catalog").hidden = true;
    $("workspace").hidden = false;
    $("category").hidden = new Set(rows.map(q=>q.category)).size < 2;
    document.querySelector("#workspace nav").hidden = review !== "all";
    document.querySelector("#workspace .toolbar").hidden = freshRound || (review !== "all" && $("category").hidden);
    await setupPractice(review, restored?.target);
    if (scope.receipt && round[0].result) roundRecovery.clearReceipt(round[0].result.eventId);
    if (scope.mistakes && rows.length < scope.mistakes.length) {
      message(`已跳过 ${scope.mistakes.length - rows.length} 道已订正或不可用的题目。`);
    } else if (restored?.skipped) message("已按今日作答记录和剩余目标调整本轮题目。");
    else if (restored?.missing) message(`已跳过 ${restored.missing} 道不可用的题目。`);
    window.scrollTo(0,0);
  });
}
$("earlier").onclick = () => openPractice(selection,cursors.slice(0,-1),true);
$("later").onclick = () => openPractice(selection,[...cursors,questions.at(-1).id],true);

async function setupPractice(review, targetId) {
  $("category").replaceChildren(new Option("全部题型",""),
    ...Array.from(new Set(questions.map(q => q.category)), c => new Option(c,c)));
  await changeMode(review, !selection.random, targetId);
}

function returnHome() {
  if (busy) { returning=true; return; }
  const toRecords = !$("workspace").hidden && selection.fromHistory && history.state?.records;
  pause();
  roundRecovery.save();
  imageVersion++;
  queue = [];
  questions = [];
  $("workspace").hidden = true;
  if (toRecords) {
    $("historyPage").hidden = false;
    window.scrollTo(0, 0);
    return run(() => records());
  }
  $("historyPage").hidden = true;
  $("writing").hidden = true;
  $("catalog").hidden = false;
  run(async () => {
    if (course==="essay") await switchCourse(course,province);
    else await loadCatalog(province);
    window.scrollTo(0,homeScroll);
  },true);
}

history.scrollRestoration = "manual";
window.addEventListener("popstate", () => {
  if (!$("writing").hidden) leaveEssay();
  else if (!$("workspace").hidden || !$("historyPage").hidden) returnHome();
});
function backToCatalog() {
  if (history.state?.practice) history.back();
  else returnHome();
}
$("back").onclick = backToCatalog;
$("province").onchange = () => run(async () => {
  const region = $("province").value;
  $("province").value = ["","河南","国考"].includes(province) ? "-" : province;
  await loadCatalog(region);
});
for (const b of document.querySelectorAll("[data-region]")) {
  b.onclick = () => run(() => loadCatalog(b.dataset.region));
}
$("year").onchange = renderPapers;
$("reviewWrong").onclick = () => openPractice({review:"wrong"});
$("reviewSaved").onclick = () => openPractice({review:"saved"});

async function changeMode(next, resume = false, targetId) {
  message();
  const category = $("category").value;
  // Freeze membership while reviewing; a correct answer must not remove the active explanation.
  const filtered = questions.filter(q => (!category || category === q.category) &&
    (next === "all" || (next === "wrong" ? q.last_correct === false : q.favorite)));
  let target = 0;
  if (targetId) target = filtered.findIndex(q => q.id === targetId);
  else if (resume) target = Math.max(0, filtered.findIndex(q => q.last_correct === null));
  await loadRandomBatch(questions,filtered[target]);
  queue = filtered;
  mode = next;
  activeCategory = category;
  for (const button of modes) button.setAttribute("aria-pressed", button.dataset.mode === mode);
  if (mode === "wrong" && !selection.random) {
    for (const q of queue) {
      if (q.result) q.spent = 0;
      q.result = null;
    }
  }
  renderQuestion(target);
}

function answerCard() {
  const states = {
    unanswered: {label:"未答", button:$("jumpUnanswered"), positions:[]},
    pending: {label:"待确认", button:$("jumpPending"), positions:[]},
    miss: {label:"错误", button:$("jumpMistake"), positions:[]},
    right: {label:"正确", button:$("jumpCorrect"), positions:[]}
  };
  $("grid").replaceChildren(...queue.map((q, i) => {
    const correct = selection.random ? q.result?.correct : q.last_correct;
    let state = "unanswered";
    if (q.pending) state = "pending";
    else if (correct != null) state = correct ? "right" : "miss";
    states[state].positions.push(i);
    const button = element("button", q.position, state);
    button.setAttribute("aria-current", i === index);
    button.setAttribute("aria-label", `第 ${q.position} 题，${states[state].label}`);
    button.onclick = () => show(i, true);
    return button;
  }));
  for (const {label, button, positions} of Object.values(states)) {
    const target = positions.find(i => i > index) ?? positions[0];
    button.querySelector("b").textContent = positions.length;
    button.disabled = target == null || target === index;
    const action = button.disabled ? "" : `，跳至第 ${queue[target].position} 题`;
    button.setAttribute("aria-label", `${label} ${positions.length} 题${action}`);
    button.onclick = () => show(target, true);
  }
  const active = $("grid").children[index];
  if (active) {
    const offset = active.getBoundingClientRect().top - $("grid").getBoundingClientRect().top;
    if (offset < 0 || offset > $("grid").clientHeight - 38) $("grid").scrollTop += offset - 5;
  }
  return {right:states.right.positions.length, wrong:states.miss.positions.length};
}

function stats() {
  const {right, wrong} = answerCard();
  const done = right + wrong;
  $("wrong").textContent = questions.filter(q => q.last_correct === false).length;
  $("saved").textContent = questions.filter(q => q.favorite).length;
  $("count").textContent = `${done} / ${queue.length}`;
  $("progress").max = queue.length || 1;
  $("progress").value = done;
  $("rate").textContent = done ? `${Math.round(100 * right / done)}%` : "未答";
  const wholeRound = selection.freshRound || (selection.random && mode === "all" && !activeCategory);
  choiceTraining.showResult(wholeRound ? queue : [], selection);
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `icons.svg#${name}`);
  svg.append(use);
  return svg;
}

const imageCache = new Map();

async function loadImage(img, q, digest) {
  let url = imageCache.get(digest);
  if (!url) {
    const blob = await api(q.essay ? `exam/essays/${q.id}/assets/${digest}` :
      `exam/papers/${q.paper_id}/${q.id}/assets/${digest}`);
    if (!["image/png","image/jpeg"].includes(blob.type)) throw new Error("图片格式异常");
    url = await new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }
  img.src = url;
  await img.decode();
  if (!imageCache.has(digest) && imageCache.size >= 32) imageCache.delete(imageCache.keys().next().value);
  imageCache.set(digest,url);
}

// Keep all source content in text nodes; only known image markers can request assets.
function rich(target, value, q, pending) {
  const inline = (node,text) => {
    const pieces = text.split(/\[\[img:([a-f0-9]{64})\]\]/g);
    pieces.forEach((part,i) => {
      if (i%2===0) return node.append(document.createTextNode(part));
      const img = document.createElement("img");
      img.alt = "试题配图";
      img.className = "figure";
      img.tabIndex = 0;
      img.title = "查看大图";
      img.onclick = e => {
        e.stopPropagation();
        if (!img.naturalWidth) return;
        $("large").src = img.src;
        $("zoom").showModal();
      };
      img.onkeydown = e => {
        if (e.key==="Enter" || e.key===" ") { e.preventDefault(); img.click(); }
      };
      node.append(img);
      pending.push(loadImage(img,q,part));
    });
  };
  target.replaceChildren();
  const lines = (value || "").split("\n");
  const row = line => /^\s*\|.*\|\s*$/.test(line || "");
  for (let i=0; i<lines.length; i++) {
    if (!row(lines[i]) || !row(lines[i+1])) {
      inline(target,lines[i] + (i===lines.length-1 ? "" : "\n"));
      continue;
    }
    const wrap = element("span","","sheet");
    const table = document.createElement("table");
    while (row(lines[i])) {
      const cells = lines[i++].trim().slice(1,-1).split("|").map(c=>c.trim());
      if (cells.every(c=>/^:?-+:?$/.test(c))) continue;
      const tr = table.insertRow();
      for (const cell of cells) inline(tr.insertCell(),cell);
    }
    wrap.append(table);
    target.append(wrap);
    i--;
  }
}
$("closeZoom").onclick = () => $("zoom").close();
$("large").onclick = () => $("large").classList.toggle("actual");
$("zoom").onclose = () => $("large").classList.remove("actual");
$("imageRetry").onclick = () => show(index);

function elapsed(q) {
  return Math.min(86400000, Math.round(q.spent + (q.started == null ? 0 : performance.now() - q.started)));
}
function tick() {
  const q = queue[index];
  const sec = q ? Math.floor(elapsed(q) / 1000) : 0;
  $("liveTimer").textContent = $("timer").textContent = [Math.floor(sec / 60), sec % 60].map(v => String(v).padStart(2,"0")).join(":");
}
function pause() {
  const q = queue[index];
  if (q?.started != null) {
    q.spent = elapsed(q);
    q.started = null;
  }
}
function start(q) {
  if (!imagePending && !q.result && !q.pending && q.started == null && !document.hidden) q.started = performance.now();
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) pause();
  else if (queue[index]) start(queue[index]);
});
setInterval(tick, 1000);

function show(n, scroll = false) {
  const q = queue[n];
  if (!q || Object.hasOwn(q,"stem")) return renderQuestion(n,scroll);
  run(async () => {
    pause();
    try {
      await loadRandomBatch(questions,q);
    } catch (error) {
      if (queue[index]) start(queue[index]);
      throw error;
    }
    renderQuestion(n,scroll);
  });
}

function renderQuestion(n, scroll = false) {
  pause();
  const version = ++imageVersion;
  const pending = [];
  imagePending = false;
  $("imageRetry").hidden = true;
  message();
  index = n;
  const q = queue[index];
  stats();
  $("question").hidden = !q;
  $("empty").hidden = !!q;
  if (!q) {
    $("empty").textContent = mode === "wrong" ? "当前范围没有待复习的错题。" : "当前范围还没有收藏。";
    tick();
    return;
  }
  q.spent ??= 0;
  roundRecovery.save();
  tick();
  $("position").textContent = `第 ${q.position} 题`;
  $("topic").textContent = `${q.category} · ${q.knowledge_point}`;
  $("planReason").textContent = choiceTraining.reasons[q.reason] || "";
  $("planReason").hidden = !selection.training || !$("planReason").textContent;
  $("star").setAttribute("aria-pressed", q.favorite);
  $("star").title = q.favorite ? "取消收藏" : "收藏此题";
  $("star").setAttribute("aria-label", $("star").title);
  $("material").hidden = !q.material;
  rich($("material"),q.material,q,pending);
  rich($("stem"),q.stem,q,pending);
  const source = q.paper_title ? {kind:q.kind, title:q.paper_title}
    : q.source_position && (selection.sourcePapers || papers).find(p=>p.id===q.paper_id);
  $("source").textContent = source ? `${kinds[source.kind]} · ${source.title} · 第 ${q.source_position} 题` : "";
  $("options").replaceChildren(...letters.map(letter => {
    const button = document.createElement("button");
    const label = document.createElement("b");
    label.textContent = letter;
    button.className = "choice";
    const text = element("span","");
    const choice = q[letter.toLowerCase()];
    rich(text,choice===letter && q.stem.includes("[[img:") ? `图中 ${letter} 项` : choice,q,pending);
    button.append(label,text);
    button.disabled = !!q.result || (!!q.pending && q.pending.choice !== letter);
    if (q.result && (q.result.answer === letter || q.result.choice === letter)) {
      const right = q.result.answer === letter;
      button.classList.add(right ? "right" : "miss");
      button.append(icon(right ? "check" : "x"));
    }
    button.onclick = () => answer(q, letter);
    return button;
  }));
  $("feedback").hidden = !q.result;
  $("retry").hidden = !q.result && !q.pending;
  $("retry").textContent = q.pending ? `重试提交 ${q.pending.choice}` : "重新作答";
  if (q.result) {
    $("feedback").className = q.result.correct ? "" : "miss";
    $("verdict").textContent = q.result.correct ? `回答正确 · ${q.result.answer}` :
      `正确答案 ${q.result.answer} · 你的选择 ${q.result.choice}`;
    rich($("explanation"),q.result.explanation,q,pending);
  }
  if (pending.length) {
    imagePending = true;
    $("options").inert = true;
    Promise.all(pending).then(() => {
      if (version !== imageVersion) return;
      $("options").inert = imagePending = false;
      start(q);
    }).catch(() => {
      if (version === imageVersion) $("imageRetry").hidden = false;
    });
  } else {
    $("options").inert = false;
    start(q);
  }
  $("prev").disabled = n === 0;
  const unfinished = selection.freshRound && queue.some(item => item !== q && !item.result);
  const lastAction = unfinished ? "继续未答题" : selection.fromHistory ? "返回记录" : "返回题库首页";
  $("next").replaceChildren(n + 1 < queue.length ? "下一题" : lastAction, icon("chevron-right"));
  if (scroll) $("question").scrollIntoView({block:"start"});
}

function answer(q, choice) {
  if (imagePending || q.result || (q.pending && q.pending.choice !== choice)) return;
  run(async () => {
    pause();
    if (!q.pending) {
      q.pending = {eventId:crypto.randomUUID(), choice, elapsedMs:q.spent};
      roundRecovery.stageAnswer(q);
    }
    try {
      const result = await api(`exam/papers/${q.paper_id}/${q.id}/answer`, q.pending);
      q.result = {...result, choice, eventId:q.pending.eventId};
      q.last_correct = result.correct;
      if (!selection.checkpoint) roundRecovery.clearReceipt(q.pending.eventId);
      q.pending = null;
    } finally {
      show(index);
    }
    const result = $("planResult");
    const feedback = $("feedback");
    const fits = result.getBoundingClientRect().bottom - feedback.getBoundingClientRect().top <= innerHeight;
    const target = !result.hidden && fits ? result : feedback;
    target.scrollIntoView({block:"nearest"});
  });
}
$("star").onclick = () => run(async () => {
  const q = queue[index];
  if (mode === "saved" && q.favorite) {
    await loadRandomBatch(questions,queue[index+1] || queue[index-1]);
  }
  const result = await api(`exam/papers/${q.paper_id}/${q.id}/favorite`, {favorite:!q.favorite}, "PUT");
  q.favorite = result.favorite;
  if (mode === "saved" && !q.favorite) {
    pause();
    queue.splice(index,1);
    index = Math.max(0,Math.min(index,queue.length-1));
  }
  show(index);
});
$("prev").onclick = () => show(index-1, true);
$("next").onclick = () => {
  if (index+1 < queue.length) return show(index+1,true);
  if (selection.freshRound) {
    const remaining = queue.findIndex((item,i) => i !== index && !item.result);
    if (remaining >= 0) return show(remaining,true);
  }
  $("back").click();
};
$("retry").onclick = () => {
  const q = queue[index];
  if (q.pending) return answer(q, q.pending.choice);
  q.result = null;
  if (selection.freshRound) q.last_correct = null;
  q.spent = 0;
  show(index, true);
};
for (const button of modes) button.onclick = () => run(async () => {
  pause();
  const previous = $("category").value;
  $("category").value = "";
  try {
    await changeMode(button.dataset.mode);
  } catch (error) {
    $("category").value = previous;
    if (queue[index]) start(queue[index]);
    throw error;
  }
});
$("category").onchange = () => run(async () => {
  pause();
  try {
    await changeMode(mode);
  } catch (error) {
    $("category").value = activeCategory;
    if (queue[index]) start(queue[index]);
    throw error;
  }
});
document.addEventListener("keydown", event => {
  if (busy || document.querySelector("dialog[open]") || !queue[index] || event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.matches("select,input,textarea")) return;
  const key = event.key.toUpperCase();
  if (letters.includes(key)) answer(queue[index],key);
  if (key === "ARROWLEFT") $("prev").click();
  if (key === "ARROWRIGHT" && index+1 < queue.length) $("next").click();
});

if (!sessionToken) {
  $("auth").hidden = false;
} else {
  document.querySelector(".account").hidden = false;
  window.addEventListener("DOMContentLoaded", () => run(async () => {
    $("username").textContent = JSON.parse(localStorage.getItem("fluxword_user") || "null")?.username || "学习账号";
    await switchCourse(location.hash === "#daily-essay" ? "essay" : "choice","河南");
  }, true));
}
