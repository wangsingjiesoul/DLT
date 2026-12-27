"use strict";

let historyCursor = 0;
let historyTopic = null;
let historyPeriod;
const periodButtons = document.querySelectorAll(".history-periods button");

function setHistoryPeriod(end, days = 1) {
  const multiple = days > 1;
  let day = end;
  if (multiple) {
    // The end is a Beijing calendar date. Use UTC arithmetic to avoid browser DST changes.
    const start = new Date(end + "T00:00:00Z");
    start.setUTCDate(start.getUTCDate() - days + 1);
    day = start.toISOString().slice(0, 10);
  }
  const label = multiple ? `${day} 至 ${end}` : day || "全部日期";
  historyPeriod = {day, through:multiple ? end : "", label};
  historyTopic = null;
  $("historyDay").value = multiple ? "" : day;
  $("historyRange").hidden = !multiple;
  $("historyRange").textContent = label;
  let selected = days;
  if (!end) selected = 0;
  else if (!multiple && end !== todayCN()) selected = null;
  for (const button of periodButtons) {
    button.setAttribute("aria-pressed", Number(button.dataset.days) === selected);
  }
}

function changeHistoryPeriod(end, days) {
  run(async () => {
    setHistoryPeriod(end, days);
    await records();
  });
}

function selectHistoryTopic(topic) {
  run(async () => {
    historyTopic = topic;
    await records();
  });
}

function showHistoryTopics(topics) {
  const panel = $("historyTopics");
  panel.hidden = !topics.length && !historyTopic;
  if (panel.hidden) return;
  const picker = $("topicPicker");
  const list = $("topicList");
  const label = topic => `${topic.category} · ${topic.point}`;
  picker.hidden = !!historyTopic || topics.length <= 3;
  $("clearTopic").hidden = !historyTopic;
  if (!picker.hidden) {
    picker.replaceChildren(new Option(`选择考点（共 ${topics.length} 个）`, ""),
      ...topics.map((topic, i) => new Option(`${label(topic)} · 待订正 ${topic.pending} 题`, i)));
    picker.onchange = () => {
      if (picker.value) selectHistoryTopic(topics[Number(picker.value)]);
    };
  }
  if (historyTopic) {
    const topic = topics.find(t => t.category === historyTopic.category && t.point === historyTopic.point);
    $("topicsTitle").textContent = label(historyTopic);
    list.replaceChildren(topic ? topicCounts(topic) : "当前范围内该考点已无错题。");
    return;
  }
  $("topicsTitle").textContent = "错题分布";
  list.replaceChildren(...topics.slice(0, 3).map(topic => {
    const button = element("button", "", "topic-filter");
    button.append(element("strong", label(topic)), icon("chevron-right"), topicCounts(topic));
    button.onclick = () => selectHistoryTopic(topic);
    return button;
  }));
}

function topicCounts(topic) {
  const state = topic.pending ? `待订正 ${topic.pending} 题` : "已全部订正";
  return element("span", `答错 ${topic.mistakes} 次 · 涉及 ${topic.questions} 题 · ${state}`);
}

function showHistoryStats(subject, totals, retry) {
  const stats = $("historyStats");
  const {total, duration, correct, questions, first_correct} = totals;
  const button = $("retryMistakes");
  button.hidden = !retry.length;
  if (!total) {
    stats.textContent = "当前日期范围暂无答题记录";
    return;
  }
  const timing = `总用时 ${durationText(duration)} · 平均 ${durationText(duration / total)} · 北京时间`;
  if (subject !== "choice" || correct == null) {
    stats.textContent = `${total} 次作答 · ${timing}`;
    return;
  }
  stats.textContent = timing;
  const accuracy = Math.round(correct / total * 100);
  const summary = element("strong", `答对 ${correct} / ${total} 次 · 正确率 ${accuracy}%`);
  if (retry.length) {
    button.textContent = `重练错题 · ${retry.length} 题`;
  } else if (correct < total) {
    summary.append(" · 错题已全部订正");
  }
  stats.prepend(summary);
  if (questions && questions < total) {
    const firstRate = Math.round(100 * first_correct / questions);
    stats.prepend(element("strong", `时段内首次答对 ${first_correct} / ${questions} 题 · 首次正确率 ${firstRate}%`));
  }
}

