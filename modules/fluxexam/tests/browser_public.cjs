// Use only with a disposable preview database seeded with 021 and 029.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const {randomUUID} = require("node:crypto");
const base = "http://127.0.0.1:8037/flux-exam/";

async function check(browser, width) {
  const context = await browser.newContext({viewport:{width, height:860}});
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("dialog", dialog => dialog.accept());
  const click = name => page.getByRole("button", {name, exact:true}).click();
  const fits = async () => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll("dialog[open]")].every(d => d.scrollWidth <= d.clientWidth + 1)));
  };
  const snapshot = async name => {
    await fits();
    if (process.env.EXAM_SCREENSHOTS) {
      await page.screenshot({path:process.env.EXAM_SCREENSHOTS + "/" + name + "-" + width + ".png"});
    }
  };
  try {
    await page.goto(base);
    await page.waitForSelector("#trialPaper .choice");
    await snapshot("welcome");
    for (let i = 0; i < 5; i++) {
      await page.click("#trialPaper .choice:first-child");
      await click(i === 4 ? "查看成绩" : "下一题");
    }
    await click("登录并保存本组");
    await page.click("#switchAuth");
    const name = "public-" + randomUUID();
    const password = randomUUID();
    await page.fill("[name=username]", name);
    await page.fill("[name=password]", password);
    await page.fill("[name=email]", name + "@example.invalid");
    await page.click("#submit");
    await page.waitForSelector("#catalog:not([inert])");
    const attempts = [];
    const endpoint = "**/exam/papers/*/*/answer";
    await page.route(endpoint, async route => {
      attempts.push(route.request().postDataJSON());
      if (attempts.length === 3) {
        await route.fetch();
        return route.abort();
      }
      return route.continue();
    });
    await click("保存到当前账号");
    await page.getByText(/已确认 2 \/ 5 题/).waitFor();
    if (width === 1366) {
      await page.click("#logout");
      await page.click("#createAccount");
      const other = "other-" + randomUUID();
      await page.fill("[name=username]", other);
      await page.fill("[name=password]", randomUUID());
      await page.fill("[name=email]", other + "@example.invalid");
      await page.click("#submit");
      await page.waitForSelector("#catalog:not([inert])");
      assert.equal(await page.locator(".trial-save").count(), 0);
      await page.click("#logout");
      await page.click("#toLogin");
      await page.fill("[name=username]", name);
      await page.fill("[name=password]", password);
      await page.click("#submit");
    } else {
      await page.reload();
    }
    await click("继续保存");
    await page.waitForSelector(".trial-save", {state:"detached"});
    assert.equal(attempts.length, 6);
    assert.deepEqual(attempts[2], attempts[3]);
    await page.unroute(endpoint);
    await page.waitForFunction(() => document.querySelector("#summary").textContent.includes("已做 5"));
    await snapshot("member");
    const today = await page.evaluate(() => todayCN());
    const day = offset => new Date(Date.parse(today) + offset * 86400000).toISOString().slice(0, 10);
    await page.click("#editPlan");
    await page.fill("#examDate", day(-1));
    assert.equal(await page.textContent("#examDatePreview"), "所选日期已过去 1 天 · 北京时间");
    await page.fill("#examDate", today);
    assert.equal(await page.textContent("#examDatePreview"), "今天考试 · 北京时间");
    await page.click("#clearStudy");
    assert(await page.isHidden("#examDatePreview"));
    await page.fill("#examDate", day(12));
    assert.equal(await page.textContent("#examDatePreview"), "距考试 12 天 · 北京时间");
    await snapshot("plan-date");
    await page.click("#saveStudy");
    await page.locator("#countdown").filter({hasText:"距考试 12 天"}).waitFor();
    await click("每日挑战");
    await click("开始挑战");
    await page.waitForSelector(".mock-question .choice");
    await snapshot("challenge");
    const saves = [];
    const sessionEndpoint = "**/exam/mock/*";
    await page.route(sessionEndpoint, async route => {
      if (route.request().method() !== "POST") return route.continue();
      saves.push(route.request().postDataJSON());
      if (saves.length === 1) return route.abort();
      if (saves.length === 3) {
        await route.fetch();
        return route.abort();
      }
      return route.continue();
    });
    await page.click(".mock-question .choice:nth-of-type(1)");
    await page.waitForSelector("#sheetStatus button");
    const clock = await page.textContent("#sheetName time");
    await page.waitForFunction(value => document.querySelector("#sheetName time").textContent !== value, clock);
    assert(await page.isVisible(".mock-question h3"));
    await snapshot("retry-save");
    const mockKeys = () => page.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith("fluxexam:mock:v1:")));
    const reopenChallenge = async () => {
      await page.reload();
      await click("每日挑战");
      await page.getByText("有待确认的操作，进入后核对。").waitFor();
      await page.getByRole("button", {name:/继续作答/}).click();
    };
    assert.equal((await mockKeys()).length, 1);
    await reopenChallenge();
    await page.locator("#sheetStatus").filter({hasText:"第 1 题"}).waitFor();
    assert.equal(saves.length, 1);
    await click("重试");
    await page.waitForSelector(".mock-question [aria-pressed=true]");
    assert.deepEqual(saves[0], saves[1]);
    assert.deepEqual(await mockKeys(), []);
    await click("标记");
    await page.waitForSelector("#sheetStatus button");
    if (width === 1366) await click("重试");
    else await reopenChallenge();
    await page.waitForSelector(".mock-controls [aria-pressed=true]");
    assert.deepEqual(await mockKeys(), []);
    assert.equal(saves.length, 3);
    await page.unroute(sessionEndpoint);
    await click("未答 9");
    await page.waitForSelector(".mock-numbers button:nth-child(2)[aria-current=true]", {state:"attached"});
    await page.reload();
    await click("每日挑战");
    await page.getByRole("button", {name:/继续作答 · 已答 1/}).click();
    await click("标记 1");
    await page.waitForSelector(".mock-question [aria-pressed=true]");
    await click("取消标记");
    await page.waitForSelector(".mock-controls [aria-pressed=false]");
    await page.route(sessionEndpoint, async route => {
      assert(route.request().postDataJSON().finish);
      await route.fetch();
      await route.abort();
    }, {times:1});
    await click("交卷");
    await page.waitForSelector("#sheetStatus button");
    if (width === 1366) {
      await click("重试");
    } else {
      await page.reload();
      await click("每日挑战");
      await page.waitForSelector(".score-link small");
      assert.match(await page.textContent(".score-link small"), /交卷 · 答对/);
      await snapshot("challenge-history");
      await click("查看今日成绩");
    }
    await page.waitForSelector(".report-hero");
    assert.deepEqual(await mockKeys(), []);
    await snapshot("score");
    await click("未答 9");
    assert(await page.isVisible(".mock-question strong"));
    assert((await page.textContent(".mock-question strong")).includes("未答"));
    const download = page.waitForEvent("download");
    await click("下载成绩卡");
    assert.equal((await download).suggestedFilename(), "知岸成绩.png");
    await page.click("#dismiss");
    await click("限时模考");
    await click("开始模考");
    await page.waitForSelector(".mock-question .choice");
    // A failed reload must not dispose of a local answer before the server state is available.
    await page.route(sessionEndpoint, route => route.abort(), {times:1});
    await page.click('.mock-question [data-letter="D"]');
    await page.waitForSelector("#sheetStatus button");
    await page.route(sessionEndpoint, route => route.abort(), {times:1});
    await click("放弃重试");
    await page.waitForSelector("#sheetBody button");
    assert.equal((await mockKeys()).length, 1);
    await click("重试");
    await page.waitForSelector(".mock-question .choice");
    assert.deepEqual(await mockKeys(), []);
    assert.equal(await page.locator(".mock-question [aria-pressed=true]").count(), 0);

    // A second tab writes a different answer while this tab still has the old version.
    const second = await page.context().newPage();
    try {
      await second.goto(base);
      await second.getByRole("button", {name:"限时模考"}).click();
      await second.getByRole("button", {name:/继续作答/}).click();
      await second.click('.mock-question [data-letter="B"]');
      await second.waitForSelector(".mock-question [aria-pressed=true]");
    } finally {
      await second.close();
    }
    await page.click('.mock-question [data-letter="A"]');
    await page.waitForSelector("#sheetStatus button");
    if (width === 320) {
      await page.reload();
      await click("限时模考");
      await page.getByRole("button", {name:/继续作答/}).click();
    }
    await click("重新载入");
    await page.waitForSelector(".mock-question .choice");
    assert.deepEqual(await mockKeys(), []);
    await click("上一题");
    await page.waitForSelector('.mock-question [data-letter="B"][aria-pressed=true]');
    await page.route(sessionEndpoint, route => route.abort(), {times:1});
    await click("交卷");
    await page.waitForSelector("#sheetStatus button");
    await page.reload();
    await click("限时模考");
    await page.getByRole("button", {name:/继续作答/}).click();
    await page.locator("#sheetStatus").filter({hasText:"交卷未确认"}).waitFor();
    await click("重试");
    await page.waitForSelector(".report-hero");
    await page.click("#dismiss");
    await click("学习报告");
    await page.waitForSelector(".report-topics");
    await snapshot("report");
    await click("备考路线");
    const minutes = page.locator("#sheetBody input[type=number]");
    const expectGoals = (choices, essays) =>
      page.getByText("行测 " + choices + " 题 · 申论 " + essays + " 题", {exact:true}).waitFor();
    await minutes.waitFor();
    assert.equal(await page.inputValue("#routeExamDate"), day(12));
    assert.equal(await page.textContent("#routeExamDatePreview"), "距考试 12 天 · 北京时间");
    await page.fill("#routeExamDate", day(1));
    assert.equal(await page.textContent("#routeExamDatePreview"), "距考试 1 天 · 北京时间");
    await minutes.fill("4");
    await click("应用到每日计划");
    await page.getByText("请输入 5 到 480 之间的整数").waitFor();
    await minutes.fill("44");
    await expectGoals(12, 0);
    await minutes.fill("45");
    await expectGoals(6, 1);
    await page.getByLabel("备考阶段").selectOption("进阶");
    await expectGoals(10, 1);
    await page.getByLabel("备考阶段").selectOption("入门");
    await minutes.fill("90");
    await expectGoals(12, 1);
    await page.getByText(/题库目前有 12 题/).waitFor();
    await snapshot("route");
    const another = await context.newPage();
    try {
      await another.goto(base);
      await another.getByRole("button", {name:"学习报告"}).click();
      await another.getByRole("button", {name:"备考路线"}).click();
      await another.getByLabel("目标考试").selectOption("国考");
      await another.locator("#sheetBody input[type=number]").fill("90");
      await another.getByRole("button", {name:"应用到每日计划"}).click();
      await another.getByText("每日计划已更新").waitFor();
      await another.getByText("行测 12 题 · 申论 1 题", {exact:true}).waitFor();
    } finally {
      await another.close();
    }
    await click("应用到每日计划");
    await page.getByText("计划或可练题量已更新。", {exact:false}).waitFor();
    assert.equal(await minutes.inputValue(), "90");
    assert.equal(await page.getByLabel("目标考试").inputValue(), "省考");
    await click("重新载入路线");
    await expectGoals(12, 1);
    assert.equal(await page.textContent("#routeExamDatePreview"), "距考试 12 天 · 北京时间");
    assert.equal(await page.getByLabel("目标考试").inputValue(), "国考");
    await minutes.fill("60");
    await expectGoals(11, 1);
    await click("应用到每日计划");
    await page.getByText("每日计划已更新").waitFor();
    await expectGoals(11, 1);
    await snapshot("route-saved");
    const start = page.getByRole("button", {name:/开始今日行测/});
    const left = Number((await start.textContent()).match(/\d+/)[0]);
    assert(left >= 4 && left <= 6);
    await start.click();
    await page.waitForSelector("#workspace:not([inert])");
    assert.equal(await page.textContent("#title"), "今日行测计划");
    assert.equal(await page.textContent("#origin"), "全国 / 本轮 " + left + " 题");
    await fits();
    assert.deepEqual(errors, []);
    console.log("OK", width, "trial recovery, mock reload, retry, discard, conflict, score, PNG, report and plan");
  } catch (error) {
    console.error(errors, await page.textContent("#sheetStatus"), await page.textContent("#notice"));
    throw error;
  } finally {
    await context.close();
  }
}

(async () => {
  const browser = await chromium.launch({channel:"msedge", headless:true});
  try {
    for (const width of [1366, 360, 320]) await check(browser, width);
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
