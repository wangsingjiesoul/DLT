// Run only against the disposable local preview. Never creates users on a configured site.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const {randomUUID} = require('node:crypto');
const base = 'http://127.0.0.1:8037';

async function checkReceipts(page) {
  const endpoint = '**/exam/papers/*/*/answer';
  const requests = [];
  await page.route(endpoint, async route => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1) {
      await route.fetch();
      return route.abort();
    }
    if (requests.length === 2) return route.abort();
    return route.continue();
  });
  await page.click('.paper-link');
  await page.waitForSelector('#workspace:not([inert])');
  const first = await page.textContent('#stem');
  await page.click('.choice:first-child');
  await page.waitForSelector('#retry');
  await page.click('#next');
  const second = await page.textContent('#stem');
  await page.click('.choice:nth-child(2)');
  await page.waitForSelector('#retry');
  await page.click('[data-mode="saved"]');
  await page.waitForSelector('#empty');
  await page.reload();
  await page.waitForSelector('#resumePanel');
  assert.equal(await page.locator('#roundList option').count(),2);
  assert.match(await page.textContent('#roundDetail'),/第 2 题 · 选 B/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({path:'runtime/fluxexam-dev/receipts.png',fullPage:true});
  await page.route('**/exam/round/resume', route => route.abort(), {times:1});
  await page.click('#resumeRound');
  await page.waitForSelector('#notice');
  assert.equal(await page.locator('#roundList option').count(),2);
  await page.click('#resumeRound');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#stem'),second);
  assert.equal(await page.textContent('#retry'),'重试提交 B');
  assert.equal(requests.length,2);
  await page.click('#retry');
  await page.waitForSelector('#feedback');
  assert.deepEqual(requests[2],requests[1]);
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  assert.equal(await page.locator('#roundList option').count(),1);
  assert.match(await page.textContent('#roundDetail'),/第 1 题 · 选 A/);
  await page.click('#resumeRound');
  await page.waitForSelector('#feedback');
  assert.equal(await page.textContent('#stem'),first);
  assert.equal(requests.length,3);
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  assert(await page.isHidden('#resumePanel'));
  await page.unroute(endpoint);
  await page.click('#records');
  await page.waitForSelector('#historyPage:not([inert])');
  assert.equal(await page.locator('.record').count(),2);
}

async function checkRoundRecovery(page) {
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  await page.click('#draw');
  await page.fill('#amount','2');
  await page.click('#startDraw');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#count'),'0 / 2');
  const first = await page.textContent('#stem');
  const endpoint = '**/exam/papers/*/*/answer';
  const sent = [];
  page.on('request', request => {
    if (request.url().endsWith('/answer')) sent.push(request.postDataJSON());
  });
  // The server accepted this answer but its response never reached the page.
  await page.route(endpoint, async route => {
    await route.fetch();
    await route.abort();
  }, {times:1});
  await page.click('.choice:first-child');
  await page.waitForSelector('#retry');
  await page.reload();
  await page.click('#resumeRound');
  await page.waitForSelector('#feedback');
  assert.equal(await page.textContent('#stem'),first);
  assert.equal(await page.textContent('#count'),'1 / 2');
  assert.equal(sent.length,1);
  await page.click('[data-mode="wrong"]');
  await page.click('[data-mode="all"]');
  await page.waitForSelector('#workspace:not([inert])');
  assert(await page.isVisible('#feedback'));
  assert.equal(await page.textContent('#count'),'1 / 2');
  await page.click('#jumpUnanswered');
  assert.equal(await page.textContent('#position'),'第 2 题');
  // A failed send must retain both the event ID and the original elapsed time.
  await page.route(endpoint, route => route.abort(), {times:1});
  await page.click('.choice:nth-child(2)');
  await page.waitForSelector('#retry');
  await page.click('#prev');
  assert.equal(await page.textContent('#jumpPending b'),'1');
  assert.equal(await page.textContent('#jumpUnanswered b'),'0');
  assert.equal(await page.textContent('#grid .pending'),'2');
  await page.click('#jumpPending');
  assert.equal(await page.textContent('#retry'),'重试提交 B');
  await page.reload();
  await page.click('#resumeRound');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#position'),'第 2 题');
  assert.equal(await page.textContent('#retry'),'重试提交 B');
  await page.click('#retry');
  await page.waitForSelector('#feedback');
  assert.deepEqual(sent[2],sent[1]);
  await page.click('#next');
  await page.waitForSelector('#catalog:not([inert])');
  assert(await page.isHidden('#resumePanel'));
}

