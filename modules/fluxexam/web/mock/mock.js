"use strict";

if (sessionToken) {
  const {view, active, body, status, button, field, sheet} = portal;
  const endpoint = "exam/mock";
  const sessionPath = id => endpoint + "/" + id;
  const title = challenge => challenge ? "每日挑战" : "限时模考";
  const score = (correct, total) => Math.round(100 * correct / total) + "%";

  function lobby(challenge) {
    return view(title(challenge), () => Promise.all([
      api(endpoint + "?challenge=" + challenge), challenge ? [] : api("exam/papers")
    ]), ([sessions, list]) => {
      const history = sessions.filter(item => Boolean(item.challenge_day) === challenge);
      const current = history.find(item => !item.finished_at && (!challenge || item.challenge_day === todayCN()));
      const overnight = challenge && history.find(item => !item.finished_at && item.challenge_day !== todayCN());
      const completed = history.filter(item => item.finished_at);
      const daily = challenge && completed.find(item => item.challenge_day === todayCN());
      body.append(element("p", challenge
        ? "全站同题，每天一次。最多 10 题，限时 15 分钟，北京时间零点换题。"
        : "作答自动保存，关闭后继续计时。时间到自动交卷。"));
      if (overnight) {
        body.append(button("继续昨日挑战 · 已答 " + overnight.answered + " / " + overnight.total,
          () => resume(overnight.id)));
      }
      if (current || daily) {
        const item = current || daily;
        const action = current ? "继续作答 · 已答 " + item.answered + " / " + item.total : "查看今日成绩";
        body.append(element("strong", item.title), button(action, () => resume(item.id), "primary"));
        if (current && mockRecovery.read(item)) body.append(element("small", "有待确认的操作，进入后核对。"));
      } else if (challenge) {
        body.append(button("开始挑战", () => start({challenge:true}), "primary"));
      } else if (list.length) {
        const select = document.createElement("select");
        const label = element("label", "行测试卷");
        for (const paper of list) select.add(new Option(paper.title + " · " + paper.total + " 题", paper.id));
        label.append(select);
        body.append(label);
        const minutes = field("限时（分钟）", "number", 120);
        Object.assign(minutes, {min:1, max:240, required:true});
        body.append(button("开始模考", () => {
          if (minutes.reportValidity()) return start({paper:Number(select.value), minutes:minutes.valueAsNumber});
        }, "primary"));
      } else body.append(element("p", "暂无可用的行测试卷。"));
      if (completed.length) {
        body.append(element("h3", "近期成绩"));
        if (completed.length > 1) {
          const graph = element("div", "", "score-trend");
          graph.setAttribute("aria-label", "按交卷记录从早到晚的正确率");
          for (const entry of completed.slice(0, 7).reverse()) {
            const column = element("div", "");
            const rate = score(entry.correct, entry.total);
            const bar = element("i", "");
            bar.style.height = Math.max(2, 60 * entry.correct / entry.total) + "px";
            const date = new Intl.DateTimeFormat("zh-CN", {
              timeZone:"Asia/Shanghai", month:"numeric", day:"numeric"
            }).format(new Date(entry.finished_at));
            column.append(element("b", rate), bar, element("small", date));
            graph.append(column);
          }
          body.append(graph);
        }
        const timestamp = new Intl.DateTimeFormat("zh-CN", {
          timeZone:"Asia/Shanghai", month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit", hourCycle:"h23"
        });
        for (const item of completed) {
          const link = button("", () => resume(item.id), "score-link");
          const label = element("span", item.title);
          const date = timestamp.format(new Date(item.finished_at));
          label.append(element("small", date + " 交卷 · 答对 " + item.correct + " / " + item.total));
          link.append(label, element("b", score(item.correct, item.total)));
          body.append(link);
        }
      }
    });
  }

  function start(options) {
    return view(title(options.challenge), () => api(endpoint, options), exam);
  }
  function resume(id, discard) {
    return view("答题记录", () => api(sessionPath(id)), (session, revision) => {
      if (discard) mockRecovery.clear(session, discard);
      exam(session, revision);
    });
  }

  function exam(session, revision) {
    const rows = session.rows;
    const done = Boolean(session.finished_at);
    const challenge = Boolean(session.challenge_day);
    $("sheetName").textContent = done ? "成绩与解析" : title(challenge);
    if (!rows.length) {
      body.append(element("p", "本场试题已下架。"));
      return;
    }
    let at = Math.max(0, rows.findIndex(q => !q.choice));
    const recovery = mockRecovery.restore(session);
    if (recovery.notice) body.append(element("p", recovery.notice));
    if (recovery.index != null) at = recovery.index;
    if (done) {
      at = Math.max(0, rows.findIndex(q => q.choice !== q.answer));
      results(session);
      run(() => loadCatalog(province));
    }
    const head = element("div", "", "mock-line");
    const counter = element("strong", "");
    const clock = element("time", "");
    const card = element("details", "", "mock-card");
    const numbers = element("div", "", "mock-numbers");
    const question = element("section", "", "mock-question");
    const controls = element("div", "", "mock-controls");
    const summary = element("summary", "");
    card.append(summary, numbers);
    head.append(counter, clock);
    const shortcuts = element("div", "", "mock-jumps");
    const filters = [
      ["未答", row => !row.choice],
      ["标记", row => row.marked]
    ];
    if (done) filters.unshift(["错题", row => row.choice && row.answer !== row.choice]);
    for (const [name, matches] of filters) {
      const jump = element("button", "");
      jump.onclick = () => {
        const next = rows.findIndex((row, i) => i > at && matches(row));
        const target = next < 0 ? rows.findIndex(matches) : next;
        if (target >= 0 && target !== at) return save({}, target);
      };
      jump.title = "跳到下一道" + name;
      shortcuts.append(jump);
    }
    body.append(head, shortcuts, question, controls, card);
    const finish = button("交卷", () => {
      const count = rows.filter(q => !q.choice).length;
      if (confirm((count ? "还有 " + count + " 题未答。" : "") + "确认交卷并查看成绩？")) save({}, at, true);
    }, "primary");
    if (!done) {
      $("sheetName").append(clock);
      body.append(finish, element("small", "已选答案自动保存，关闭后继续计时，到时自动交卷。"));
    } else body.append(button("返回" + title(challenge), () => lobby(challenge)));

    let deadline = performance.now() + session.remaining;
    let started = performance.now();
    let pending = false;
    let timer;
    function save(change, next, submit = false) {
      if (done) return show(next);
      if (pending || !active(revision)) return;
      if (mockRecovery.read(session)) return resume(session.id);
      const q = rows[at];
      const elapsedMs = Math.min(86400000, q.elapsed_ms + Math.round(performance.now() - started));
      const payload = {position:q.position, choice:q.choice, marked:q.marked, ...change,
        elapsedMs, finish:submit, version:session.version};
      const entry = mockRecovery.stage(session, payload, q.id, rows[next].position);
      return send(entry, next);
    }

    function promptRetry(entry, next, conflict = false) {
      body.inert = true;
      const {choice, finish:submitting, marked} = entry.payload;
      const detail = (choice ? "选 " + choice : "未答") + (marked ? "，已标记" : "，未标记");
      const action = submitting ? "交卷未确认" : "第 " + (at + 1) + " 题" + detail + "，保存未确认";
      if (conflict) {
        status.append(element("span", "另一台设备已更新答案，请载入最新进度。"),
          button("重新载入", () => resume(session.id, entry), "primary"));
        return;
      }
      const hint = entry.raw ? "考试仍在计时。" : "本机存储不可用，请留在本页重试。";
      const discard = button("放弃重试", () => {
        if (confirm("放弃本次重试，重新读取服务器已保存的答卷？")) return resume(session.id, entry);
        promptRetry(entry, next);
      });
      const actions = element("span", "", "mock-retry");
      actions.append(discard, button("重试", () => send(entry, next, true), "primary"));
      status.append(element("span", action + "。" + hint), actions);
    }

    async function send(entry, next, retry = false) {
      if (pending || !active(revision)) return;
      pending = true;
      body.inert = true;
      status.textContent = "";
      const payload = entry.payload;
      try {
        // Recheck the authoritative deadline and version before resending the original change.
        if (retry) {
          const latest = await api(sessionPath(session.id));
          if (!active(revision)) return;
          const state = mockRecovery.check(latest, entry);
          if (state === "conflict") return promptRetry(entry, next, true);
          if (state !== "pending" || !mockRecovery.current(session, entry)) {
            return view("答题记录", () => latest, exam);
          }
        }
        const sent = performance.now();
        const saved = await api(sessionPath(session.id), payload);
        if (saved.done) {
          if (active(revision)) return resume(session.id);
          return;
        }
        mockRecovery.clear(session, entry);
        if (!active(revision)) return;
        session.version = saved.version;
        deadline = sent + saved.remaining;
        Object.assign(rows[at], {choice:payload.choice, marked:payload.marked, elapsed_ms:payload.elapsedMs});
        body.inert = false;
        if (at !== next) show(next);
        else {
          started = performance.now();
          update();
        }
      } catch (error) {
        if (active(revision)) promptRetry(entry, next, error.status === 409);
      } finally {
        pending = false;
      }
    }

    const mark = button("", () => save({marked:!rows[at].marked}, at));
    const previous = element("button", "上一题");
    const next = element("button", "下一题");
    previous.onclick = () => save({}, at - 1);
    next.onclick = () => save({}, at + 1);
    controls.append(previous);
    if (!done) controls.append(mark);
    controls.append(next);
    rows.forEach((q, i) => {
      const item = button(String(i + 1), () => save({}, i));
      numbers.append(item);
    });
    function update() {
      const q = rows[at];
      counter.textContent = (at + 1) + " / " + rows.length + "　" + q.category;
      if (done) clock.textContent = durationText(q.elapsed_ms);
      mark.textContent = q.marked ? "取消标记" : "标记";
      mark.setAttribute("aria-pressed", q.marked);
      previous.disabled = !at;
      next.disabled = at === rows.length - 1;
      summary.textContent = "答题卡　已答 " + rows.filter(r => r.choice).length + " / " + rows.length;
      filters.forEach(([name, matches], i) => {
        const jump = shortcuts.children[i];
        const count = rows.filter(matches).length;
        jump.textContent = name + " " + count;
        jump.disabled = count === 0 || (count === 1 && matches(q));
      });
      rows.forEach((row, i) => {
        const cell = numbers.children[i];
        cell.className = "";
        if (row.choice) cell.classList.add(done && row.choice !== row.answer ? "missed" : "hit");
        cell.classList.toggle("flag", row.marked);
        cell.setAttribute("aria-current", i === at);
        cell.setAttribute("aria-label", "第 " + (i + 1) + " 题 " + (row.choice || "未答") + (row.marked ? " 已标记" : ""));
      });
      for (const option of question.querySelectorAll(".choice")) {
        option.setAttribute("aria-pressed", option.dataset.letter === q.choice);
      }
    }
    function show(i) {
      at = i;
      started = performance.now();
      const q = rows[i];
      const images = [];
      question.replaceChildren();
      function content(parent, tag, text) {
        const node = element(tag, "");
        rich(node, text, q, images);
        parent.append(node);
      }
      if (q.material) content(question, "blockquote", q.material);
      content(question, "h3", q.stem);
      JSON.parse(q.options).forEach((text, n) => {
        const letter = letters[n];
        const option = button("", () => save({choice:letter}, i), "choice");
        option.dataset.letter = letter;
        option.append(element("b", letter));
        content(option, "span", text);
        if (done) {
          option.disabled = true;
          if (letter === q.answer) option.classList.add("right");
          else if (letter === q.choice) option.classList.add("miss");
        }
        question.append(option);
      });
      if (done) {
        question.append(element("strong", "正确答案 " + q.answer + "　你的选择 " + (q.choice || "未答")));
        content(question, "p", q.explanation);
      }
      Promise.all(images).catch(() => {
        if (active(revision) && at === i) question.prepend(element("p", "配图加载失败，请重新载入。"));
      });
      update();
      if (!done || navigated) sheet.scrollTop = head.offsetTop - sheet.querySelector(".sheet-title").offsetHeight;
    }
    let navigated = false;
    show(at);
    navigated = true;
    if (!done) {
      if (recovery.entry) promptRetry(recovery.entry, recovery.next, recovery.conflict);
      function tick() {
        if (!active(revision)) return clearInterval(timer);
        const left = Math.max(0, deadline - performance.now());
        clock.textContent = durationText(Math.ceil(left / 1000) * 1000);
        if (!left && !pending) {
          clearInterval(timer);
          resume(session.id);
        }
      }
      timer = setInterval(tick, 250);
      tick();
    }
  }

  function results({rows, title, challenge_day}) {
    const correct = rows.filter(q => q.choice === q.answer).length;
    const total = rows.length;
    const caption = "答对 " + correct + " / " + total + " 题";
    const hero = element("div", "", "report-hero");
    hero.append(element("small", title), element("strong", score(correct, total)), element("span", caption));
    body.append(hero);
    const groups = new Map();
    for (const q of rows) {
      const group = groups.get(q.category) || {total:0, correct:0, time:0};
      group.total++;
      if (q.choice === q.answer) group.correct++;
      group.time += q.elapsed_ms;
      groups.set(q.category, group);
    }
    for (const [name, group] of groups) {
      const line = element("div", "", "mock-line");
      line.append(element("span", name), element("span", group.correct + " / " + group.total + "　" + durationText(group.time)));
      body.append(line);
    }
    body.append(button("下载成绩卡", () => download(challenge_day, caption, score(correct, total))));
  }

  async function download(day, caption, rate) {
    const canvas = document.createElement("canvas");
    canvas.width = 1000;
    canvas.height = 600;
    const ctx = canvas.getContext("2d");
    const background = new Image();
    background.src = "./landing/river.png";
    await background.decode();
    ctx.drawImage(background, 0, 0, 1000, 600);
    ctx.fillStyle = "#154b42";
    ctx.font = "bold 38px serif";
    ctx.fillText(day ? "知岸 · 每日挑战" : "知岸 · 限时模考", 64, 95);
    ctx.font = "bold 128px Georgia";
    ctx.fillText(rate, 64, 290);
    ctx.font = "34px sans-serif";
    ctx.fillText(caption, 68, 370);
    if (day) ctx.fillText(day, 68, 465);
    const link = document.createElement("a");
    link.href = canvas.toDataURL();
    link.download = "知岸成绩.png";
    link.click();
  }
  for (const challenge of [true, false]) {
    $("publicTools").append(button(title(challenge), () => lobby(challenge)));
  }
}
