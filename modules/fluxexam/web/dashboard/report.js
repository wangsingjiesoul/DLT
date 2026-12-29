"use strict";

if (sessionToken) {
  const {view, active, body, button, field, tools, sheet} = portal;
  async function load() {
    const [report, plan, list] = await Promise.all([api("exam/report"), api("exam/plan"), api("exam/papers")]);
    const profile = report.profiles[0];
    const target = profile?.direction === "国考" ? "国考" : profile?.region;
    const weak = report.topics.find(t => t.total >= 5 && t.correct < t.total);
    let region = list.some(p => p.province === target) ? target : "";
    let note = target && !region ? "暂无目标地区试卷，可先使用全国题库。" : "";
    if (weak && region) {
      const rows = await api("exam/catalog?" + new URLSearchParams({province:region}));
      if (!rows.some(row => row.category === weak.category)) {
        note = region + "暂无" + weak.category + "题，已为你选择全国题库。";
        region = "";
      }
    }
    return {report, plan, list, weak, region, note};
  }

  function select(label, values, initial) {
    const wrap = element("label", label);
    const input = document.createElement("select");
    for (const value of values) input.add(new Option(value || "全国", value));
    if (values.includes(initial)) input.value = initial;
    wrap.append(input);
    body.append(wrap);
    return input;
  }

  function goalsText({choiceGoal, essayGoal}) {
    return "行测 " + choiceGoal + " 题 · 申论 " + essayGoal + " 题";
  }

  function showSaved(plan, progressKnown) {
    const {choiceGoal, essayGoal} = plan.settings;
    body.replaceChildren(element("h3", "每日计划已更新"), element("p", goalsText(plan.settings)));
    const action = (label, subject) => button(label, () => {
      sheet.close();
      return studyPlan.start(subject);
    }, "primary");
    const pendingChoice = choiceGoal && roundRecovery.forDay("daily", plan.today)?.pending;
    if (!progressKnown) {
      body.append(element("p", "进度暂时无法读取，请返回今日计划后点「重新加载」。"));
    } else if (pendingChoice || plan.pendingEssay) {
      if (pendingChoice) body.append(action("核对行测提交", "choice"));
      if (plan.pendingEssay) body.append(action("核对申论提交", "essay"));
    } else if (plan.choices < choiceGoal) {
      body.append(action("开始今日行测 · 还差 " + (choiceGoal - plan.choices) + " 题", "choice"));
    } else if (plan.essays < essayGoal && plan.nextEssay) {
      body.append(action("开始今日申论", "essay"));
    } else if (plan.essays < essayGoal) {
      body.append(element("p", "今日暂无可练申论题。"));
    } else if (choiceGoal || essayGoal) {
      body.append(element("p", "今天的目标已完成。"));
    }
    body.append(button("返回今日计划", () => sheet.close()), button("查看学习报告", reportView));
  }

  function configure() {
    const editor = () => Promise.all([api("exam/report/route"), api("exam/papers")]);
    return view("备考路线", editor, ([route, list], revision) => {
      const {settings, capacity, rules} = route;
      const profile = route.profile || {};
      const direction = select("目标考试", ["省考", "国考", "其他"], profile.direction);
      const regions = new Set(["", ...list.map(p => p.province).filter(name => name !== "国考")]);
      if (profile.region) regions.add(profile.region);
      const region = select("专项地区", Array.from(regions), profile.region ?? province);
      direction.onchange = () => { region.parentElement.hidden = direction.value === "国考"; };
      direction.onchange();
      const foundation = select("备考阶段", ["入门", "进阶", "冲刺"], profile.foundation);
      const minutes = field("每天可用（分钟）", "number", profile.minutes || 60);
      Object.assign(minutes, {min:5, max:480, required:true});
      const date = field("考试日期（选填）", "date", settings.examDate || "");
      date.id = "routeExamDate";
      date.min = "0001-01-01";
      date.max = "9999-12-31";
      studyPlan.bindDate(date);
      const fields = element("div", "", "route-fields");
      fields.append(...body.children);
      const preview = element("div", "", "route-preview");
      preview.setAttribute("role", "status");
      const total = element("strong", "");
      const hint = element("small", "");
      preview.append(element("span", "预计每日目标 · 全国题库"), total, hint);
      function update() {
        if (!minutes.validity.valid) {
          total.textContent = "请输入 5 到 480 之间的整数";
          hint.textContent = "";
          return;
        }
        const time = minutes.valueAsNumber;
        const essayGoal = capacity.hasEssay && time >= rules.essayThreshold ? 1 : 0;
        const perChoice = rules.minutesPerChoice[foundation.value];
        const budget = Math.floor((time - essayGoal * rules.essayMinutes) / perChoice);
        const choiceGoal = Math.min(budget, rules.maxChoices, capacity.choices);
        total.textContent = goalsText({choiceGoal, essayGoal});
        const notes = [];
        if (!choiceGoal && !essayGoal) {
          notes.push("本次没有可安排的题目，应用后将关闭每日题量目标。");
        } else if (!capacity.hasEssay) notes.push("暂无申论题，全部时间用于行测。");
        else if (essayGoal) notes.push("已为申论预留 " + rules.essayMinutes + " 分钟。");
        else notes.push("每天满 " + rules.essayThreshold + " 分钟可加入申论。");
        if (!capacity.choices && capacity.hasEssay) notes.push("暂无行测题。");
        if (choiceGoal && choiceGoal < budget) {
          notes.push(choiceGoal === capacity.choices
            ? "行测时间够做 " + budget + " 题，题库目前有 " + choiceGoal + " 题。"
            : "行测每日最多 " + rules.maxChoices + " 题。");
        }
        hint.textContent = notes.join("");
        return {choiceGoal, essayGoal};
      }
      minutes.oninput = foundation.onchange = update;
      update();
      const apply = button("应用到每日计划", async () => {
        if (!minutes.reportValidity() || !date.reportValidity()) return;
        fields.inert = true;
        try {
          const saved = await api("exam/report", {
            direction:direction.value, region:direction.value === "国考" ? "" : region.value,
            minutes:minutes.valueAsNumber, foundation:foundation.value,
            examDate:date.value || null, version:settings.version, preview:update()
          });
          // The route response doesn't include this browser's unconfirmed essay submissions.
          const refreshed = studyPlan.refresh();
          const verifyEssay = saved.settings.essayGoal && [...essayStorage.catalog(accountId).values()].includes(true);
          const plan = verifyEssay ? await refreshed : saved;
          if (active(revision)) showSaved(plan || saved, !!plan);
        } catch (error) {
          if (error.status !== 409) throw error;
          if (!active(revision)) return;
          apply.replaceWith(
            element("p", "计划或可练题量已更新。重新载入会替换上面的输入。"),
            button("重新载入路线", configure, "primary"));
        } finally {
          fields.inert = false;
        }
      }, "primary");
      body.append(fields, preview);
      if (settings.choiceGoal || settings.essayGoal) {
        body.append(element("small", "应用后将替换当前目标（" + goalsText(settings) + "）。"));
      }
      body.append(apply);
    });
  }

  function radar(topics) {
    const canvas = document.createElement("canvas");
    canvas.width = 600;
    canvas.height = 490;
    canvas.setAttribute("aria-hidden", "true");
    const ctx = canvas.getContext("2d");
    ctx.translate(300, 245);
    const names = [...subjects.keys()];
    const point = (i, radius) => [Math.sin(i * Math.PI / 3) * radius, -Math.cos(i * Math.PI / 3) * radius];
    function outline(radii, color) {
      ctx.beginPath();
      radii.forEach((radius, i) => ctx.lineTo(...point(i, radius)));
      ctx.closePath();
      ctx.strokeStyle = color;
      ctx.stroke();
    }
    ctx.lineWidth = 2;
    for (const radius of [45, 90, 135, 180]) outline(names.map(() => radius), "#cedfd7");
    ctx.fillStyle = "#315b52";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "24px sans-serif";
    names.forEach((name, i) => {
      ctx.fillText(name.replace("与表达", ""), ...point(i, 220));
    });
    ctx.lineWidth = 4;
    outline(names.map(name => {
      const row = topics.find(t => t.category === name);
      return row ? 180 * row.correct / row.total : 0;
    }), "#147563");
    ctx.fillStyle = "#2c93793b";
    ctx.fill();
    return canvas;
  }

  function trend(recent) {
    const graph = element("div", "", "report-week");
    const max = Math.max(1, ...recent.map(day => day.choices + day.essays));
    for (const {day, choices, essays} of recent) {
      const item = element("div", "");
      const bar = element("i", "");
      const count = choices + essays;
      bar.style.height = Math.max(2, 58 * count / max) + "px";
      item.title = day + " · 行测 " + choices + " 题，申论 " + essays + " 题";
      item.append(element("b", count), bar, element("small", day.slice(5).replace("-", "/")));
      graph.append(item);
    }
    body.append(element("h3", "每日练习题数"), graph, element("small", "行测与申论合计，每天同题只计一次。"));
  }

  function reportView() {
    return view("学习报告", load, ({report, plan, list, weak, region, note}, revision) => {
      const {summary, topics, profiles, streak} = report;
      const profile = profiles[0];
      const hero = element("div", "", "report-hero");
      hero.append(element("small", "近 7 天 · 行测正确率"),
        element("strong", summary.rate == null ? "待练习" : summary.rate + "%"),
        element("span", "行测 " + summary.choices + " 次 · 申论 " + summary.essays + " 次 · 连续学习 " + streak + " 天"));
      body.append(hero);
      const previous = summary.previous == null ? "暂无记录" : summary.previous + "%";
      const comparison = element("div", "", "week-comparison");
      comparison.append(element("span", "前 7 天正确率 " + previous),
        element("span", "近 7 天用时 " + durationText(summary.duration)));
      body.append(comparison);
      trend(plan.recent);
      body.append(element("h3", "行测六科 · 每题最近一次作答"));
      const panel = element("div", "", "report-topics");
      const details = element("div", "");
      const names = new Set([...subjects.keys(), ...topics.map(t => t.category)]);
      for (const name of names) {
        const row = topics.find(t => t.category === name);
        const line = element("div", "", "mock-line");
        line.append(element("span", name), element("b", row ? row.correct + " / " + row.total : "未练"));
        details.append(line);
      }
      panel.append(radar(topics), details);
      body.append(panel, element("small", "图中未练科目位于中心。每科满 5 题后参与薄弱项推荐。"));
      body.append(element("h3", "下周建议"));
      if (profile) body.append(element("p", [profile.direction, profile.region, profile.foundation, "每天 " + profile.minutes + " 分钟"].filter(Boolean).join(" · ")));
      if (note) body.append(element("p", note));
      if (list.length) {
        body.append(element("p", weak ? "优先复习" + weak.category + "，再用新题检验掌握情况。" : "通过自适应训练补充各科练习。"),
          button((region || "全国") + " · " + (weak?.category || "自适应训练"), async () => {
            const groups = await switchCourse("choice", region);
            if (!active(revision)) return;
            if (province !== region || (weak && !groups.has(weak.category))) {
              return reportView();
            }
            sheet.close();
            openPractice(weak ? {category:weak.category} : {training:"adaptive"});
          }, "primary"));
      }
      body.append(button("备考路线", configure));
    });
  }
  tools.push(["备考路线", configure]);
  $("publicTools").append(button("学习报告", reportView));
}
