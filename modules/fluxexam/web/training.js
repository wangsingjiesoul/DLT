"use strict";

const essayKinds = ["归纳概括","综合分析","提出对策","公文写作","文章写作"];
const accountId = JSON.parse(localStorage.getItem("fluxword_user") || "null")?.id;
const todayCN = () => new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai"}).format(new Date());
const durationText = ms => {
  const seconds = Math.floor(ms/1000);
  const parts = [Math.floor(seconds/60)%60,seconds%60];
  if (seconds>=3600) parts.unshift(Math.floor(seconds/3600));
  return parts.map(n=>String(n).padStart(2,"0")).join(":");
};

async function switchCourse(next,preferred) {
  const list = await api(next==="choice" ? "exam/papers" : "exam/essays");
  if (course!==next) {
    expanded="";
    $("paperSearch").value="";
    $("year").value="";
  }
  course=next;
  essayRows=course==="essay" ? list : [];
  if (course==="choice") papers=list;
  else {
    const byId=new Map();
    for (const q of list) {
      if (!byId.has(q.paper_id)) byId.set(q.paper_id,{...q,id:q.paper_id,total:0,kind:q.personal?"recalled":"shared",exam_type:"申论"});
      byId.get(q.paper_id).total++;
    }
    papers=[...byId.values()].sort((a,b)=>Number(b.province==="河南")-Number(a.province==="河南") || b.exam_year-a.exam_year);
  }
  for (const b of document.querySelectorAll("[data-course]")) b.setAttribute("aria-pressed",b.dataset.course===course);
  const regions=new Set(papers.map(p=>p.province));
  const others=[...regions].filter(r=>!["河南","国考"].includes(r)).sort((a,b)=>a.localeCompare(b,"zh"));
  const prompt=new Option("其他地区","-");
  prompt.disabled=true;
  $("province").replaceChildren(prompt,...others.map(r=>new Option(r,r)));
  $("province").hidden=!others.length;
  $("regions").hidden=regions.size<2;
  for (const b of document.querySelectorAll("[data-region]")) b.hidden=!!b.dataset.region && !regions.has(b.dataset.region);
  $("draw").disabled=!list.length;
  const region=preferred==="" || regions.has(preferred) ? preferred : regions.has("河南") ? "河南" : papers[0]?.province || "";
  const categories = await loadCatalog(region);
  if (!papers.length) $("subjects").replaceChildren(element("p","当前账号暂无可练习的试卷。","empty-note"));
  return categories;
}
for (const button of document.querySelectorAll("[data-course]")) {
  button.onclick=()=>run(()=>switchCourse(button.dataset.course,province));
}

function renderEssayCatalog() {
  const visible=essayRows.filter(row=>!province || province===row.province);
  const local=essayStorage.catalog(accountId);
  const pending=q=>local.get(q.id)===true;
  const draftLabel=q=>{
    if (pending(q)) return "提交待确认";
    if (local.has(q.id)) return "本机草稿";
    return q.draft ? "云端草稿" : "";
  };
  const drafts=visible.filter(draftLabel);
  drafts.sort((a,b)=>Number(pending(b))-Number(pending(a)));
  $("draftList").replaceChildren(...drafts.map(q=>{
    const b=element("button",q.title+" · 第 "+q.position+" 题","entry");
    b.append(element("span",draftLabel(q),pending(q) ? "pending-draft" : ""));
    b.onclick=()=>openEssay([q]);
    return b;
  }));
  if (!drafts.length) $("draftList").append(element("p","暂无草稿","empty-note"));
  const sections=[];
  for (const kind of essayKinds) {
    const rows=visible.filter(q=>q.category===kind);
    if (!rows.length) continue;
    const group=element("div","","subject");
    const head=element("button","","subject-head");
    const label=element("span","");
    label.append(element("strong",kind),element("small",rows[0].title));
    const progress=element("span",rows.filter(q=>q.done).length+" / "+rows.length+" 题","subject-progress");
    const draftCount=rows.filter(draftLabel).length;
    head.append(icon("pencil"),label,progress,element("span",draftCount ? draftCount+" 份草稿" : "","accuracy"),icon("chevron-right"));
    const items=element("div","","points");
    const populate=()=>{
      if (items.children.length) return;
      const search=element("input","");
      search.type="search";
      search.placeholder="搜索年份、地区或题目";
      search.setAttribute("aria-label","搜索"+kind);
      const buttons=element("div","");
      const render=()=>{
        const matching=rows.filter(q=>(q.title+q.preview).includes(search.value.trim()));
        buttons.replaceChildren(...matching.map(q=>{
          const b=element("button","","essay-link");
          const status=draftLabel(q) || (q.done ? "已做" : "");
          b.append(element("strong",q.title+" · 第 "+q.position+" 题"+(status ? " · "+status : "")),
            element("small",q.preview.slice(0,64)));
          b.onclick=()=>openEssay([q]);
          return b;
        }));
        if (!matching.length) buttons.append(element("p","没有匹配的题目","empty-note"));
      };
      search.oninput=render;
      render();
      items.append(search,buttons);
    };
    items.hidden=expanded!==kind;
    if (!items.hidden) populate();
    head.setAttribute("aria-expanded",!items.hidden);
    head.onclick=()=>{
      expanded=items.hidden ? kind : "";
      for (const h of $("subjects").querySelectorAll(".subject-head")) {
        h.setAttribute("aria-expanded",h===head && !!expanded);
        h.nextElementSibling.hidden=h!==head || !expanded;
      }
      if (expanded) populate();
    };
    group.append(head,items);
    sections.push(group);
  }
  $("summary").textContent=sections.length+" 个专项 · 已做 "+visible.filter(q=>q.done).length+" / "+visible.length+" 题";
  $("subjects").replaceChildren(...sections);
}

