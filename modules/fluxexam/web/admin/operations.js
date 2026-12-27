"use strict";

if (sessionToken) {
  const {open,active,body,status,field,button,tools} = portal;
  const types = {choice:"行测",essay:"申论",site:"意见"};
  const states = {draft:"草稿",pending:"待审核",published:"已发布",retired:"已下架"};
  const apiPath = "exam/admin";
  const line = text => element("p",text,"review-body");
  const row = (...children) => {
    const block = element("div","","public-actions");
    block.append(...children);
    body.append(block);
  };
  async function feedback(subject="site", question=null) {
    const version = open(question ? types[subject]+"纠错 · 第 "+question+" 号" : "意见反馈");
    const text = field("描述问题，请勿填写个人隐私","textarea");
    text.maxLength = 1500;
    body.append(button("提交反馈",async () => {
      await api("exam/feedback",{subject,question,body:text.value});
      if (active(version)) await feedback();
    },"primary"));
    const entries = await api("exam/feedback");
    if (!active(version)) return;
    for (const entry of entries) {
      body.append(line(types[entry.subject]+" · "+entry.body),
        element("blockquote",entry.response || "等待处理"));
    }
  }
  tools.push(["意见与纠错记录",()=>feedback()]);
  $("reportChoice").onclick = () => feedback("choice",queue[index].id).catch(e=>status.textContent=e.message);
  $("reportEssay").onclick = () => feedback("essay",writing.id).catch(e=>status.textContent=e.message);

  function editor(doc, id=0) {
    const version = open(id ? "审核与编辑试卷" : "导入新试卷");
    const type = document.createElement("select");
    type.setAttribute("aria-label","试卷类型");
    type.replaceChildren(new Option("行测","choice"),new Option("申论","essay"));
    type.value = doc?.subject || "choice";
    const file = document.createElement("input");
    file.type = "file";
    file.accept = ".json";
    file.setAttribute("aria-label","导入 JSON 文件");
    body.append(type,file);
    const source = field("试卷 JSON","textarea",doc ? JSON.stringify(JSON.parse(doc.content),null,2) : "");
    source.rows = 10;
    file.onchange = async () => {
      if (!file.files.length) return;
      if (file.files[0].size>1500000) return status.textContent="文件过大，请拆分试卷。";
      source.value = await file.files[0].text();
    };
    const note = field("原创说明或共享授权依据","text",doc?.permission_note || "");
    const trial = field("允许游客试练和每日挑战（行测）","checkbox");
    trial.checked = !!doc?.trial;
    const locked = !!doc && doc.status!=="draft";
    for (const control of [type,file,source,note,trial]) control.disabled = locked;
    async function change(action,extra={}) {
      await api(apiPath,{action,id,version:doc?.version || 0,...extra});
      if (active(version)) await dashboard();
    }
    if (!locked) body.append(button("保存草稿",async () => {
      let parsed;
      try { parsed=JSON.parse(source.value); }
      catch { throw new Error("请检查 JSON 语法。"); }
      await change("draft",{text:note.value,document:parsed,subject:type.value,trial:trial.checked});
    },"primary"));
    if (doc?.status==="pending") row(button("退回编辑",()=>change("return")),
      button("审核发布",()=>confirm("已检查题面、解析和共享授权，确认发布？") && change("publish"),"primary"));
    if (doc?.status==="retired") body.append(button("重新发布",()=>change("publish")));
    if (doc?.status==="published") body.append(button("下架",()=>confirm("确认下架这套试卷？") && change("retire"),"danger"));
    body.append(button("返回运营中心",()=>dashboard()));
  }

  async function dashboard(search="",before=0) {
    const version=open("知岸运营中心");
    status.textContent="读取中…";
    const data=await api(apiPath+"?"+new URLSearchParams({search,before}));
    if (!active(version)) return;
    const stats=data.stats;
    status.textContent="";
    body.append(element("strong","今日学习 · 北京时间"),
      line("学习账号 "+stats.accounts+" · 今日作答人数 "+stats.active+" · 作答 "+stats.answers+" 次"),
      line("七天前作答者今日回访 "+stats.returning+" / "+stats.cohort+" · AI 点评 "+stats.reviews+" 次，预留 "+stats.reserved+" 分"));
    function section(title) {
      const details=document.createElement("details");
      details.append(element("summary",title));
      const content=element("div","","portal-list");
      details.append(content);
      body.append(details);
      return content;
    }
    async function change(action,id,text) {
      await api(apiPath,{action,id,text});
      if (active(version)) await dashboard(search,before);
    }
    row(button("新建试卷",()=>editor(),"primary"),button("发布公告",()=>{
      const text=prompt("公告内容");
      if (text) return change("announce",0,text);
    }));
    const papers=section("试卷与审核");
    for (const item of data.papers) {
      papers.append(button(states[item.status]+" · "+item.title,async ()=>{
        const doc=await api(apiPath+"/document/"+item.id);
        if (active(version)) editor(doc,item.id);
      }));
      if (item.status==="draft") papers.append(button("提交审核 · "+item.id,async ()=>{
        await api(apiPath,{action:"submit",id:item.id,version:item.version});
        if (active(version)) await dashboard();
      }));
    }
    if (data.papers.length===30) papers.append(button("更早的试卷",()=>dashboard(search,data.papers.at(-1).id)));
    if (before) body.append(button("返回第一页",()=>dashboard(search)));
    const reports=section("待处理反馈 · "+data.feedback.length);
    for (const item of data.feedback) {
      reports.append(line(types[item.subject]+" "+(item.question_id || "")+" · "+item.body),button("回复并结项",()=>{
        const response=prompt("给用户的回复");
        if (response) return change("reply",item.id,response);
      }));
    }
    const news=section("当前公告");
    for (const item of data.news) news.append(line(item.body),button("撤回",()=>change("withdraw",item.id)));
    const accounts=section("学习账号");
    accounts.append(button("搜索用户名",()=>{
      const value=prompt("输入用户名片段",search);
      if (value!==null) return dashboard(value);
    }));
    for (const item of data.accounts) {
      const action=item.suspended?"恢复":"停用";
      accounts.append(button(item.id+" · "+item.username+" · "+action,()=>{
        if (confirm("确认"+action+"学习账号 "+item.username+"？此操作影响知岸与流词。"))
          return change(item.suspended?"restore":"suspend",item.id);
      }));
    }
    if (data.accounts.length===30) accounts.append(button("下一页账号",()=>dashboard(search,data.accounts.at(-1).id)));
    const logs=section("最近操作");
    const actions={suspend:"停用",restore:"恢复",publish:"发布",submit:"提审",return:"退回",retire:"下架",reply:"回复",announce:"公告",withdraw:"撤回",draft:"存稿"};
    for (const item of data.logs) logs.append(line(new Date(item.created_at).toLocaleString()+" · "+item.actor+" · "+actions[item.action]+" #"+item.target));
  }
  api(apiPath+"/access").then(({admin})=>{
    if (admin) tools.push(["运营中心",()=>dashboard()]);
  }).catch(()=>{});
}