function historyEntry(subject, row) {
  const button = element("button", "", "record");
  const title = element("span", "");
  const singleDay = historyPeriod.day && !historyPeriod.through;
  const submitted = singleDay ? row.submitted.split(" ")[1] : row.submitted;
  title.append(element("strong", `${row.title} · 第 ${row.position} 题`),
    element("small", [submitted, row.category, row.knowledge_point].filter(Boolean).join(" · ")));
  const state = row.correct === null ? "已提交" : row.correct ? "正确" : "错误";
  const watch = element("time", durationText(row.elapsed_ms));
  watch.title = row.elapsed_ms + " 毫秒";
  button.append(title, element("span", state, row.correct === false ? "incorrect" : ""), watch, icon("chevron-right"));
  button.onclick = () => run(async () => {
    const detail = await api(`exam/history/${subject}/${row.id}`);
    $("reviewTitle").textContent = `${row.title} · 第 ${row.position} 题`;
    $("reviewContent").replaceChildren(element("p", `${row.submitted} · ${row.elapsed_ms / 1000} 秒`, "muted"));
    renderReview($("reviewContent"), detail, row.id);
    $("reviewDialog").showModal();
  });
  return button;
}

async function records(more = false) {
  const subject = $("historySubject").value;
  const {day, through} = historyPeriod;
  const params = new URLSearchParams({day, before:more ? historyCursor : 0});
  if (through) params.set("through", through);
  if (historyTopic) {
    params.set("category", historyTopic.category);
    params.set("point", historyTopic.point);
  }
  const list = $("historyList");
  let result;
  try {
    result = await api(`exam/history/${subject}?${params}`);
  } catch (error) {
    if (!more) {
      list.replaceChildren();
      $("historyTopics").hidden = true;
      $("historyStats").textContent = "读取记录失败";
      $("retryMistakes").hidden = $("moreHistory").hidden = true;
      $("reloadHistory").hidden = false;
    }
    throw error;
  }
  const {totals, rows, retry = [], topics = []} = result;
  if (!more) {
    list.replaceChildren();
    $("reloadHistory").hidden = true;
    showHistoryTopics(topics);
    showHistoryStats(subject, totals, retry);
  }
  list.append(...rows.map(row => historyEntry(subject, row)));
  historyCursor = rows.at(-1)?.id || 0;
  $("moreHistory").hidden = !result.more;
  return retry;
}

function openRecords(subject, day, days) {
  return run(async () => {
    $("historySubject").value = subject;
    setHistoryPeriod(day, days);
    await records();
    homeScroll = window.scrollY;
    history.pushState({practice:true, records:true}, "", location.pathname);
    $("catalog").hidden = true;
    $("historyPage").hidden = false;
    window.scrollTo(0, 0);
  });
}

$("records").onclick = () => openRecords(course, todayCN());
$("historySubject").onchange = $("clearTopic").onclick = () => selectHistoryTopic(null);
$("historyDay").onchange = () => changeHistoryPeriod($("historyDay").value);
$("reloadHistory").onclick = () => run(() => records());
for (const button of periodButtons) {
  const days = Number(button.dataset.days);
  button.onclick = () => changeHistoryPeriod(days ? todayCN() : "", days);
}
$("moreHistory").onclick = () => run(() => records(true));
$("retryMistakes").onclick = () => openPractice({fromHistory:true});
$("historyBack").onclick = backToCatalog;
$("closeReview").onclick = () => $("reviewDialog").close();

function renderReview(container,item,attempt,{showPrompt=true}={}) {
  const pending=[];
  const essay=item.prompt!==undefined;
  const add=(label,value)=>{
    if (label) container.append(element("h3",label));
    const body=element("div","","review-body");
    if (label==="我的作答") body.textContent=value;
    else rich(body,value,{...item,essay},pending);
    container.append(body);
  };
  if (essay) {
    if (showPrompt) add("题目",item.prompt);
    add("我的作答",item.body);
    if (item.reviewEnabled) {
      const button=element("button","AI 辅助点评","primary");
      const feedback=element("p","","review-body");
      button.onclick=async()=>{
        if (!confirm("将本题题干、你的作答和参考答案发送至已配置的 AI 服务，可能产生费用。继续吗？")) return;
        button.disabled=true;
        feedback.textContent="正在生成点评…";
        try {
          const result=await api("exam/essays/review/"+attempt,{});
          feedback.textContent=result.comment;
          button.hidden=true;
        } catch {
          feedback.textContent="点评暂不可用，请稍后再试。答卷已保存。";
          button.disabled=false;
        }
      };
      container.append(button,feedback);
    }
    add("参考答案与解析",item.reference_text || "暂无参考答案");
  } else {
    if (item.material) add("材料",item.material);
    add("题目",item.stem);
    JSON.parse(item.options).forEach((v,i)=>add("",letters[i]+"  "+v));
    add("我的选择 "+item.choice+" · 正确答案 "+item.answer,item.explanation);
  }
  Promise.all(pending).catch(()=>container.append(element("p","部分配图未能加载","incorrect")));
}
