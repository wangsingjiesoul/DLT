"use strict";

let historyCursor = 0;

function showHistoryStats(subject, totals, retry) {
  const stats = $("historyStats");
  const {total, duration, correct} = totals;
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
}

function historyEntry(subject, row) {
  const button = element("button", "", "record");
  const title = element("span", "");
  const submitted = $("historyDay").value ? row.submitted.split(" ")[1] : row.submitted;
  title.append(element("strong", `${row.title} · 第 ${row.position} 题`),
    element("small", `${submitted} · ${row.category}`));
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
  const params = new URLSearchParams({day:$("historyDay").value, before:more ? historyCursor : 0});
  const list = $("historyList");
  let result;
  try {
    result = await api(`exam/history/${subject}?${params}`);
  } catch (error) {
    if (!more) {
      list.replaceChildren();
      $("historyStats").textContent = "读取记录失败";
      $("retryMistakes").hidden = $("moreHistory").hidden = true;
      $("reloadHistory").hidden = false;
    }
    throw error;
  }
  const {totals, rows, retry = []} = result;
  if (!more) {
    list.replaceChildren();
    $("reloadHistory").hidden = true;
    showHistoryStats(subject, totals, retry);
  }
  list.append(...rows.map(row => historyEntry(subject, row)));
  historyCursor = rows.at(-1)?.id || 0;
  $("moreHistory").hidden = !result.more;
  return retry;
}

function openRecords(subject, day) {
  return run(async () => {
    $("historySubject").value = subject;
    $("historyDay").value = day;
    await records();
    homeScroll = window.scrollY;
    history.pushState({practice:true, records:true}, "", location.pathname);
    $("catalog").hidden = true;
    $("historyPage").hidden = false;
    window.scrollTo(0, 0);
  });
}

$("records").onclick = () => openRecords(course, todayCN());
$("historySubject").onchange = $("historyDay").onchange = $("reloadHistory").onclick = () => run(() => records());
$("allDays").onclick = () => {
  $("historyDay").value = "";
  run(() => records());
};
$("moreHistory").onclick = () => run(() => records(true));
$("retryMistakes").onclick = () => openPractice({fromHistory:true});
$("historyBack").onclick = backToCatalog;
$("closeReview").onclick = () => $("reviewDialog").close();

function renderReview(container,item,attempt) {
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
    add("题目",item.prompt);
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
