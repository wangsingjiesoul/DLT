"use strict";

const portal = (() => {
  const sheet = $("publicSheet");
  const body = $("sheetBody");
  const status = $("sheetStatus");
  const profile = JSON.parse(localStorage.getItem("fluxword_user") || "{}") || {};
  let revision = 0;
  let mail = false;
  let preview = [];
  const tools = [];
  function open(title) {
    if (sheet.open) sheet.close();
    revision++;
    $("sheetName").textContent = title;
    body.inert = false;
    body.replaceChildren();
    status.textContent = "";
    sheet.showModal();
    sheet.scrollTop = 0;
    return revision;
  }
  function active(version) {
    return sheet.open && revision === version;
  }
  async function view(title, load, render) {
    const version = open(title);
    body.append(element("p", "正在加载…"));
    try {
      const result = await load();
      if (!active(version)) return;
      body.replaceChildren();
      render(result, version);
    } catch (error) {
      if (!active(version)) return;
      body.replaceChildren(button("重试", () => view(title, load, render)));
      status.textContent = error instanceof TypeError ? "网络连接中断，请重试。" : error.message;
    }
  }
  function button(text, action, cls = "") {
    const b = element("button", text, cls);
    b.type = "button";
    b.onclick = async () => {
      const current = revision;
      b.disabled = true;
      status.textContent = "";
      try {
        await action();
      } catch (error) {
        const message = error instanceof TypeError ? "网络连接中断，请重试。" : error.message;
        if (active(current)) status.textContent = message;
        else if (!sheet.open) window.alert(message);
      } finally {
        b.disabled = false;
      }
    };
    return b;
  }
  function field(label, type = "text", value = "") {
    const wrap = element("label", label);
    const input = document.createElement(type === "textarea" ? "textarea" : "input");
    if (type !== "textarea") input.type = type;
    input.value = value;
    wrap.append(input);
    body.append(wrap);
    return input;
  }
  $("dismiss").onclick = () => sheet.close();
  sheet.addEventListener("cancel", () => { revision++; });
  function login(register) {
    if (registering !== register) $("switchAuth").click();
    $("auth").append($("notice"));
    $("loginDialog").showModal();
    $("login").elements.username.focus();
  }
  $("loginDialog").onclose = () => {
    message();
    $("reload").before($("notice"));
  };
  $("closeLogin").onclick = () => $("loginDialog").close();
  $("toLogin").onclick = () => login(false);
  $("createAccount").onclick = () => login(true);
  const symbols = {studyPlan:"landmark",catalogTitle:"layers",draw:"pencil",review:"history",myAccount:"book-open-check"};
  for (const item of $("mobileTabs").children) {
    item.prepend(icon(symbols[item.dataset.jump]));
    item.onclick = () => {
      let id = item.dataset.jump;
      if (id === "draw" || id === "myAccount") return $(id).click();
      if (id === "review") id = course === "essay" ? "essayReview" : "choiceReview";
      $(id).scrollIntoView({block:"start"});
    };
  }

  function trial() {
    const paper = $("trialPaper");
    paper.hidden = false;
    let i = 0;
    const answers = [];
    function show() {
      const q = preview[i];
      const start = performance.now();
      const head = element("div","","trial-head");
      head.append(element("strong","精选试练"),element("span",q.category),
        element("small",(i+1)+" / "+preview.length));
      paper.replaceChildren(head);
      if (q.material) paper.append(element("blockquote",q.material));
      const list = element("div","","trial-options");
      paper.append(element("h2",q.stem),list);
      JSON.parse(q.options).forEach((label,n) => {
        const b = button("",async () => {
          list.inert = true;
          const entry = {choice:letters[n],elapsedMs:Math.min(86400000,Math.round(performance.now()-start)),eventId:crypto.randomUUID()};
          let result;
          try {
            result = await api("exam/trial",{paper:q.paper_id,question:q.id,choice:entry.choice});
          } catch (e) {
            list.inert = false;
            throw e;
          }
          answers.push({q,entry,correct:result.correct});
          list.children[letters.indexOf(result.answer)].classList.add("right-answer");
          if (!result.correct) b.classList.add("missed-answer");
          const feedback = element("blockquote",(result.correct?"答对了":"正确答案 "+result.answer)+" · "+result.explanation);
          const next = button(i+1 === preview.length ? "查看成绩" : "下一题",() => {
            if (++i < preview.length) {
              show();
              paper.scrollIntoView({block:"nearest"});
              return;
            }
            paper.replaceChildren(element("h2","答对 "+answers.filter(a=>a.correct).length+" / "+answers.length+" 题"),
              element("p","登录后可将本组结果保存至学习记录。"),
              button("登录并保存本组",() => {
                sessionStorage.setItem("fluxexam:trial",JSON.stringify(answers.map(({q,entry})=>({paper:q.paper_id,id:q.id,entry}))));
                $("toLogin").click();
              },"primary"),button("再练一次",trial));
          },"primary");
          paper.append(feedback,next);
          next.focus({preventScroll:true});
          feedback.scrollIntoView({block:"nearest"});
        },"choice");
        b.append(element("span",letters[n]),element("div",label));
        list.append(b);
      });
    }
    show();
  }

  function offerTrial() {
    const key = "fluxexam:trial";
    const raw = sessionStorage.getItem(key);
    if (!raw || !accountId) return;
    let batch;
    try {
      const data = JSON.parse(raw);
      // Earlier versions kept a plain list until the final answer was acknowledged.
      batch = Array.isArray(data) ? {total:data.length, items:data} : data;
      if (!batch.items.length || !batch.items.every(item =>
        Number.isSafeInteger(item?.paper) && Number.isSafeInteger(item.id) &&
        item.entry?.eventId && letters.includes(item.entry.choice))) throw new Error();
    } catch {
      sessionStorage.removeItem(key);
      return;
    }
    if (batch.owner && batch.owner !== accountId) return;
    const box = element("div", "", "public-actions trial-save");
    const progress = element("span", "");
    progress.setAttribute("role", "status");
    const count = () => "已确认 " + (batch.total - batch.items.length) + " / " + batch.total + " 题";
    const dismiss = () => {
      sessionStorage.removeItem(key);
      box.remove();
    };
    const discard = button("丢弃", dismiss);
    const save = button("保存到当前账号", async () => {
      discard.disabled = true;
      batch.owner = accountId;
      const persist = () => sessionStorage.setItem(key, JSON.stringify(batch));
      try {
        persist();
        while (batch.items.length) {
          progress.textContent = "试练保存中 · " + count();
          const item = batch.items[0];
          await api("exam/papers/" + item.paper + "/" + item.id + "/answer", item.entry);
          batch.items.shift();
          if (batch.items.length) persist();
        }
        dismiss();
      } catch (error) {
        const detail = error instanceof TypeError || error instanceof DOMException
          ? "连接中断" : error.message;
        progress.textContent = detail + " · " + count();
        save.textContent = "继续保存";
      } finally {
        discard.disabled = false;
        if (!$("catalog").hidden) await run(() => loadCatalog(province));
      }
    }, "primary");
    if (batch.owner) save.textContent = "继续保存";
    progress.textContent = batch.owner ? "试练待续传 · " + count() : "试练记录待保存";
    box.append(progress, save, discard);
    $("memberBar").prepend(box);
  }
  function syncMail() {
    $("registerCode").hidden = !mail || !registering;
    $("login").elements.code.disabled = $("registerCode").hidden;
    $("forgot").hidden = !mail || registering;
  }
  $("switchAuth").addEventListener("click",syncMail);
  $("sendCode").onclick = () => run(async () => {
    await api("auth/code",{email:$("login").elements.email.value,purpose:"register"});
    message("验证码已发送，10 分钟内有效。");
  });
  function verification(purpose) {
    const reset = purpose === "reset";
    open(reset ? "重置密码" : "验证邮箱");
    const name = reset && field("用户名");
    const email = field("账号邮箱","email",reset ? "" : profile.email);
    email.readOnly = !reset;
    body.append(button("发送验证码",async () => {
      await api("auth/code",{email:email.value,purpose});
      status.textContent = "请查收验证码，10 分钟内有效。";
    }));
    const code = field("邮箱验证码");
    const password = reset && field("新密码，8 至 72 位","password");
    body.append(button("确认",async () => {
      await api("auth/"+purpose,{username:name.value,email:email.value,code:code.value,password:password.value});
      if (!reset) {
        profile.emailVerified = true;
        localStorage.setItem("fluxword_user",JSON.stringify(profile));
      }
      sheet.close();
      message(reset ? "密码已重置，请重新登录。" : "邮箱验证成功。");
    },"primary"));
  }
  $("forgot").onclick = () => verification("reset");
  function privacy() {
    open("关于知岸与隐私");
    body.append(element("p","知岸免费提供行测、申论和备考计划。题库按发布范围展示，练习结果仅供自测。"),
      element("p","试练可免登录使用。学习账号与流词共用，用户名和邮箱用于账号识别与找回。登录凭据、本机进度和待提交草稿保存在浏览器中，请在共用设备上退出并清除本站数据。"),
      element("p","学习记录、计划、申论作答和反馈存入服务器。反馈内容交由运营人员处理，请勿提交个人敏感信息。AI 点评须逐次确认才会发送题干、正文和参考答案。"),
      element("p","个人中心可验证邮箱、反馈问题或注销学习账号。注销会删除两个应用中的账号和关联学习数据，备份随运维保留周期到期清理。"));
  }
  $("privacy").onclick = privacy;
  function closeAccount() {
    open("注销学习账号");
    body.append(element("p","将永久删除知岸和流词账号、两边的进度、私人试卷和答卷。请先自行保存需要的内容。"));
    const password = field("当前密码","password");
    const confirm = field("输入「注销学习账号」");
    body.append(button("永久注销", async () => {
      await api("auth/close",{username:profile.username,password:password.value,confirm:confirm.value});
      for (const key of Object.keys(localStorage)) {
        if (key.startsWith("fluxexam:essay:"+profile.id+":") ||
            key.startsWith("fluxexam:round:v1:"+profile.id+":") ||
            key.startsWith("fluxexam:mock:v1:"+profile.id+":")) localStorage.removeItem(key);
      }
      logout();
    },"danger"));
  }
  $("myAccount").onclick = () => {
    open("个人中心");
    body.append(element("strong",profile.username || "学习账号"));
    if (mail && profile.email && !profile.emailVerified) body.append(button("验证邮箱",()=>verification("verify")));
    for (const [label,action] of tools) body.append(button(label,action));
    body.append(button("隐私说明",privacy),button("退出账号",logout),button("注销学习账号",closeAccount,"danger"));
  };
  if (!sessionToken) $("welcome").hidden = $("guestLinks").hidden = false;
  else offerTrial();
  async function init() {
    try {
      const data = await api("exam/trial");
      mail = data.mail;
      syncMail();
      preview = data.questions;
      $("tryExam").textContent = preview.length ? "免费试练 "+preview.length+" 题" : "试题筹备中";
      $("tryExam").disabled = !preview.length;
      if (!sessionToken && preview.length) trial();
      $("tryExam").onclick = () => $("trialPaper").scrollIntoView({block:"start"});
      $("bulletin").replaceChildren(...data.news.map(row=>element("p",row.body)));
      $("memberNews").hidden = !data.news.length;
      $("memberNews").textContent = data.news.map(row=>row.body).join(" · ");
    } catch {
      $("tryExam").disabled = false;
      $("tryExam").textContent = "重新载入试题";
      $("tryExam").onclick = init;
    }
  }
  init();
  return {open, view, active, sheet, body, status, button, field, tools};
})();