let regionsPicked=new Set(), typesPicked=new Set(), pool=[], poolVersion=0;
function drawLabel(filter, size) {
  const parts = [filter.regions.join("、") || "全国", filter.categories.join("、") || "全部题型"];
  if (size != null) parts.push(`${size} 题`);
  return parts.join(" / ");
}
function pickList(container,values,selected,all,onChange) {
  const entries=[["",all],...values];
  container.replaceChildren(...entries.map(([value,label])=>{
    const b=element("button",label);
    b.dataset.value=value;
    b.setAttribute("aria-pressed",value ? selected.has(value) : !selected.size);
    b.onclick=()=>{
      if (!value) selected.clear();
      else if (selected.has(value)) selected.delete(value);
      else selected.add(value);
      for (const item of container.children) {
        const id=item.dataset.value;
        item.setAttribute("aria-pressed",id ? selected.has(id) : !selected.size);
      }
      onChange();
    };
    return b;
  }));
}
function countPool() {
  const count=pool.filter(g=>!typesPicked.size || typesPicked.has(g.category)).reduce((s,g)=>s+g.total,0);
  const size=$("amount").valueAsNumber;
  const valid=Number.isInteger(size) && size>=1 && size<=200;
  $("poolCount").textContent=valid ? "可选 "+count+" 题 · 本轮 "+Math.min(count,size)+" 题" : "题量范围为 1 至 200";
  $("startDraw").disabled=!valid || !count;
}
function filterDraw(limit) {
  return {subject:course,regions:[...regionsPicked],categories:[...typesPicked],onlyNew:$("onlyNew").checked,limit};
}
async function refreshPool() {
  const version=++poolVersion;
  $("poolCount").textContent="统计中…";
  $("startDraw").disabled=true;
  $("pickTypes").inert=true;
  pool=[];
  try {
    const data=await api("exam/random",filterDraw(0));
    if (version!==poolVersion) return;
    pool=data.groups;
    const options=pool.map(g=>[g.category,g.category+" "+g.total]);
    for (const key of typesPicked) if (!options.some(([k])=>k===key)) options.push([key,key+" 0"]);
    pickList($("pickTypes"),options,typesPicked,"全部题型",countPool);
    countPool();
  } catch {
    if (version===poolVersion) $("poolCount").textContent="统计失败，请重新选择";
  } finally {
    if (version===poolVersion) $("pickTypes").inert=false;
  }
}
function configureDraw(prior) {
  const regionList=[...new Set(papers.map(p=>p.province))];
  regionsPicked=new Set(prior?.regions || (province ? [province] : []));
  typesPicked=new Set(prior?.categories || []);
  $("drawTitle").textContent=(course==="essay"?"申论":"行测")+"随机刷题";
  $("amount").value=prior?.limit || (course==="essay" ? 1 : 10);
  syncAmountPreset();
  $("onlyNew").checked=!!prior?.onlyNew;
  pickList($("pickRegions"),regionList.map(r=>[r,r]),regionsPicked,"全国",refreshPool);
  $("pickTypes").replaceChildren();
  $("drawDialog").showModal();
  refreshPool();
}
$("draw").onclick=()=>configureDraw();
$("closeDraw").onclick=()=>$("drawDialog").close();
$("onlyNew").onchange=refreshPool;
function syncAmountPreset() {
  const value=$("amount").value;
  $("amountPreset").value=Array.from($("amountPreset").options).some(o=>o.value===value) ? value : "custom";
}
$("amount").oninput=()=>{
  syncAmountPreset();
  countPool();
};
$("amountPreset").onchange=()=>{
  const value=$("amountPreset").value;
  if (value==="custom") {
    $("amount").focus();
    $("amount").select();
  } else $("amount").value=value;
  countPool();
};
$("startDraw").onclick=async()=>{
  const filter=filterDraw($("amount").valueAsNumber);
  $("drawDialog").inert=true;
  try {
    const {rows}=await api("exam/random",filter);
    if (!rows.length) return refreshPool();
    $("drawDialog").close();
    if (course==="essay") {
      const byId=new Map(essayRows.map(q=>[q.id,q]));
      openEssay(rows.map(r=>byId.get(r.id)),filter);
    } else openPractice({rows,random:filter},[0],!$("workspace").hidden);
  } catch {
    $("poolCount").textContent="抽题失败，请重试";
  } finally {
    $("drawDialog").inert=false;
  }
};
$("again").onclick=()=>configureDraw(selection.random);

