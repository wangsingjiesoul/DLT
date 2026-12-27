"use strict";

if (sessionToken) {
  const {view, active, body, button, field, tools, sheet} = portal;
  const load = () => Promise.all([api("exam/report"), api("exam/plan"), api("exam/papers")]);

  function select(label, values, initial) {
    const wrap = element("label", label);
    const input = document.createElement("select");
    for (const value of values) input.add(new Option(value || "全国", value));
    if (values.includes(initial)) input.value = initial;
    wrap.append(input);
    body.append(wrap);
    return input;
  }

  function configure() {
    return view("备考路线", load, ([report, plan, list], revision) => {
      const profile = report.profiles[0] || {};
      const direction = select("目标考试", ["省考", "国考", "其他"], profile.direction);
      const regions = new Set(["", ...list.map(p => p.province).filter(name => name !== "国考")]);
      if (profile.region) regions.add(profile.region);
      const region = select("专项地区", Array.from(regions), profile.region ?? province);
      direction.onchange = () => { region.parentElement.hidden = direction.value === "国考"; };
      direction.onchange();
      const foundation = select("备考阶段", ["入门", "进阶", "冲刺"], profile.foundation);
      const minutes = field("每天可用时间（分钟）", "number", profile.minutes || 60);
      Object.assign(minutes, {min:5, max:480, required:true});
      const date = field("考试日期（选填）", "date", plan.settings.examDate || "");
      date.max = "9999-12-31";
      body.append(element("p", "应用后会更新倒计时和全国每日目标。每天可用时间达到 45 分钟时，留出 25 分钟练申论。"),
        button("应用到每日计划", async () => {
          if (!minutes.reportValidity() || !date.reportValidity()) return;
          const saved = await api("exam/report", {
            direction:direction.value, region:direction.value === "国考" ? "" : region.value,
            minutes:minutes.valueAsNumber, foundation:foundation.value,
            examDate:date.value || null, version:plan.settings.version
          });
          studyPlan.refresh();
          if (!active(revision)) return;
          const {choiceGoal, essayGoal} = saved.settings;
          body.replaceChildren(element("h3", "每日计划已更新"),
            element("p", "行测 " + choiceGoal + " 题 · 申论 " + essayGoal + " 题"),
            button("查看学习报告", reportView, "primary"), button("返回今日计划", () => sheet.close()));
        }, "primary"));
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
    return view("学习报告", load, ([report, plan, list], revision) => {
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
      const target = profile?.direction === "国考" ? "国考" : profile?.region;
      const region = list.some(p => p.province === target) ? target : "";
      const weak = topics.find(t => t.total >= 5 && t.correct < t.total);
      body.append(element("h3", "下周建议"));
      if (profile) body.append(element("p", [profile.direction, profile.region, profile.foundation, "每天 " + profile.minutes + " 分钟"].filter(Boolean).join(" · ")));
      if (target && !region) body.append(element("p", "暂无目标地区试卷，可先使用全国题库。"));
      if (list.length) {
        body.append(element("p", weak ? "优先复习" + weak.category + "，再用新题检验掌握情况。" : "通过自适应训练补充各科练习。"),
          button((region || "全国") + " · " + (weak?.category || "自适应训练"), async () => {
            const groups = await switchCourse("choice", region);
            if (!active(revision)) return;
            sheet.close();
            if (weak && groups.has(weak.category)) {
              openPractice({category:weak.category});
            } else openPractice({training:"adaptive"});
          }, "primary"));
      }
      body.append(button("备考路线", configure));
    });
  }
  tools.push(["备考路线", configure]);
  $("publicTools").append(button("学习报告", reportView));
}