async function checkCorrection(page) {
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  await page.click('#draw');
  await page.fill('#amount','3');
  await page.click('#startDraw');
  await page.waitForSelector('#workspace:not([inert])');
  const mistakes = [];
  for (const correct of [false, true, false]) {
    assert(await page.isHidden('#planResult'));
    await page.keyboard.press('a');
    await page.waitForSelector('#feedback');
    const answer = await page.textContent('.choice.right b');
    // Random questions have different keys. Use the displayed feedback to set the final score.
    if ((answer === 'A') !== correct) {
      await page.click('#retry');
      await page.keyboard.press(correct ? answer : 'B');
      await page.waitForSelector('#feedback');
    }
    if (!correct) mistakes.push({stem:await page.textContent('#stem'), answer});
    if (mistakes.length < 2) await page.click('#next');
  }
  assert.match(await page.textContent('#roundScore'),/答对 1 \/ 3 题/);
  assert.equal(await page.textContent('#correctRound'),'重练本轮错题 · 2 题');
  await page.click('#jumpMistake');
  assert.equal(await page.textContent('#stem'),mistakes[0].stem);
  await page.click('#jumpMistake');
  assert.equal(await page.textContent('#stem'),mistakes[1].stem);
  await page.click('#jumpCorrect');
  assert.equal(await page.textContent('#position'),'第 2 题');
  await page.click('#correctRound');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#count'),'0 / 2');
  assert.equal(await page.textContent('#stem'),mistakes[0].stem);
  assert(await page.isHidden('#feedback'));
  await page.keyboard.press(mistakes[0].answer);
  await page.waitForSelector('#feedback:not(.miss)');
  await page.click('#next');
  await page.reload();
  await page.click('#resumeRound');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#title'),'本轮错题订正');
  assert.equal(await page.textContent('#stem'),mistakes[1].stem);
  assert.equal(await page.textContent('#count'),'1 / 2');
  await page.keyboard.press(mistakes[1].answer);
  await page.waitForSelector('#planResult');
  assert.match(await page.textContent('#roundScore'),/本轮全对/);
  assert(await page.isHidden('#correctRound'));
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  assert(await page.isHidden('#resumePanel'));
}