let writing=null, writingRows=[], writingIndex=0, writingFilter=null;
const elapsedWriting=w=>Math.min(86400000,Math.round(w.elapsed+(w.started==null?0:performance.now()-w.started)));
function stopClock(w) {
  w.elapsed=elapsedWriting(w);
  w.started=null;
}
function startClock(w) {
  if (!document.hidden && !w.paused && !w.submitted && !w.pending && w.started==null) w.started=performance.now();
}
function wordCount() {
  const length=Array.from($("answerText").value.replace(/\s/g,"")).length;
  $("words").textContent=length+(writing.word_limit?" / "+writing.word_limit:"")+" 字";
  $("words").classList.toggle("incorrect",!!writing.word_limit && length>writing.word_limit);
  $("saveWriting").disabled=!!writing.conflict;
  $("submitWriting").disabled=length===0 || !!writing.conflict;
}
function displayPane(reading) {
  $("readPane").setAttribute("aria-pressed",reading);
  $("writePane").setAttribute("aria-pressed",!reading);
  $("panes").classList.toggle("reading",reading);
}
$("readPane").onclick=()=>displayPane(true);
$("writePane").onclick=()=>displayPane(false);

function renderMaterial() {
  const w=writing, n=Number($("materialNo").value);
  const pending=[],passage=$("passage");
  rich(passage,w.materials[n],w,pending);
  const walker=document.createTreeWalker(passage,NodeFilter.SHOW_TEXT);
  const nodes=[];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  let offset=0;
  for (const node of nodes) {
    const end=offset+node.length;
    const marks=w.marks.filter(m=>m.material===n && m.start<end && m.end>offset).sort((a,b)=>a.start-b.start);
    if (marks.length) {
      let from=0;
      const parts=[];
      for (const m of marks) {
        const left=Math.max(from,m.start-offset),right=Math.min(node.length,m.end-offset);
        if (right<=left) continue;
        parts.push(node.data.slice(from,left),element("mark",node.data.slice(left,right)));
        from=right;
      }
      node.replaceWith(...parts,node.data.slice(from));
    }
    offset=end;
  }
  $("unmark").disabled=!w.marks.some(m=>m.material===n);
  Promise.all(pending).catch(()=>{if(w===writing) message("材料图片加载失败，请重新打开材料。");});
}
$("materialNo").onchange=()=>{ renderMaterial(); $("passage").scrollTop=0; };
$("mark").onmousedown=e=>e.preventDefault();
$("mark").onclick=()=>{
  const selected=window.getSelection();
  if (!selected.rangeCount || selected.isCollapsed || !sortedInPassage(selected)) return message("请先选中材料中的文字。");
  if (writing.marks.length>=100) return message("已达本题标注上限。");
  const range=selected.getRangeAt(0);
  const prefix=document.createRange();
  prefix.selectNodeContents($("passage"));
  prefix.setEnd(range.startContainer,range.startOffset);
  const start=prefix.toString().length;
  writing.marks.push({material:Number($("materialNo").value),start,end:start+range.toString().length});
  message();
  renderMaterial();
  essayDrafts.markDirty();
};
function sortedInPassage(selected) {
  return $("passage").contains(selected.anchorNode) && $("passage").contains(selected.focusNode);
}
$("unmark").onclick=()=>{
  const pos=writing.marks.findLastIndex(m=>m.material===Number($("materialNo").value));
  if(pos>=0) writing.marks.splice(pos,1);
  renderMaterial();
  essayDrafts.markDirty();
};

async function displayWriting(i,discarding=null,rows=writingRows,filter=writingFilter) {
  const q=await api("exam/essays/"+rows[i].id);
  // Keep the submitted answer and its navigation intact until the next question loads.
  if (returning) return;
  if (discarding && !essayDrafts.acceptCloud(discarding,q)) return;
  if (rows !== writingRows) {
    writingRows=rows;
    writingFilter=filter;
    $("essayJump").replaceChildren(...rows.map((item,n)=>new Option(
      (filter?"随机 "+(n+1):"第 "+item.position+" 题")+" · "+item.category,n)));
  }
  studyPlan.essayResult(false);
  writingIndex=i;
  const w={...q,essay:true,materials:JSON.parse(q.materials),marks:JSON.parse(q.marks),
    elapsed:q.elapsed_ms,started:null,change:0,dirty:false,submitted:false,paused:false};
  writing=w;
  essayDrafts.restore(w,q);
  $("essayJump").value=i;
  $("essayTitle").textContent=q.title;
  $("essayOrigin").textContent="第 "+q.position+" 题 / "+q.category+(q.shared?" / 共享练习":" / 个人题库");
  $("materialNo").replaceChildren(...w.materials.map((_,n)=>new Option("材料 "+(n+1),n)));
  const ref=q.prompt.match(/(?:给定资料|给定材料|资料|材料)[”」"’\s]*([0-9]+)/);
  if (ref && w.materials[Number(ref[1])-1]) $("materialNo").value=Number(ref[1])-1;
  renderMaterial();
  $("passage").scrollTop=0;
  const pending=[];
  rich($("prompt"),q.prompt,w,pending);
  Promise.all(pending).catch(()=>message("题干图片未能加载。"));
  $("answerText").value=w.body;
  $("saveState").textContent=w.conflict?"发现不同版本":w.dirty?"已恢复本机草稿":w.body?"已恢复云端草稿":"";
  updateSubmissionControls(w);
  $("essayClock").textContent=durationText(w.elapsed);
  $("pauseWriting").replaceChildren(icon("pause"));
  $("pauseWriting").title="暂停计时";
  $("pauseWriting").setAttribute("aria-label","暂停计时");
  $("essayNext").textContent=i===writingRows.length-1?"返回题库首页":"下一题";
  $("comparison").hidden=$("rewrite").hidden=true;
  $("editArea").hidden=false;
  $("writing").hidden=false;
  $("catalog").hidden=true;
  wordCount();
  displayPane(false);
  window.scrollTo(0,0);
  startClock(w);
}
async function startEssay(rows,filter=null) {
  if (!rows.length || rows.some(q=>!q)) throw new Error("试卷已更新，请刷新题库");
  const first=$("writing").hidden;
  if (first) homeScroll=window.scrollY;
  await displayWriting(0,null,rows,filter);
  if (first && !returning) history.pushState({practice:true},"",location.pathname);
}
function openEssay(rows,filter=null) {
  run(()=>startEssay(rows,filter));
}
function nextWriting(i) {
  const w=writing;
  $("essayJump").value=writingIndex;
  run(async()=>{
    stopClock(w);
    try {
      await essayDrafts.save(w);
      await displayWriting(i);
    } finally { if(w===writing) startClock(w); }
  });
}
$("essayJump").onchange=()=>nextWriting(Number($("essayJump").value));
$("essayNext").onclick=()=>writingIndex+1<writingRows.length ? nextWriting(writingIndex+1) : backToCatalog();
$("essayBack").onclick=backToCatalog;
function leaveEssay() {
  if (busy) { returning=true; return; }
  const w=writing;
  if (!w) return;
  stopClock(w);
  if(w.dirty || w.body) essayDrafts.remember(w);
  run(async()=>{
    try { await essayDrafts.save(w); }
    catch (e) {
      history.pushState({practice:true},"",location.pathname);
      startClock(w);
      throw e;
    }
    writing=null;
    returning=true;
  });
}
$("saveWriting").onclick=()=>run(()=>essayDrafts.save(writing));
$("pauseWriting").onclick=()=>{
  const w=writing;
  w.paused=!w.paused;
  if(w.paused) stopClock(w); else startClock(w);
  $("answerText").readOnly=w.paused || !!w.pending;
  $("pauseWriting").replaceChildren(icon(w.paused?"play":"pause"));
  $("pauseWriting").title=w.paused?"继续计时":"暂停计时";
  $("pauseWriting").setAttribute("aria-label",$("pauseWriting").title);
};
$("rewrite").onclick=()=>run(()=>displayWriting(writingIndex));

function updateSubmissionControls(w) {
  const pending=!!w.pending;
  $("answerText").readOnly=pending || w.paused;
  $("submitWriting").textContent=pending?"重试提交":"提交并对照";
  $("pauseWriting").hidden=$("saveWriting").hidden=$("mark").hidden=$("unmark").hidden=pending;
  if (pending) $("saveState").textContent="提交未确认";
}

function showSubmittedEssay(w,attempt) {
  essayDrafts.confirmed(w);
  w.submitted=true;
  w.pending=null;

  $("essayClock").textContent=durationText(w.elapsed);
  $("pauseWriting").hidden=$("editArea").hidden=$("mark").hidden=$("unmark").hidden=true;
  const comparison=$("comparison");
  comparison.hidden=$("rewrite").hidden=false;
  const review=element("div","");
  const status=element("p","");
  status.setAttribute("role","status");
  const retry=element("button","重新加载参考答案","primary");
  review.append(element("h3","我的作答"),element("div",w.body,"review-body"),status,retry);
  comparison.replaceChildren(element("p","已提交 · 用时 "+durationText(w.elapsed),"success"),review);
  studyPlan.essayResult(writingRows.length===1 && !writingFilter);
  if (writingFilter && writingIndex===writingRows.length-1) {
    const again=element("button","再随机一组","reroll");
    again.onclick=()=>configureDraw(writingFilter);
    comparison.append(again);
  }
  async function loadReview() {
    retry.hidden=true;
    status.textContent="正在加载参考答案…";
    try {
      const detail=await api("exam/history/essay/"+attempt);
      if (writing!==w) return;
      const content=element("div","");
      renderReview(content,detail,attempt,{showPrompt:false});
      review.replaceWith(content);
    } catch {
      status.textContent="参考答案暂时无法读取，答卷已保存。";
      retry.hidden=false;
    }
  }
  retry.onclick=loadReview;
  loadReview();
  comparison.scrollIntoView({block:"start"});
}

$("submitWriting").onclick=()=>run(async()=>{
  const w=writing;
  clearTimeout(w.defer);
  stopClock(w);
  let result;
  try {
    if(w.saving) await w.saving;
    if(w.conflict) throw new Error("请先解决草稿冲突");
    if (!w.pending) w.updated=Date.now();
    w.pending ??= {eventId:crypto.randomUUID(),body:w.body,elapsedMs:w.elapsed,marks:w.marks,version:w.version};
    essayDrafts.remember(w);
    $("answerText").readOnly=true;
    result=await api("exam/essays/"+w.id,w.pending);
  } catch (error) {
    if(error.status===409) {
      w.pending=null;
      if (!w.conflict) await essayDrafts.conflict(w);
    }
    updateSubmissionControls(w);
    startClock(w);
    throw error;
  }
  showSubmittedEssay(w,result.attempt);
});
setInterval(()=>{
  if (writing) $("essayClock").textContent=durationText(elapsedWriting(writing));
},500);
document.addEventListener("visibilitychange",()=>{
  const w=writing;
  if(!w || w.submitted) return;
  if(document.hidden) {
    stopClock(w);
    if(w.dirty || w.body) {
      essayDrafts.remember(w);
      essayDrafts.save(w).catch(()=>{});
    }
  } else startClock(w);
});
window.addEventListener("pagehide",()=>{
  if(writing && (writing.dirty || writing.body)) essayDrafts.remember(writing);
});