async function checkDailyPractice(page) {
  await page.click('#editPlan');
  await page.fill('#choiceGoal','7');
  await page.fill('#essayGoal','1');
  await page.click('#saveStudy');
  const draw = page.waitForResponse(response => response.url().includes('/exam/adaptive?'));
  await page.click('#dailyChoices');
  const rows = await (await draw).json();
  assert(rows.length >= 4);
  await page.click('.choice:first-child');
  await page.waitForSelector('#feedback');
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');
  await page.getByText('继续练习 ›', {exact:true}).waitFor();
  await page.click('#dailyChoices');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#position'),'第 2 题');
  assert.equal(await page.textContent('#count'),`1 / ${rows.length}`);
  await page.click('#back');
  await page.waitForSelector('#catalog:not([inert])');

  // A second device already answered the active question in a different round.
  const token = await page.evaluate(()=>localStorage.getItem('fluxword_token'));
  const other = await page.request.post(`${base}/flux-word/api/exam/papers/${rows[1].paper_id}/${rows[1].id}/answer`, {
    headers:{Authorization:`Bearer ${token}`}, data:{eventId:randomUUID(),choice:'B',elapsedMs:250}
  });
  assert(other.ok());
  await page.route('**/api/history/overview', route => route.fulfill({json:{draw:null}}));
  await page.route('**/api/gold/history?*', route => route.fulfill({json:{items:[]}}));
  await page.goto(base);
  await page.click('#exam-brief a[href$="#daily-choice"]');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#count'),`1 / ${rows.length - 1}`);
  assert.equal(await page.textContent('#position'),'第 2 题');
  assert.equal(await page.evaluate(()=>questions[index].id), rows[2].id);
  await page.goBack();
  await page.waitForSelector('#catalog:not([inert])');
  assert.equal(page.url(),base + '/flux-exam/');
  const planUrl = base + '/flux-word/api/exam/plan';
  const headers = {Authorization:`Bearer ${token}`};
  const plan = await (await page.request.get(planUrl,{headers})).json();
  const reduced = await page.request.put(planUrl, {
    headers, data:{...plan.settings, choiceGoal:plan.choices}
  });
  assert(reduced.ok());
  await page.click('#dailyChoices');
  await page.waitForSelector('#dailyChoices:disabled');
  assert.equal(await page.textContent('#dailyChoices small'),'已完成');
  assert(await page.isHidden('#workspace'));

  // Complete a small group, then change the target twice from a second device.
  let latest = await reduced.json();
  async function adjustGoal(goal) {
    const response = await page.request.put(planUrl, {
      headers, data:{...latest.settings, choiceGoal:goal}
    });
    assert(response.ok());
    latest = await response.json();
  }
  await adjustGoal(plan.choices + 1);
  await page.reload();
  await page.click('#dailyChoices:enabled');
  await page.waitForSelector('#workspace:not([inert])');
  await adjustGoal(plan.choices + 3);
  await page.route('**/api/exam/plan', route => route.abort(), {times:1});
  await page.click('.choice:first-child');
  await page.getByText('今日行测进度暂时无法读取').waitFor();
  assert(await page.isVisible('#feedback'));
  await page.click('#continueDaily');
  await page.getByText(/还差 2 题/).waitFor();
  const previous = await page.evaluate(()=>questions.map(q=>q.id));
  await adjustGoal(plan.choices + 2);
  await page.click('#continueDaily');
  await page.waitForSelector('#workspace:not([inert])');
  assert.equal(await page.textContent('#count'),'0 / 1');
  assert(!previous.includes(await page.evaluate(()=>questions[0].id)));
  // Losing the last acknowledgement must leave the daily entry usable for verification.
  const lastStem = await page.textContent('#stem');
  let sends = 0;
  const endpoint = '**/exam/papers/*/*/answer';
  await page.route(endpoint, async route => {
    sends++;
    await route.fetch();
    await route.abort();
  });
  await page.click('.choice:first-child');
  await page.waitForSelector('#retry');
  await page.reload();
  await page.locator('#dailyChoices:enabled').filter({hasText:'核对提交'}).waitFor();
  await page.getByRole('button',{name:'学习报告'}).click();
  await page.getByRole('button',{name:'备考路线'}).click();
  await page.locator('#sheetBody input[type=number]').fill(String(3 * latest.settings.choiceGoal));
  await page.getByRole('button',{name:'应用到每日计划'}).click();
  await page.getByRole('button',{name:'核对行测提交'}).waitFor();
  latest = await (await page.request.get(planUrl,{headers})).json();
  assert.equal(latest.choices, latest.settings.choiceGoal);
  assert.equal(latest.availableChoices, 0);

  await page.goto(base);
  const shortcut = page.locator('#exam-brief a[href$="#daily-choice"]');
  await shortcut.waitFor();
  assert.match(await shortcut.textContent(), /核对提交/);
  assert.match(await shortcut.getAttribute('aria-label'), /核对行测提交/);
  // The link is consumed on entry. Retrying a failed plan read must still open that round.
  await page.route('**/api/exam/plan', route => route.abort(), {times:1});
  await shortcut.click();
  await page.locator('#planHint').filter({hasText:'继续今日行测'}).waitFor();
  await page.click('#editPlan');
  await page.waitForSelector('#feedback');
  assert.equal(await page.textContent('#stem'),lastStem);
  assert.equal(sends,1);
  await page.unroute(endpoint);
  await page.locator('#roundProgress').filter({hasText:'已完成'}).waitFor();
  assert(await page.isHidden('#continueDaily'));
  await page.goBack();
  await page.waitForSelector('#catalog:not([inert])');
  assert(await page.isHidden('#resumePanel'));
  await page.waitForSelector('#dailyChoices:disabled');
  await page.goto(base);
  await page.locator('#exam-brief strong').waitFor();
  assert.equal(await shortcut.count(), 0);
  await page.goto(base + '/flux-exam/');

  // A manual target above the sample bank size must stop at 12 distinct questions.
  await adjustGoal(20);
  const left = 12 - latest.choices;
  assert.equal(latest.availableChoices, left);
  await page.reload();
  await page.locator('#dailyChoices').filter({hasText:`练 ${left} 题`}).click();
  await page.waitForSelector('#workspace:not([inert])');
  for (let i = 0; i < left; i++) {
    if (i) await page.click('#next');
    await page.click('.choice:first-child');
    await page.waitForSelector('#feedback');
  }
  await page.getByText('今日行测 12 / 20 题 · 暂无可练题').waitFor();
  assert(await page.isHidden('#continueDaily'));
  await page.click('#back');
  await page.locator('#dailyChoices:disabled').filter({hasText:'今日暂无可练题'}).waitFor();
  await page.goto(base);
  await page.locator('#exam-brief').filter({hasText:'行测 12 / 20'}).waitFor();
  assert.equal(await page.locator('#exam-brief a[href$="#daily-choice"]').count(),0);
}

(async () => {
  const browser = await chromium.launch({channel:'msedge', headless:true});
  const errors = [];
  const open = async (width) => {
    const p = await browser.newPage({viewport:{width,height:900}});
    p.setDefaultTimeout(6000);
    p.on('pageerror', e => errors.push(e.message));
    p.on('response', r => { if(r.status() >= 400) console.log(r.url(), r.status()); });
    await p.goto(`${base}/flux-exam/`);
    const user = 'exam-' + randomUUID().slice(0,8);
    await p.click('#toLogin');
    await p.click('#switchAuth');
    await p.fill('[name=username]',user);
    await p.fill('[name=email]', user+'@example.invalid');
    await p.fill('[name=password]',randomUUID());
    await p.click('#submit');
    await p.waitForSelector('#catalog:not([inert])', {timeout:20000});
    assert.equal(await p.locator('.subject-head').count(),6);
    assert.equal(await p.locator('#workspace').isVisible(),false);
    assert.equal(await p.locator('#stem').textContent(),'');
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
    return p;
  };
  try {
    const a = await open(1320);
    await a.screenshot({path:'runtime/fluxexam-dev/catalog.png',fullPage:true});
    await a.locator('.subject-head').filter({hasText:'资料分析'}).click();
    await a.locator('.point').filter({hasText:'同比增长率'}).click();
    await a.waitForSelector('#workspace');
    assert.equal(await a.locator('#grid button').count(),1);
    await a.goBack();
    await a.waitForSelector('#catalog:not([inert])');
    assert.equal(await a.locator('.point:visible').count(),3);
    await a.click('.paper-link');
    await a.waitForSelector('#workspace');
    assert.equal(await a.locator('#grid button').count(),12);
    await a.screenshot({path:'runtime/fluxexam-dev/desktop.png',fullPage:true});
    await a.click('#star');
    await a.waitForSelector('#star[aria-pressed=true]');
    await a.click('.choice:first-child');
    await a.waitForSelector('#feedback.miss');
    await a.reload();
    await a.waitForSelector('#catalog');
    assert.equal(await a.textContent('#wrongCount'),'1 题');
    assert.equal(await a.textContent('#savedCount'),'1 题');
    const b = await open(375);
    assert.equal(await b.textContent('#wrongCount'),'0 题');
    assert(await b.isHidden('#consolidate'));
    assert.equal(await b.textContent('#savedCount'),'0 题');
    await b.locator('.subject-head').filter({hasText:'资料分析'}).click();
    await b.screenshot({path:'runtime/fluxexam-dev/catalog-mobile.png',fullPage:true});
    await b.click('.start-all:visible');
    await b.waitForSelector('#workspace');
    assert.equal(await b.locator('#grid button').count(),3);
    await b.waitForSelector('#material');
    await b.keyboard.press('c');
    await b.waitForSelector('#feedback:not(.miss)');
    await b.screenshot({path:'runtime/fluxexam-dev/mobile.png',fullPage:true});
    await b.setViewportSize({width:320,height:640});
    assert.equal(await b.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
    await a.click('#records');
    await a.waitForSelector('#historyPage:not([inert])');
    const day = await a.inputValue('#historyDay');
    const topic = await a.textContent('.topic-filter strong');
    await a.click('.topic-filter');
    await a.waitForSelector('#historyPage:not([inert])');
    assert.equal(await a.textContent('#topicsTitle'),topic);
    assert.match(await a.textContent('#topicList'),/答错 1 次 · 涉及 1 题 · 待订正 1 题/);
    await a.click('#retryMistakes');
    await a.waitForSelector('#workspace:not([inert])');
    assert((await a.textContent('#origin')).includes(topic));
    assert.equal(await a.textContent('#count'),'0 / 1');
    await a.click('.choice:first-child');
    await a.waitForSelector('#feedback.miss');
    await a.goBack();
    await a.waitForSelector('#historyPage:not([inert])');
    assert.equal(await a.inputValue('#historyDay'),day);
    assert.equal(await a.textContent('#topicsTitle'),topic);
    assert.match(await a.textContent('#topicList'),/答错 2 次 · 涉及 1 题 · 待订正 1 题/);
    assert.equal(await a.textContent('#retryMistakes'),'重练错题 · 1 题');
    await a.click('#clearTopic');
    await a.waitForSelector('.topic-filter');
    await a.click('#historyBack');
    await a.waitForSelector('#catalog:not([inert])');
    await a.click('#reviewWrong');
    await a.waitForSelector('#workspace:not([inert])');
    await a.keyboard.press('b');
    await a.waitForSelector('#feedback:not(.miss)');
    assert.equal(await a.textContent('#wrong'),'0');
    await a.click('#back');
    await a.waitForSelector('#catalog:not([inert])');
    assert.equal(await a.textContent('#wrongCount'),'0 题');
    assert.equal(await a.textContent('#dueCount'),'明日 1 题');
    assert(await a.isDisabled('#consolidate'));
    await a.click('#records');
    await a.waitForSelector('#historyPage:not([inert])');
    assert(await a.isHidden('#retryMistakes'));
    assert.match(await a.textContent('#historyStats'), /全部订正/);
    assert.match(await a.textContent('#historyStats'), /首次答对 0 \/ 1 题 · 首次正确率 0%/);
    assert.match(await a.textContent('#historyStats'), /答对 1 \/ 3 次 · 正确率 33%/);
    assert.match(await a.textContent('#topicList'), /已全部订正/);
    await a.click('#historyBack');
    await a.waitForSelector('#catalog:not([inert])');
    await a.click('#recentActivity summary');
    await a.click('#reviewWeek');
    await a.waitForSelector('#historyPage:not([inert])');
    const start = await a.getAttribute('#recentDates th[title]', 'title');
    assert.equal(await a.textContent('#historyRange'), start+' 至 '+day);
    assert.equal(await a.getAttribute('[data-days="7"]','aria-pressed'),'true');
    assert.equal(await a.locator('.record').count(),3);
    assert((await a.textContent('.record small')).includes(day));
    await a.click('[data-days="30"]');
    await a.waitForSelector('#historyPage:not([inert])');
    assert.notEqual(await a.textContent('#historyRange'), start+' 至 '+day);
    await a.click('[data-days="1"]');
    await a.waitForSelector('#historyPage:not([inert])');
    assert(await a.isHidden('#historyRange'));
    assert.equal(await a.inputValue('#historyDay'),day);
    await a.click('#historyBack');
    await a.waitForSelector('#catalog:not([inert])');
    await a.click('#reviewSaved');
    await a.click('#star');
    await a.waitForSelector('#empty');
    const token = await a.evaluate(()=>localStorage.getItem('fluxword_token'));
    const headers = {Authorization:`Bearer ${token}`};
    const api = `${base}/flux-word/api/exam/papers`;
    assert.equal((await a.request.get(api)).status(),401);
    const [paper] = await (await a.request.get(api,{headers})).json();
    const rows = await (await a.request.get(`${api}/${paper.id}`,{headers})).json();
    assert(rows.every(r=>!('answer' in r) && !('explanation' in r)));
    const url = `${api}/${paper.id}/${rows[1].id}/answer`;
    const data = {eventId:randomUUID(),choice:'C',elapsedMs:200};
    const send = body => a.request.post(url,{headers,data:body});
    const results = await Promise.all([send(data),send(data)]);
    assert.deepEqual(results.map(r=>r.status()),[200,200]);
    assert.deepEqual(await results[0].json(),await results[1].json());
    assert.equal((await send({...data,choice:'D'})).status(),409);
    assert.equal((await send({...data,choice:'E'})).status(),400);
    await checkRoundRecovery(b);
    await checkDailyPractice(b);
    await checkCorrection(a);
    await checkReceipts(await open(320));
    await a.click('#logout');
    await a.waitForSelector('#welcome');
    assert.deepEqual(errors,[]);
    console.log('OK: three accounts, isolated receipts, persistence, concurrent retry, conflict, filtering, keyboard, desktop and mobile');
  } finally {
    await browser.close();
  }
})().catch(e=>{ console.error(e);process.exitCode=1; });
