// 离线 UI 验证：模拟账号、学习 API 与语音引擎，不连接数据库或收费服务。
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const { once } = require('node:events');
const root = path.resolve(__dirname, '../../..');
const web = path.join(root, 'modules', 'fluxword', 'web');
const morphologyFixture = {
  parts: [
    { form:'happy',surface:'happi',kind:'base',meaning_zh:'快乐的',source_name:'KyleBing/english-vocabulary（现有词基释义）',source_url:'https://github.com/KyleBing/english-vocabulary',license:'BSD-3-Clause' },
    { form:'-ness',surface:'ness',kind:'suffix',meaning_zh:'状态、性质（常将形容词变为名词）',source_name:'FluxWord 教学整理（中文说明）',source_url:'https://susoul.lddcc.cn/flux-word/',license:'CC BY-SA 3.0' },
  ], steps:[{base:'happy',affix:'-ness',result:'happiness',change_zh:'happy → happi（y → i）'}],
  note_zh:'成分含义仅供构词联想，整词释义以词典为准。',analysis_type:'derivation',source_name:'MorphyNet · Batsuren, Bella & Giunchiglia + FluxWord 教学整理',source_url:'https://github.com/kbatsuren/MorphyNet',license:'CC BY-SA 3.0',review_status:'source_based',
};
const rootFixture = {...morphologyFixture,analysis_type:'etymological',parts:[
  {...morphologyFixture.parts[1],form:'trans-',surface:'trans',kind:'prefix',meaning_zh:'跨越、转移'},
  {...morphologyFixture.parts[1],form:'port',surface:'port',kind:'root',meaning_zh:'搬运、携带（拉丁语词根）'},
],steps:[],note_zh:'这是词源助记，不代表现代英语中可自由套用的拆词规则。'};
const mime = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.woff': 'font/woff', '.woff2': 'font/woff2' };
const server = http.createServer((req, res) => {
  const name = req.url === '/flux-word/' ? 'index.html' : req.url.slice('/flux-word/'.length);
  const file = path.resolve(web, name);
  if (!file.startsWith(web + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': mime[path.extname(file)] || 'application/octet-stream' }); res.end(fs.readFileSync(file));
});
let browser;
(async () => {
  server.listen(0, '127.0.0.1'); await once(server, 'listening');
  const base = `http://127.0.0.1:${server.address().port}/flux-word/`;
  browser = await chromium.launch({ channel: 'msedge', headless: true });
  async function navigate(page,url) {
    await page.goto(url);
    if (/#\/(learning|memorize)(?:\?|$)/.test(url)) {
      await page.waitForFunction(()=>document.querySelector('.resume-card,.learning-card,.spelling-card') || [...document.querySelectorAll('.learning-empty,.practice-empty')].some(el=>!el.textContent.includes('正在准备')&&!el.textContent.includes('正在读取')));
      if (await page.locator('.resume-card').count()) await page.getByRole('button',{name:/^(开始新一轮|Start a new round)$/}).click();
    }
  }
  async function pageFor(mode = 'normal', context) {
    const page = context ? await context.newPage() : await browser.newPage({ viewport: { width: 1366, height: 950 } });
    const fixture = context || page;
    const requests = [];
    let accountPreferences = { dailyGoal: ['large','goalNear'].includes(mode) ? 10 : 30, accent: 'en-US', rate: 0.9, locale: 'zh', avatarIndex: 0, customAvatar: '', activeBookId: null, version: ['large','goalNear'].includes(mode) ? 1 : 0 };
    if(mode==='cloud') accountPreferences={...accountPreferences,dailyGoal:10,activeBookId:2,version:1};
    const subscribedBooks = new Set(mode === 'scope' ? [1,2] : [2]);
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    const catalog = mode === 'guest' ? [] : mode === 'morphology' ? [{word:'happiness',meaning:'幸福',morphology:morphologyFixture,book_ids:[1,2]},{word:'transport',meaning:'运输',morphology:rootFixture,book_ids:[1,2]},{word:'ruler',meaning:'尺',morphology:{...morphologyFixture,parts:[{...morphologyFixture.parts[0],form:'rule',surface:'rul',meaning_zh:'统治、管理'},{...morphologyFixture.parts[1],form:'-er',surface:'er',meaning_zh:'做某事的人或物'}]},book_ids:[1,2]}] : ['large','goalNear'].includes(mode) ? Array.from({length:mode==='goalNear'?12:3743},(_,i)=>({word:`word-${String(i).padStart(4,'0')}`,meaning:`单词 ${i}`,book_ids:[1]})) : [
      {word:'apple',meaning:'苹果',phonetic:'/apple/',example:'I eat an apple every day.',example_translation:'我每天吃一个苹果。',example_source:'Tatoeba #1 · writer · CC BY 2.0 FR',example_translation_source:'Tatoeba #2 · translator · CC BY 2.0 FR',book_ids:[1,2]},
      {word:'banana',meaning:'香蕉',book_ids:[1]},
      ...(mode==='scope'?[{word:'orange',meaning:'橙子',book_ids:[2]}]:[]),
    ];
    const cloud = new Map(),practiceCloud=new Map();
    const currentSkills=()=>{const result=new Map();if(mode==='goalNear')result.set('word-0000:meaning',{word:'word-0000',kind:'meaning',interval:1,repetitions:1,next_review_time:Date.now()+86400000,updated_at_ms:1});for(const event of [...practiceCloud.values()].sort((a,b)=>a.occurred_at_ms-b.occurred_at_ms||a.event_id.localeCompare(b.event_id))){const key=event.word+':'+event.kind,previous=result.get(key),repetitions=event.correct?(previous?.repetitions||0)+1:0,interval=event.correct?(repetitions===1?1:repetitions===2?6:Math.min(36500,Math.round((previous?.interval||1)*2.5))):1;result.set(key,{word:event.word,kind:event.kind,interval,repetitions,next_review_time:event.occurred_at_ms+(event.correct?interval*86400000:600000),updated_at_ms:event.occurred_at_ms});}return [...result.values()];};
    const skillDue=(word,kind)=>!(currentSkills().find(s=>s.word===word&&s.kind===kind)?.next_review_time>Date.now());

    if(mode==='goalNear') cloud.set('word-0000',{word:'word-0000',meaning:'单词 0',interval:1,ease_factor:2.5,repetitions:1,next_review_time:Date.now()+86400000,updated_at_ms:Date.now()});
    await fixture.route('**/*', async route => {
      const url = route.request().url();
      if (!url.startsWith(base)) return route.abort();
      if (!url.includes('/api/')) return route.continue();
      requests.push({ url, method: route.request().method(),body:route.request().method()==='POST'?route.request().postDataJSON():undefined });
      if (url.endsWith('/account/preferences')) {
        if(mode==='cloud'&&route.request().method()==='GET') await new Promise(resolve=>setTimeout(resolve,100));
        if (route.request().method() === 'PUT') accountPreferences = { ...route.request().postDataJSON(), version: accountPreferences.version + 1 };
        return route.fulfill({ json: accountPreferences });
      }
      if (url.endsWith('/auth/login')) {
        const { username } = route.request().postDataJSON();
        return username === 'bad' ? route.fulfill({ status: 401, json: {} }) : route.fulfill({ json: { token: 'offline-auth-fixture', user: { id: 999, username, email: 'test@example.test' } } });
      }
      if (url.endsWith('/auth/register')) return route.fulfill({ status: route.request().postDataJSON().username === 'taken' ? 409 : 200, json: {} });
      if (url.includes('/learning/sync')) {
        const incoming=route.request().postDataJSON() || [];
        for(const entry of incoming) cloud.set(entry.word,entry);
        return route.fulfill({json:incoming.map(entry=>({...entry,...catalog.find(w=>w.word===entry.word)}))});
      }
      if(url.endsWith('/learning/practice-events')) {
        const events=route.request().postDataJSON();for(const event of events) if(!practiceCloud.has(event.event_id)) practiceCloud.set(event.event_id,event);
        return route.fulfill({json:{acknowledged:events.map(event=>event.event_id),skills:currentSkills().filter(s=>events.some(e=>e.word===s.word))}});
      }
      if(url.endsWith('/learning/skill-progress'))return route.fulfill({json:currentSkills().filter(s=>route.request().postDataJSON().words.includes(s.word))});
      const currentDifficulties=()=>{const latest=new Map();for(const event of [...practiceCloud.values()].sort((a,b)=>a.occurred_at_ms-b.occurred_at_ms||a.event_id.localeCompare(b.event_id))) latest.set(event.word+':'+event.kind,event);return [...latest.values()].filter(event=>!event.correct);};
      if(url.endsWith('/learning/difficulties')) return route.fulfill({json:currentDifficulties()});
      if(new URL(url).pathname.endsWith('/learning/word')) {
        const word=new URL(url).searchParams.get('word'),entry=catalog.find(item=>item.word===word);
        return entry?route.fulfill({json:entry}):route.fulfill({status:404,json:{}});
      }
      if (url.endsWith('/learning/round')) {
        const {bookId,limit,scope,exclude=[],mode:reviewMode,focusWord}=route.request().postDataJSON();
        if(mode==='cloud') await new Promise(resolve=>setTimeout(resolve,bookId?50:600));
        const eligible=catalog.filter(w=>(!bookId||w.book_ids.includes(bookId))&&!exclude.includes(w.word)&&(scope==='mistakes'?currentDifficulties().some(d=>d.word===w.word&&d.kind===(reviewMode==='spelling'?'spelling':'meaning')):scope==='all'||skillDue(w.word,reviewMode==='spelling'?'spelling':'meaning')));
        if(focusWord){const index=eligible.findIndex(w=>w.word===focusWord);if(index<0)return route.fulfill({status:404,json:{}});eligible.unshift(...eligible.splice(index,1));}
        return route.fulfill({json:eligible.slice(0,limit).map(w=>({interval:1,ease_factor:2.5,repetitions:0,next_review_time:0,updated_at_ms:0,...cloud.get(w.word),...w,skills:currentSkills().filter(s=>s.word===w.word),...(reviewMode==='choice'?{choice_options:mode==='insufficient'?[{word:w.word,meaning:w.meaning}]:[{word:w.word,meaning:w.meaning},{word:'fixture-sea',meaning:'海洋'},{word:'fixture-cloud',meaning:'云朵'},{word:'fixture-hill',meaning:'山丘'}]}:{})}))});
      }
      if (url.includes('/learning/summary')) {
        const learned=[...cloud.values()].filter(p=>p.repetitions>0).length;
        return route.fulfill({json:{total:catalog.length,learned,initial:catalog.length-learned,familiar:learned,consolidated:0,due:catalog.length-[...cloud.values()].filter(p=>p.next_review_time>Date.now()).length,today:[...cloud.values()].filter(p=>p.updated_at_ms>0&&p.next_review_time>0).length,tomorrow:0,meaning_due:catalog.filter(w=>skillDue(w.word,'meaning')).length,spelling_due:catalog.filter(w=>skillDue(w.word,'spelling')).length}});
      }
      if (url.includes('/learning/words')) {
        const parameters=new URL(url).searchParams;const q=parameters.get('q')||'',p=Number(parameters.get('page')||1),size=Number(parameters.get('pageSize')||50);
        const filtered=catalog.filter(w=>`${w.word} ${w.meaning}`.includes(q));
        return route.fulfill({json:{total:filtered.length,items:filtered.slice((p-1)*size,p*size)}});
      }
      if(url.endsWith('/speech/capabilities'))return route.fulfill({json:{cloud:false,browser:true}});
      if(new URL(url).pathname.endsWith('/learning/word-notes'))return route.fulfill({json:{meaning:null,phonetic:null,example:null,example_translation:null,favorite:false,removed:false,version:0}});
      if(new URL(url).pathname.endsWith('/learning/statistics'))return route.fulfill({json:{totals:[],timeline:[],weaknesses:[]}});
      if(new URL(url).pathname.endsWith('/learning/feedback'))return route.fulfill({json:[]});
      if (url.endsWith('/books')) return route.fulfill({ json: [
        { id: 1, code: 'high-school', title: '高中', word_count: mode==='scope'?2:3743,meaning_due_count:catalog.filter(w=>w.book_ids.includes(1)&&skillDue(w.word,'meaning')).length,spelling_due_count:catalog.filter(w=>w.book_ids.includes(1)&&skillDue(w.word,'spelling')).length,due_count:catalog.filter(w=>w.book_ids.includes(1)&&!(cloud.get(w.word)?.next_review_time>Date.now())).length,learned_count:catalog.filter(w=>w.book_ids.includes(1)&&cloud.get(w.word)?.repetitions>0).length, subscribed: subscribedBooks.has(1) },
        { id: 2, code: 'cet4', title: '大学英语四级', word_count: mode==='scope'?2:4544,meaning_due_count:catalog.filter(w=>w.book_ids.includes(2)&&skillDue(w.word,'meaning')).length,spelling_due_count:catalog.filter(w=>w.book_ids.includes(2)&&skillDue(w.word,'spelling')).length,due_count:catalog.filter(w=>w.book_ids.includes(2)&&!(cloud.get(w.word)?.next_review_time>Date.now())).length,learned_count:catalog.filter(w=>w.book_ids.includes(2)&&cloud.get(w.word)?.repetitions>0).length, subscribed: true },
        { id: 3, code: 'cet6', title: '大学英语六级', word_count: 3991, subscribed: false },
        { id: 4, code: 'postgraduate', title: '考研英语', word_count: 5047, subscribed: false },
      ] });
      if (/\/books\/1\/words\/\d+$/.test(url)) {
        const id=Number(url.split('/').pop()); return route.fulfill({json:{id,word:id===1?'apple':'banana',meaning:id===1?'苹果':'香蕉',example:id===1?'I eat an apple.':null,example_translation:id===1?'我吃一个苹果。':null,morphology:null}});
      }
      if (/\/books\/2\/words\/\d+$/.test(url)) {
        const id=Number(url.split('/').pop());return route.fulfill({json:id===220?{id,word:'happiness',meaning:'n. 快乐，幸福',phonetic:'/ˈhæpinəs/',example:'Reading brings me happiness.',example_translation:'阅读带给我快乐。',example_source:'Tatoeba #123 · CC0',morphology:morphologyFixture,previous_word:{id:219,word:'preview-19',meaning:'预览词条 19'},next_word:{id:221,word:'preview-21',meaning:'最后一个预览词条'}}:{id,word:`preview-${id-200}`,meaning:'预览词条释义',example:null,morphology:null,previous_word:id===221?{id:220,word:'happiness',meaning:'n. 快乐，幸福'}:null,next_word:id===219?{id:220,word:'happiness',meaning:'n. 快乐，幸福'}:null}});
      }
      if (url.includes('/books/1/words')) return route.fulfill({ json: { total: 2, items: [{ id:1,word: 'apple', meaning: '苹果' }, { id:2,word: 'banana', meaning: '香蕉' }] } });
      if (url.includes('/books/2/words')) {
        const pageNumber = Number(new URL(url).searchParams.get('page') || 1);
        return route.fulfill({ json: { total: 21, items: pageNumber === 1 ? Array.from({ length: 20 }, (_, i) => ({ id:201+i,word: i===19?'happiness':`preview-${i + 1}`, meaning: i===19?'n. 快乐，幸福':`预览词条 ${i + 1}` })) : [{ id:221,word: 'preview-21', meaning: '最后一个预览词条' }] } });
      }
      if (url.includes('/subscribe')) { subscribedBooks.add(Number(url.match(/books\/(\d+)/)[1])); return route.fulfill({ json: { active: true } }); }
      return route.fulfill({ json: {} });
    });
    await fixture.addInitScript(({ mode }) => {
      const sharedCache = mode === 'multiTab' && localStorage.getItem('fluxword_learning::./api::999');
      if (!sessionStorage.getItem('fixture-seeded') && mode !== 'guest' && !sharedCache) {
      localStorage.setItem('fluxword_token', 'offline-speech-fixture');
      localStorage.setItem('fluxword_user', JSON.stringify({ id: 999, username: '朗读测试' }));
      localStorage.setItem('fluxword_learning::./api::999', JSON.stringify({ words: [
        { id: 1, word: 'apple', meaning: '苹果', example: 'I eat an apple.' },
        { id: 2, word: 'banana', meaning: '香蕉' },
      ], progress: [] }));
      if (mode === 'scope') localStorage.setItem('fluxword_learning::./api::999', JSON.stringify({ words: [
        { id: 1, word: 'apple', meaning: '苹果', phonetic: '/apple/', example: 'I eat an apple every day.', book_ids: [1,2] },
        { id: 2, word: 'banana', meaning: '香蕉', book_ids: [1] },
        { id: 3, word: 'orange', meaning: '橙子', book_ids: [2] },
      ], progress: [] }));
      if (['large','goalNear'].includes(mode)) localStorage.setItem('fluxword_learning::./api::999',JSON.stringify({words:[],progress:[]}));
      }
      sessionStorage.setItem('fixture-seeded', 'true');
      window.__speech = { spoken: [], cancelled: 0 };
      class Utterance { constructor(text) { this.text = text; } }
      Object.defineProperty(window, 'SpeechSynthesisUtterance', { configurable: true, value: Utterance });
      Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: mode === 'unsupported' ? undefined : {
        getVoices: () => mode === 'noEnglish' ? [{ lang: 'zh-CN' }] : [{ lang: 'en-US' }, { lang: 'en-GB' }],
        addEventListener() {}, removeEventListener() {},
        speak(value) { window.__speech.spoken.push(value); },
        cancel() { window.__speech.cancelled++; },
      } });
    }, { mode });
    return { page, errors, requests, practiceCloud };
  }
  async function answerCurrent(page) {
    if (await page.locator('.choice-result').count()) return;
    const word = await page.locator('.learning-word h2').innerText();
    const meaning = ({apple:'苹果',banana:'香蕉',orange:'橙子',happiness:'幸福',transport:'运输',ruler:'尺'})[word] || `单词 ${Number(word.replace('word-',''))}`;
    await page.locator('.choice-option').filter({has:page.getByText(meaning,{exact:true})}).click();
  }
  async function advanceChoice(page) {
    await page.locator('.choice-next-row .learning-primary:disabled').waitFor({state:'hidden'});
    await answerCurrent(page);
    await page.getByRole('button',{name:/^(下一词|完成本轮)/}).click();
  }
  async function checkMultiTabPractice(lateAcknowledgement = false) {
    const context = await browser.newContext({ viewport: { width: 1366, height: 950 } });
    let releaseAcknowledgement;
    const acknowledgement = new Promise(resolve => { releaseAcknowledgement = resolve; });
    try {
      const fixture = await pageFor('multiTab', context);
      const choice = fixture.page;
      const spelling = await context.newPage();
      spelling.on('pageerror', error => fixture.errors.push(error.message));
      const practiceEndpoint = '**/api/learning/practice-events';
      let heldFirstRequest = false;
      await context.route(practiceEndpoint, async route => {
        if (lateAcknowledgement && !heldFirstRequest) {
          heldFirstRequest = true;
          await acknowledgement;
          await route.fallback();
        } else {
          await route.fulfill({ status: 503, json: {} });
        }
      });

      await navigate(choice, base + '#/learning');
      await navigate(spelling, base + '#/memorize');
      const answer = spelling.getByLabel('输入对应的英文单词', { exact: true });
      await answer.waitFor();

      function waitForOfflineEvent(page, kind) {
        return page.waitForResponse(response => response.url().endsWith('/learning/practice-events') &&
          response.status() === 503 && response.request().postDataJSON().some(event => event.kind === kind))
          .then(response => response.request().postDataJSON().find(event => event.kind === kind));
      }
      const first = lateAcknowledgement
        ? choice.waitForRequest(request => request.url().endsWith('/learning/practice-events'))
          .then(request => request.postDataJSON().find(event => event.kind === 'meaning'))
        : waitForOfflineEvent(choice, 'meaning');
      await advanceChoice(choice);
      const firstEvent = await first;
      const second = waitForOfflineEvent(spelling, 'spelling');
      await answer.fill('apxle');
      await answer.press('Enter');
      const secondEvent = await second;
      assert.notEqual(firstEvent.event_id, secondEvent.event_id);

      if (lateAcknowledgement) {
        assert.equal(fixture.practiceCloud.size, 0);
        await navigate(choice, base + '#/settings');
        const accepted = choice.waitForResponse(response => response.url().endsWith('/learning/practice-events') &&
          response.ok() && response.request().postDataJSON().some(event => event.event_id === firstEvent.event_id));
        releaseAcknowledgement();
        await accepted;
        await choice.getByRole('button', { name: '立即同步', exact: true }).waitFor();
        assert.deepEqual([...fixture.practiceCloud.keys()], [firstEvent.event_id]);
      }

      await Promise.all([choice.close(), spelling.close()]);
      assert.equal(fixture.practiceCloud.size, lateAcknowledgement ? 1 : 0);
      await context.unroute(practiceEndpoint);
      const restored = await context.newPage();
      restored.on('pageerror', error => fixture.errors.push(error.message));
      await navigate(restored, base + '#/settings');
      const synced = restored.locator('.sync-state').getByText('已同步', { exact: true });
      await synced.waitFor();
      const expected = [firstEvent.event_id, secondEvent.event_id].sort();
      assert.deepEqual([...fixture.practiceCloud.keys()].sort(), expected);
      assert.deepEqual(fixture.practiceCloud.get(firstEvent.event_id), firstEvent);
      assert.deepEqual(fixture.practiceCloud.get(secondEvent.event_id), secondEvent);

      const uploaded = () => fixture.requests
        .filter(request => request.url.endsWith('/learning/practice-events'))
        .flatMap(request => request.body.map(event => event.event_id));
      assert.deepEqual(uploaded().sort(), expected);
      await restored.reload();
      await synced.waitFor();
      assert.deepEqual(uploaded().sort(), expected);
      assert.deepEqual(fixture.errors, []);
    } finally {
      releaseAcknowledgement();
      await context.close();
    }
  }
  async function checkMultiTabRoundDrafts() {
    const context = await browser.newContext({ viewport: { width: 1366, height: 950 } });
    try {
      const {page: first, errors} = await pageFor('multiTab', context);
      const second = await context.newPage();
      second.on('pageerror', error => errors.push(error.message));
      const answer = page => page.getByRole('textbox', { name: '输入对应的英文单词', exact: true });
      const heading = (page, text) => page.getByRole('heading', { name: text, exact: true });
      const resume = page => page.getByRole('button', { name: /^继续上次/ });
      const progress = page => page.getByRole('progressbar', { name: '本轮背词进度', exact: true });
      await navigate(first, base + '#/memorize');
      await navigate(second, base + '#/memorize');
      await Promise.all([heading(first, '苹果').waitFor(), heading(second, '苹果').waitFor()]);

      await answer(first).fill('apple');
      await answer(first).press('Enter');
      await first.getByRole('button', { name: /^下一个单词/ }).click();
      await heading(first, '香蕉').waitFor();
      await answer(first).fill('ban');
      await answer(second).fill('ap');

      await first.reload();
      await resume(first).click();
      await heading(first, '香蕉').waitFor();
      assert.equal(await answer(first).inputValue(), 'ban');
      assert.equal(await progress(first).getAttribute('aria-valuenow'), '1');
      await second.reload();
      await resume(second).click();
      await heading(second, '苹果').waitFor();
      assert.equal(await answer(second).inputValue(), 'ap');
      assert.equal(await progress(second).getAttribute('aria-valuenow'), '0');

      await second.reload();
      await second.getByRole('button', { name: '开始新一轮', exact: true }).click();
      await answer(second).waitFor();
      assert.equal(await answer(second).inputValue(), '');
      await first.reload();
      await resume(first).click();
      await heading(first, '香蕉').waitFor();
      assert.equal(await answer(first).inputValue(), 'ban');
      assert.equal(await progress(first).getAttribute('aria-valuenow'), '1');
      assert.deepEqual(errors, []);
    } finally {
      await context.close();
    }
  }
  fs.mkdirSync(path.join(root, 'runtime', 'speech-qa'), { recursive: true });
  if (process.env.FLUXWORD_ROUND_TABS_ONLY) {
    await checkMultiTabRoundDrafts();
    console.log('FluxWord same-mode tabs restore independent spelling drafts after reload and restart.');
    return;
  }
  if (process.env.FLUXWORD_MULTITAB_ONLY) {
    await checkMultiTabPractice();
    await checkMultiTabPractice(true);
    console.log('FluxWord multi-tab offline practice, delayed acknowledgement, and reconnect passed.');
    return;
  }
  if(process.env.FLUXWORD_LARGE_ONLY){
    const test=await pageFor('large'),p=test.page;
    await navigate(p,base+'#/library');await p.getByRole('button',{name:'加入学习 · 高中',exact:true}).click();await p.getByRole('heading',{name:'word-0000',exact:true}).waitFor();
    for(let i=0;i<10;i++)await advanceChoice(p);
    await p.getByRole('button',{name:/继续加练/}).click();
    try{await p.getByRole('heading',{name:'word-0010',exact:true}).waitFor({timeout:5000});}catch(e){console.log(await p.locator('.learning-page').innerText());console.log(JSON.stringify(test.requests.filter(r=>r.url.endsWith('/learning/round')).slice(-2)));console.log(await p.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).skills));throw e;}
    console.log('Large round passed');await p.close();return;
  }
  if(!process.env.FLUXWORD_REVIEW_ONLY){
  await checkMultiTabPractice();
  await checkMultiTabPractice(true);
  await checkMultiTabRoundDrafts();
  const eggs = await pageFor('guest');
  await navigate(eggs.page,base+'#/login');
  await eggs.page.getByLabel('用户名',{exact:true}).waitFor();
  await eggs.page.clock.install();
  await eggs.page.clock.pauseAt(new Date(Date.now()+60000));
  await eggs.page.mouse.click(4,4);
  assert.equal(await eggs.page.locator('.click-egg').count(),1);
  assert.equal(await eggs.page.locator('.egg-word').innerText() !== '',true);
  assert.equal(await eggs.page.locator('.egg-meaning').innerText() !== '',true);
  await eggs.page.locator('.click-egg').evaluate(el=>el.getAnimations().forEach(a=>{a.pause();a.currentTime=900;}));
  const eggRect=await eggs.page.locator('.click-egg').boundingBox();
  assert(eggRect.x>=0 && eggRect.y>=0);
  assert.equal(await eggs.page.locator('.global-click-eggs-container').getAttribute('aria-hidden'),'true');
  assert.equal(await eggs.page.locator('.global-click-eggs-container').evaluate(el=>getComputedStyle(el).pointerEvents),'none');
  await eggs.page.screenshot({path:path.join(root,'runtime/speech-qa/click-word-eggs-login.png'),fullPage:true});
  await eggs.page.mouse.click(4,4); assert.equal(await eggs.page.locator('.click-egg').count(),1);
  await eggs.page.clock.runFor(500); await eggs.page.mouse.click(4,4);
  assert.equal(await eggs.page.locator('.click-egg').count(),2);
  await eggs.page.clock.runFor(3100); assert.equal(await eggs.page.locator('.click-egg').count(),0);
  await eggs.page.getByLabel('用户名',{exact:true}).click();
  await eggs.page.getByLabel('密码',{exact:true}).click();
  await eggs.page.getByRole('button',{name:'显示密码',exact:true}).click();
  assert.equal(await eggs.page.locator('.click-egg').count(),0);
  await eggs.page.mouse.click(4,4); assert.equal(await eggs.page.locator('.click-egg').count(),1);
  await eggs.page.getByRole('link',{name:'创建账号',exact:true}).click();
  await eggs.page.getByLabel('确认密码',{exact:true}).waitFor();
  assert.equal(await eggs.page.locator('.click-egg').count(),0);
  await eggs.page.emulateMedia({reducedMotion:'reduce'}); await eggs.page.setViewportSize({width:320,height:780});
  for(const x of [2,318]) {
    await eggs.page.clock.runFor(500); await eggs.page.mouse.click(x,2);
    const last=eggs.page.locator('.click-egg').last(); await last.waitFor();
    assert.equal(await last.evaluate(el=>getComputedStyle(el).animationName),'none');
    assert.equal(await last.evaluate(el=>getComputedStyle(el).opacity),'1');
    const bounds=await last.boundingBox();assert(bounds.x>=0 && bounds.x+bounds.width<=320 && bounds.y>=0);
  }
  assert.equal(await eggs.page.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await eggs.page.screenshot({path:path.join(root,'runtime/speech-qa/click-word-eggs-mobile.png'),fullPage:true});
  await eggs.page.clock.runFor(3100); assert.equal(await eggs.page.locator('.click-egg').count(),0);
  assert.deepEqual(eggs.errors,[]); await eggs.page.close();
  const spelling = await pageFor();
  await navigate(spelling.page,base + '#/learning');
  await spelling.page.getByRole('heading', { name: 'apple', exact: true }).waitFor();
  await spelling.page.locator('.learning-heading h1').click();
  assert.equal(await spelling.page.locator('.click-egg').count(),1);
  const reviewWrites=()=>spelling.requests.filter(r=>r.url.includes('/learning/sync') && r.body?.length).length;
  const beforeSpelling=reviewWrites();
  await spelling.page.keyboard.press('Alt+s');
  const liveInput=spelling.page.getByLabel('输入当前单词',{exact:true});
  await liveInput.waitFor(); await liveInput.evaluate(el=>{if(document.activeElement!==el) throw new Error('Spelling input did not receive focus');});
  assert.equal(await spelling.page.getByRole('heading',{name:'apple',exact:true}).count(),0);
  assert.equal(await spelling.page.locator('.choice-options,.morpheme-legend,.example-sentence').count(),0);
  await liveInput.fill('apxle');
  assert.equal(await spelling.page.locator('.incorrect-tail').innerText(),'xle');
  assert.equal(await liveInput.getAttribute('aria-invalid'),'true');
  await spelling.page.getByText('第 3 个字符不匹配，请从红色位置修改。',{exact:true}).waitFor();
  await spelling.page.locator('.learning-card').screenshot({path:path.join(root,'runtime/speech-qa/current-word-spelling-error.png')});
  await liveInput.fill('app');
  assert.equal(await liveInput.getAttribute('aria-invalid'),'false');
  await spelling.page.getByText('目前都正确，还差 2 个字符。',{exact:true}).waitFor();
  await liveInput.fill('apples'); assert.equal(await spelling.page.locator('.incorrect-tail').innerText(),'s');
  await liveInput.fill('Apple');
  await spelling.page.getByText('拼对了！按 Enter 返回复习。',{exact:true}).waitFor();
  await liveInput.press('Enter');
  assert.equal(reviewWrites(),beforeSpelling);
  await spelling.page.getByRole('heading',{name:'apple',exact:true}).waitFor();
  assert.equal(await spelling.page.locator('.choice-result').count(),0);
  await navigate(spelling.page,base+'#/settings');
  await spelling.page.getByLabel('当前词拼写快捷键',{exact:true}).selectOption('F2');
  await spelling.page.getByText('账号设置已同步',{exact:true}).waitFor();
  await spelling.page.reload();
  assert.equal(await spelling.page.getByLabel('当前词拼写快捷键',{exact:true}).inputValue(),'F2');
  await navigate(spelling.page,base+'#/learning');
  await spelling.page.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await spelling.page.keyboard.press('Alt+s');
  assert.equal(await liveInput.count(),0);
  await spelling.page.keyboard.press('F2'); await liveInput.waitFor();
  await liveInput.fill('app');
  await liveInput.dispatchEvent('compositionstart');
  await liveInput.fill('app中');
  await spelling.page.getByText('正在输入…',{exact:true}).waitFor();
  assert.equal(await spelling.page.locator('.incorrect-tail').count(),0);
  assert.equal(await spelling.page.locator('.live-input.has-error').count(),0);
  await liveInput.dispatchEvent('compositionend');
  await spelling.page.getByText('第 4 个字符不匹配，请从红色位置修改。',{exact:true}).waitFor();
  await liveInput.press('Escape');
  await spelling.page.getByRole('button',{name:'拼写当前词 F2'}).evaluate(el=>{if(document.activeElement!==el) throw new Error('Spelling trigger did not regain focus');});
  await spelling.page.keyboard.press('F2'); await liveInput.waitFor(); assert.equal(await liveInput.inputValue(),'');
  await liveInput.fill('a'.repeat(200));
  await liveInput.evaluate(el=>{el.scrollLeft=el.scrollWidth;el.dispatchEvent(new Event('scroll'));});
  assert.equal(await spelling.page.locator('.input-mirror>div').evaluate(el=>el.style.transform.includes('translateX(-')),true);
  await spelling.page.setViewportSize({width:320,height:780}); await liveInput.fill('apxle');
  assert.equal(await spelling.page.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await spelling.page.screenshot({path:path.join(root,'runtime/speech-qa/current-word-spelling-mobile.png'),fullPage:true});
  await liveInput.press('Escape');
  await navigate(spelling.page,base+'#/settings');
  await spelling.page.getByLabel('当前词拼写快捷键',{exact:true}).selectOption('Shift+Enter');
  await spelling.page.getByText('账号设置已同步',{exact:true}).waitFor();
  await navigate(spelling.page,base+'#/learning');
  await spelling.page.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await spelling.page.keyboard.press('Shift+Enter'); await liveInput.waitFor(); await liveInput.press('Escape');
  await navigate(spelling.page,base+'#/settings');
  await spelling.page.getByLabel('当前词拼写快捷键',{exact:true}).selectOption('');
  await spelling.page.getByText('账号设置已同步',{exact:true}).waitFor();
  await navigate(spelling.page,base+'#/learning');
  await spelling.page.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await spelling.page.keyboard.press('F2'); await spelling.page.keyboard.press('Alt+s'); await spelling.page.keyboard.press('Shift+Enter');
  assert.equal(await liveInput.count(),0);
  await spelling.page.getByRole('button',{name:'拼写当前词',exact:true}).click(); await liveInput.waitFor(); await liveInput.press('Escape');
  await advanceChoice(spelling.page);
  await spelling.page.getByRole('heading',{name:'banana',exact:true}).waitFor();
  await spelling.page.getByRole('button',{name:'拼写当前词',exact:true}).click();
  await liveInput.fill('banana'); await spelling.page.getByText('拼对了！按 Enter 返回复习。',{exact:true}).waitFor();
  assert.equal(reviewWrites(),beforeSpelling+1);
  assert.deepEqual(spelling.errors,[]); await spelling.page.close();
  // Custom open/close may share Space or a chord; history navigation never grades twice.
  const shortcutCase=await pageFor(),sc=shortcutCase.page;
  await navigate(sc,base+'#/settings');
  await sc.getByLabel('当前词拼写快捷键',{exact:true}).selectOption('Space');
  await sc.getByLabel('关闭拼写快捷键',{exact:true}).selectOption('Space');
  await sc.getByText('账号设置已同步',{exact:true}).waitFor();
  await sc.reload();assert.equal(await sc.getByLabel('关闭拼写快捷键',{exact:true}).inputValue(),'Space');
  await navigate(sc,base+'#/learning');await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();
  const shortcutInput=sc.getByLabel('输入当前单词',{exact:true});
  await sc.keyboard.press('Space');await shortcutInput.waitFor();await shortcutInput.fill('app');await shortcutInput.press('Space');
  await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();assert.equal(await shortcutInput.count(),0);
  await sc.keyboard.press('Space');await shortcutInput.waitFor();
  await shortcutInput.dispatchEvent('keydown',{key:' ',repeat:true});assert.equal(await shortcutInput.count(),1);
  await shortcutInput.dispatchEvent('compositionstart');await shortcutInput.dispatchEvent('keydown',{key:' ',isComposing:true});assert.equal(await shortcutInput.count(),1);
  await shortcutInput.dispatchEvent('compositionend');await shortcutInput.press('Escape');
  await navigate(sc,base+'#/settings');
  for(const label of ['当前词拼写快捷键','关闭拼写快捷键']){
    await sc.getByLabel(label,{exact:true}).selectOption('custom');
    await sc.getByRole('button',{name:'录入'+label,exact:true}).press('Control+Alt+q');
  }
  for(const [label,key] of [['上一词快捷键','Control+Alt+p'],['下一词快捷键','Control+Alt+n']]){
    await sc.getByLabel(label,{exact:true}).selectOption('custom');await sc.getByRole('button',{name:'录入'+label,exact:true}).press(key);
  }
  await sc.getByText('账号设置已同步',{exact:true}).waitFor();
  await sc.reload();
  assert.equal(await sc.getByLabel('当前词拼写快捷键',{exact:true}).inputValue(),'custom');
  await sc.getByRole('button',{name:'录入关闭拼写快捷键',exact:true}).getByText('Ctrl + Alt + Q',{exact:true}).waitFor();
  await sc.setViewportSize({width:320,height:780});
  assert.equal(await sc.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await sc.getByLabel('当前词拼写快捷键',{exact:true}).evaluate(el=>el.closest('.shortcut-row').scrollIntoView({block:'start'}));
  await sc.screenshot({path:path.join(root,'runtime/speech-qa/custom-shortcuts-mobile.png'),fullPage:true});
  await sc.setViewportSize({width:1366,height:950});await navigate(sc,base+'#/learning');
  await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();await sc.keyboard.press('Control+Alt+q');await shortcutInput.waitFor();
  await shortcutInput.fill('app');await shortcutInput.press('Control+Alt+q');await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();
  const progressSnapshot=()=>sc.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).progress.map(({sync_status,...entry})=>entry));
  await answerCurrent(sc);await sc.keyboard.press('ArrowRight');await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await sc.keyboard.press('Control+Alt+n');await sc.getByRole('heading',{name:'banana',exact:true}).waitFor();
  const gradedProgress=await progressSnapshot();await sc.keyboard.press('Control+Alt+p');await sc.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await sc.getByText('正在回看 · 已保存答案，不重复计入进度。',{exact:true}).waitFor();
  assert.equal(await sc.locator('.choice-option.is-correct').count(),1);
  await sc.keyboard.press('Control+Alt+n');await sc.getByRole('heading',{name:'banana',exact:true}).waitFor();
  await sc.keyboard.press('Control+Alt+n');await sc.getByRole('heading',{name:'banana',exact:true}).waitFor();assert.deepEqual(await progressSnapshot(),gradedProgress);
  await answerCurrent(sc);await sc.keyboard.press('Control+Alt+n');await sc.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();
  const completedProgress=await progressSnapshot();await sc.keyboard.press('Control+Alt+p');await sc.getByRole('heading',{name:'banana',exact:true}).waitFor();
  await sc.keyboard.press('Control+Alt+n');await sc.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();assert.deepEqual(await progressSnapshot(),completedProgress);
  assert.deepEqual(shortcutCase.errors,[]);await sc.close();
  const posCase=await pageFor(),pc=posCase.page;
  await pc.route('**/api/learning/round',route=>route.fulfill({json:[{word:'abroad',meaning:'adv. 在国外；到国外',book_ids:[1],interval:1,ease_factor:2.5,repetitions:0,next_review_time:0,updated_at_ms:0,choice_options:[{word:'abroad',meaning:'adv. 在国外'},{word:'awake',meaning:'adj. 清醒的'},{word:'wildlife',meaning:'n. 野生动植物'},{word:'dazzle',meaning:'v. 使目眩'}]}]}));
  await navigate(pc,base+'#/learning');await pc.getByRole('heading',{name:'abroad',exact:true}).waitFor();
  assert.deepEqual((await pc.locator('.choice-label').allTextContents()).sort(),['adv. 在国外','adj. 清醒的','n. 野生动植物','v. 使目眩'].sort());
  await pc.locator('.learning-card').screenshot({path:path.join(root,'runtime/speech-qa/choice-part-of-speech.png')});
  await pc.clock.install();await pc.getByRole('button',{name:'朗读单词',exact:true}).click();await pc.clock.runFor(12050);
  await pc.getByText('语音引擎没有响应，请重试；仍无声音请检查设备英语语音包或换用其他浏览器。',{exact:true}).waitFor();
  assert.equal(await pc.getByRole('button',{name:'停止朗读',exact:true}).count(),0);
  await pc.getByRole('button',{name:'朗读单词',exact:true}).click();await pc.getByRole('button',{name:'停止朗读',exact:true}).waitFor();
  assert.deepEqual(posCase.errors,[]);await pc.close();
  const { page, errors, requests } = await pageFor();
  await navigate(page,base + '#/learning');
  await page.getByRole('heading', { name: 'apple', exact: true }).waitFor();
  await page.getByRole('button', { name: '朗读单词', exact: true }).click();
  assert.equal(await page.getByRole('button', { name: '停止朗读', exact: true }).getAttribute('aria-pressed'), 'true');
  assert.deepEqual(await page.evaluate(() => window.__speech.spoken.map(u => [u.text, u.lang])), [['apple', 'en-US']]);
  await page.getByRole('button', { name: '停止朗读', exact: true }).click();
  assert.equal(await page.locator('.word-title').getByRole('button',{name:'朗读单词',exact:true}).count(),1);
  assert.equal(await page.locator('.pronunciation select').count(),0);
  assert.equal(await page.locator('.choice-option').count(),4);
  assert.equal(await page.locator('.word-title .morpheme-segment').count(),0);
  assert.equal(await page.locator('.word-definition,.example-translation,.word-morphology').count(),0);
  await answerCurrent(page);
  await page.getByRole('button', { name: /朗读例句/ }).click();
  assert.deepEqual(await page.evaluate(() => window.__speech.spoken.map(u => [u.text, u.lang])), [['apple', 'en-US'], ['I eat an apple every day.', 'en-US']]);
  await page.locator('.example-translation').getByText('我每天吃一个苹果。',{exact:true}).waitFor();
  assert.equal(await page.locator('.learning-word').getByRole('button',{name:'朗读例句',exact:true}).count(),0);
  assert.equal(await page.locator('.example-line').getByRole('button',{name:'停止朗读',exact:true}).count(),1);
  await page.locator('.word-title').getByRole('button',{name:'朗读单词',exact:true}).click();
  assert.equal(await page.locator('.example-line').getByRole('button',{name:'朗读例句',exact:true}).count(),1);
  await page.evaluate(()=>window.__speech.spoken[1].onend());
  assert.equal(await page.locator('.word-title').getByRole('button',{name:'停止朗读',exact:true}).count(),1);
  await page.locator('.example-line').getByRole('button',{name:'朗读例句',exact:true}).click();
  assert.equal(await page.locator('.word-title').getByRole('button',{name:'朗读单词',exact:true}).count(),1);
  assert.equal(await page.locator('.example-line').getByRole('button',{name:'停止朗读',exact:true}).count(),1);
  assert.equal(await page.locator('.word-title .sound-icon path').count(),3);
  await page.locator('.learning-card').screenshot({path:path.join(root,'runtime','speech-qa','inline-speech-desktop.png'),animations:'disabled'});
  await page.setViewportSize({width:320,height:780});
  assert.equal(await page.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await page.locator('.example-sentence').screenshot({path:path.join(root,'runtime','speech-qa','inline-example-mobile.png'),animations:'disabled'});
  await page.setViewportSize({width:1366,height:950});
  // 评分切词必须取消例句；旧引擎迟到的错误不能覆盖新卡片。
  await advanceChoice(page);
  await page.getByRole('heading', { name: 'banana', exact: true }).waitFor();
  await page.getByRole('button', { name: '朗读单词', exact: true }).click();
  await page.evaluate(() => window.__speech.spoken[1].onerror({ error: 'interrupted' }));
  assert.equal(await page.getByRole('button', { name: '停止朗读', exact: true }).count(), 1);
  await page.evaluate(() => window.__speech.spoken.at(-1).onerror({ error: 'network' }));
  await page.getByText('朗读失败，请检查设备语音和网络后点击重试。', { exact: true }).waitFor();
  await page.getByRole('button', { name: '朗读单词', exact: true }).click();
  const before = await page.evaluate(() => window.__speech.cancelled);
  await page.locator('a[href="#/memorize"]').first().click();
  await page.getByRole('button', { name: '查看答案', exact: true }).waitFor();
  assert.ok(await page.evaluate(() => window.__speech.cancelled) > before);
  assert.equal(await page.locator('.pronunciation').count(), 0);
  await page.getByRole('button', { name: '查看答案', exact: true }).click();
  await page.getByRole('button', { name: '朗读单词', exact: true }).waitFor();
  await page.getByRole('button', { name: '朗读单词', exact: true }).click();
  await page.getByRole('button', { name: '停止朗读', exact: true }).waitFor();
  // 原有选书入口仍可工作，不会退回内置示例词。
  await page.locator('a[href="#/library"]').first().click();
  await page.getByRole('button', { name: '预览词书 · 大学英语四级', exact: true }).click();
  const preview = page.getByRole('dialog');
  await preview.getByRole('button', { name: '查看单词详情 · preview-1', exact: true }).waitFor();
  // Preview reads a single word on demand; returning restores page, scroll, and keyboard focus.
  assert.equal(requests.filter(r=>/\/books\/2\/words\/\d+$/.test(r.url)).length,0);
  const detailProgress=await page.evaluate(()=>localStorage.getItem('fluxword_learning::./api::999'));
  const mutationCount=requests.filter(r=>r.method!=='GET').length;
  const wordTrigger=preview.getByRole('button',{name:'查看单词详情 · happiness',exact:true});
  await wordTrigger.scrollIntoViewIfNeeded();
  const listScroll=await preview.locator('.preview-body').first().evaluate(el=>el.scrollTop);
  assert.ok(listScroll>0);
  await wordTrigger.click();
  await preview.getByRole('heading',{name:'happiness',exact:true}).waitFor();
  await preview.getByText('阅读带给我快乐。',{exact:true}).waitFor();
  assert.equal(await preview.locator('.morpheme-segment').count(),2);
  assert.equal(await preview.locator('.word-morphology').getAttribute('open')!==null,true);
  await preview.getByText('状态、性质（常将形容词变为名词）',{exact:true}).waitFor();
  await preview.getByRole('button',{name:'朗读单词',exact:true}).click();
  await preview.getByRole('button',{name:'停止朗读',exact:true}).waitFor();
  await preview.getByRole('button',{name:'朗读例句',exact:true}).click();
  assert.equal(await preview.getByRole('button',{name:'停止朗读',exact:true}).count(),1);
  await page.screenshot({path:path.join(root,'runtime/speech-qa/book-word-detail-desktop.png'),fullPage:true});
  await page.setViewportSize({width:320,height:780});
  assert.equal(await preview.evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  assert.equal(await preview.locator('.detail-body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await page.screenshot({path:path.join(root,'runtime/speech-qa/book-word-detail-mobile.png'),fullPage:true});
  assert.equal(await preview.evaluate(el=>Math.round(el.getBoundingClientRect().width)),320);
  assert.equal(await preview.locator('footer').count(),0);
  // Continue across the original book page boundary while the hidden list stays put.
  await page.keyboard.press('ArrowRight');
  await preview.getByRole('heading',{name:'preview-21',exact:true}).waitFor();
  await preview.getByText('这个词暂时没有收录例句。',{exact:true}).waitFor();
  assert.equal(await preview.getByRole('button',{name:/下一词/}).isDisabled(),true);
  // If returning across the boundary cannot fetch details, the known neighbors still work.
  await page.route('**/api/books/2/words/220',route=>route.fulfill({status:503,json:{}}));
  await page.keyboard.press('ArrowLeft');
  await preview.getByText('单词详情暂时没有读取成功。',{exact:true}).waitFor();
  assert.equal(await preview.getByRole('button',{name:/上一词.*preview-19/}).isEnabled(),true);
  await preview.getByRole('button',{name:/下一词.*preview-21/}).click();
  await preview.getByText('这个词暂时没有收录例句。',{exact:true}).waitFor();
  await page.unroute('**/api/books/2/words/220');
  await page.keyboard.press('ArrowLeft');
  await preview.getByText('阅读带给我快乐。',{exact:true}).waitFor();
  await preview.getByRole('button',{name:'朗读单词',exact:true}).click();
  const speechBeforeReturn=await page.evaluate(()=>window.__speech.cancelled);
  await page.setViewportSize({width:1366,height:950});
  await preview.getByRole('button',{name:'返回词书',exact:true}).click();
  assert.ok(await page.evaluate(()=>window.__speech.cancelled)>speechBeforeReturn);
  assert.equal(await wordTrigger.evaluate(el=>document.activeElement===el),true);
  assert.equal(await preview.locator('.preview-body').first().evaluate(el=>el.scrollTop),listScroll);
  // A failed detail request retries in place without fetching the book again.
  await page.route('**/api/books/2/words/220',route=>route.fulfill({status:503,json:{}}));
  await wordTrigger.press('Enter');
  await preview.getByText('单词详情暂时没有读取成功。',{exact:true}).waitFor();
  await page.unroute('**/api/books/2/words/220');
  await preview.getByRole('button',{name:'重新加载',exact:true}).click();
  await preview.getByText('阅读带给我快乐。',{exact:true}).waitFor();
  await page.keyboard.press('Escape');
  await wordTrigger.waitFor();
  assert.equal(await preview.count(),1);
  // Leaving during a request discards its response even if a different detail is already open.
  let resumeDetail,markRequested,markFinished;
  const detailRequested=new Promise(resolve=>{markRequested=resolve;});
  const detailFinished=new Promise(resolve=>{markFinished=resolve;});
  const detailGate=new Promise(resolve=>{resumeDetail=resolve;});
  await page.route('**/api/books/2/words/220',async route=>{
    markRequested();await detailGate;
    try{await route.fulfill({json:{id:220,word:'happiness',meaning:'过时响应'}});}catch{}finally{markFinished();}
  });
  await wordTrigger.click();await detailRequested;
  await preview.getByText('正在读取单词详情…',{exact:true}).waitFor();
  await preview.getByRole('button',{name:'返回词书',exact:true}).click();
  await preview.getByRole('button', { name: '下一页 →', exact: true }).click();
  await preview.getByRole('button', { name: '查看单词详情 · preview-21', exact: true }).click();
  await preview.getByText('这个词暂时没有收录例句。',{exact:true}).waitFor();
  assert.equal(await preview.locator('.detail-missing-morphology,.word-morphology').count(),0);
  resumeDetail();await detailFinished;await page.unroute('**/api/books/2/words/220');
  assert.equal(await preview.getByText('过时响应',{exact:true}).count(),0);
  await preview.getByRole('heading',{name:'preview-21',exact:true}).waitFor();
  await page.keyboard.press('Escape');
  await preview.getByRole('button', { name: '查看单词详情 · preview-21', exact: true }).waitFor();
  assert.equal(requests.filter(r=>r.method!=='GET').length,mutationCount);
  assert.equal(await page.evaluate(()=>localStorage.getItem('fluxword_learning::./api::999')),detailProgress);
  assert.equal(requests.filter(r=>/\/books\/2\/words\?/.test(r.url)).length,2);
  assert.equal(await preview.getByRole('button', { name: '下一页 →', exact: true }).isDisabled(), true);
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'preview-desktop.png'), fullPage: true });
  await page.keyboard.press('Escape');
  assert.equal(await preview.count(), 0);
  assert.equal(await page.locator('.word-row').count(), 2);
  const wordPageRequestsBeforeJoin=requests.filter(r=>r.url.includes('/books/')&&r.url.includes('/words')).length;
  await page.getByRole('button', { name: '加入学习 · 高中', exact: true }).click();
  await page.locator('.learning-page').waitFor();
  await page.waitForFunction(()=>document.querySelector('#study-book')?.value==='1');
  assert.equal(requests.filter(r=>r.url.includes('/books/')&&r.url.includes('/words')).length,wordPageRequestsBeforeJoin);
  assert.equal(await page.getByLabel('学习词书', { exact: true }).inputValue(), '1');
  await navigate(page,base + '#/library');
  await page.locator('.book-card').first().waitFor();
  assert.equal(await page.locator('.book-card').count(), 4);
  assert.equal(await page.locator('.connection-panel, .bookshelf select').count(), 0);
  assert.equal(await page.locator('.book-manage').count()>0,true);
  assert.equal(await page.locator('.global-click-eggs-container').count(), 1);
  assert.equal(await page.locator('.word-topbar').getByText(/当前账号/).count(), 0);
  fs.mkdirSync(path.join(root, 'runtime', 'speech-qa'), { recursive: true });
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'library-desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'library-mobile.png'), fullPage: true });
  assert.equal(await page.locator('.word-content').evaluate(el => el.scrollWidth <= el.clientWidth), true);
  await page.getByRole('tab', { name: /我的单词/ }).click();
  await page.getByRole('textbox', { name: '搜索词库' }).fill('banana');
  await page.waitForFunction(()=>document.querySelectorAll('.word-row').length===1);
  assert.equal(await page.locator('.word-row').count(), 1);
  await page.getByRole('textbox', { name: '搜索词库' }).fill('');
  await page.setViewportSize({ width: 1366, height: 950 });
  await page.getByRole('button', { name: '账号菜单' }).click();
  await page.getByRole('button', { name: /设置与同步/ }).click();
  // Retained server-rejected answers stay visible and recoverable from this device.
  await page.evaluate(()=>{const key='fluxword_learning::./api::999',saved=JSON.parse(localStorage.getItem(key));saved.quarantinedEvents=[{event_id:'11111111-1111-4111-8111-111111111111',word:'apple',kind:'meaning',correct:true,occurred_at_ms:1}];localStorage.setItem(key,JSON.stringify(saved));});
  await page.reload();await page.getByLabel('每日目标',{exact:true}).waitFor();
  const retained=page.locator('.quarantine-settings');await retained.locator('summary').click();await retained.getByText('本机保留的作答记录 (1)',{exact:true}).waitFor();
  const backupDownload=page.waitForEvent('download');
  await retained.getByRole('button',{name:'导出备份',exact:true}).click();
  await page.locator('.quarantine-status').getByText('已导出作答记录。',{exact:true}).waitFor();
  const backup=JSON.parse(fs.readFileSync(await (await backupDownload).path(),'utf8'));
  assert.deepEqual(backup.events,[{event_id:'11111111-1111-4111-8111-111111111111',word:'apple',kind:'meaning',correct:true,occurred_at_ms:1}]);
  await page.setViewportSize({width:320,height:780});assert.equal(await retained.evaluate(el=>el.scrollWidth<=el.clientWidth),true);await retained.locator('summary').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(root,'runtime/speech-qa/quarantine-mobile.png'),fullPage:true});await page.setViewportSize({width:1366,height:950});
  await retained.getByRole('button',{name:'重试全部',exact:true}).click();await retained.waitFor({state:'detached'});
  assert.equal((await page.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).quarantinedEvents)).length,0);
  await page.getByRole('button', { name: /立即同步/ }).click();
  await page.locator('.sync-state').getByText('已同步', { exact: true }).waitFor();
  await page.getByLabel('每日目标', { exact: true }).selectOption('10');
  await page.getByLabel('偏好的口音', { exact: true }).selectOption('en-GB');
  await page.getByLabel('朗读语速', { exact: true }).selectOption('0.7');
  await page.getByRole('button',{name:'朗读单词',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>[window.__speech.spoken.at(-1).text,window.__speech.spoken.at(-1).lang,window.__speech.spoken.at(-1).rate]),['hello','en-GB',0.7]);
  await page.reload(); await page.getByLabel('每日目标', { exact: true }).waitFor();
  assert.equal(await page.getByLabel('每日目标', { exact: true }).inputValue(), '10');
  assert.equal(await page.getByLabel('偏好的口音', { exact: true }).inputValue(), 'en-GB');
  assert.equal(await page.getByLabel('朗读语速', { exact: true }).inputValue(), '0.7');
  await page.locator('.preference-sync').getByText('账号设置已同步', { exact: true }).waitFor();
  await page.evaluate(() => localStorage.removeItem('fluxword_preferences::./api::999'));
  await page.reload(); await page.locator('.preference-sync').getByText('账号设置已同步', { exact: true }).waitFor();
  assert.equal(await page.getByLabel('每日目标', { exact: true }).inputValue(), '10');
  assert.equal(await page.getByLabel('朗读语速', { exact: true }).inputValue(), '0.7');
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'settings-desktop.png'), fullPage: true });
  await page.getByRole('link', { name: '仪表盘', exact: true }).click();
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'dashboard-desktop.png'), fullPage: true });
  assert.equal(await page.getByRole('progressbar', { name: '今日复习目标' }).getAttribute('aria-valuemax'), '10');
  assert.deepEqual(errors, []);
  await page.locator('a[href="#/learning"]').first().click();
  await page.locator('.resume-card,.learning-card').waitFor();
  if(await page.locator('.resume-card').count())await page.getByRole('button',{name:/继续上次/}).click();
  await page.getByRole('button', { name: '朗读单词', exact: true }).waitFor();
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'mobile.png'), fullPage: true });
  assert.equal(await page.locator('.pronunciation').evaluate(el => el.scrollWidth <= el.clientWidth), true);
  await page.getByRole('button', { name: '朗读单词', exact: true }).click();
  assert.deepEqual(await page.evaluate(() => window.__speech.spoken.at(-1) && [window.__speech.spoken.at(-1).lang, window.__speech.spoken.at(-1).rate]), ['en-GB', 0.7]);
  await advanceChoice(page);
  await page.getByRole('heading', { name: '这一轮，已经完成。', exact: true }).waitFor();
  const roundProgress = () => page.evaluate(() => JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).progress.map(({sync_status, ...entry}) => entry));
  const beforeRound = await roundProgress();
  assert.ok(beforeRound.every(p => p.repetitions > 0));
  const nextRound=page.locator('.learning-empty .learning-primary');await nextRound.waitFor();
  assert.match(await nextRound.innerText(),/^(随机巩固一轮|开始下一轮|继续加练)/);await nextRound.click();
  assert.deepEqual(await roundProgress(), beforeRound);
  assert.equal(requests.filter(r => r.url.includes('/subscribe')).length, 1);
  // 列表失败、预览失败均可恢复，预览无订阅请求。
  await page.setViewportSize({ width: 1366, height: 950 });
  await page.route('**/api/books', route => route.fulfill({ status: 503, json: {} }));
  await navigate(page,base + '#/library');
  await page.getByRole('button', { name: /重新加载/ }).waitFor();
  await page.unroute('**/api/books');
  await page.getByRole('button', { name: /重新加载/ }).click();
  await page.getByRole('button', { name: '预览词书 · 高中', exact: true }).waitFor();
  await page.route('**/api/books/1/words?*', route => route.fulfill({ status: 503, json: {} }));
  await page.getByRole('button', { name: '预览词书 · 高中', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '重新加载', exact: true }).waitFor();
  await page.unroute('**/api/books/1/words?*');
  await page.getByRole('dialog').getByRole('button', { name: '重新加载', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '查看单词详情 · apple', exact: true }).waitFor();
  await page.keyboard.press('Escape');
  // Tab 方向键与焦点一致。
  await page.getByRole('tab', { name: /精选词书/ }).focus(); await page.keyboard.press('ArrowRight');
  assert.equal(await page.getByRole('tab', { name: /我的单词/ }).getAttribute('aria-selected'), 'true');
  await page.keyboard.press('Home');
  assert.equal(await page.getByRole('tab', { name: /精选词书/ }).getAttribute('aria-selected'), 'true');
  // 所有主要页面在 320px 窄屏内完整呈现。
  for (const routeName of ['library', 'learning', 'memorize', 'statistics', 'settings', '']) {
    await page.setViewportSize({ width: 320, height: 780 });
    await navigate(page,base + '#/' + routeName); await page.locator('.word-page, .memorize-page').waitFor();
    assert.equal(await page.locator('.word-content').evaluate(el => el.scrollWidth <= el.clientWidth), true, routeName + ' overflow');
    if (routeName === 'statistics') await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'statistics-mobile.png'), fullPage: true });
  }
  assert.deepEqual(errors, []);
  // English copy covers every active page, persists after reload, and keeps study definitions in Chinese.
  await page.setViewportSize({ width: 1366, height: 950 });
  await page.getByRole('button', { name: '切换界面语言', exact: true }).click();
  await page.getByRole('button', { name: 'Change interface language', exact: true }).waitFor();
  const untranslated = [];
  for (const routeName of ['library', 'learning', 'memorize', 'statistics', 'settings', '']) {
    await navigate(page,base + '#/' + routeName); await page.locator('.word-page, .memorize-page').waitFor();
    if (routeName === 'library') await page.locator('.book-card').first().waitFor();
    untranslated.push(...await page.evaluate(() => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), result = [];
      while (walker.nextNode()) { const node = walker.currentNode, parent = node.parentElement;
      if (!parent || ['SCRIPT','STYLE'].includes(parent.tagName) || parent.closest('.word-meaning,.word-definition,.choice-label,.example-translation,.preview-words .word-meaning') || !parent.getClientRects().length) continue;
        const value = node.textContent.trim().replace('朗读测试',''); if (/[\u4e00-\u9fff]/.test(value) && !['苹果','香蕉'].includes(value)) result.push(value);
      } return result;
    }));
    await page.setViewportSize({ width: 320, height: 780 });
    if (!await page.locator('.word-content').evaluate(el => el.scrollWidth <= el.clientWidth)) {
      await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'english-overflow.png'), fullPage: true });
      console.log(await page.locator('.word-content').evaluate(el => [...el.querySelectorAll('*')].filter(child => child.getBoundingClientRect().right > el.getBoundingClientRect().right + 1).map(child => [child.className,child.textContent.slice(0,100),child.getBoundingClientRect().width]).slice(0,12)));
    }
    assert.equal(await page.locator('.word-content').evaluate(el => el.scrollWidth <= el.clientWidth), true, 'English ' + routeName + ' overflow');
    await page.setViewportSize({ width: 1366, height: 950 });
  }
  fs.writeFileSync(path.join(root, 'runtime', 'speech-qa', 'untranslated.json'), JSON.stringify([...new Set(untranslated)], null, 2));
  assert.deepEqual([...new Set(untranslated)], []);
  await page.reload(); await page.getByRole('button', { name: 'Change interface language', exact: true }).waitFor();
  assert.equal(await page.locator('html').getAttribute('lang'), 'en');
  await page.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'dashboard-english.png'), fullPage: true });
  await page.getByRole('button', { name: 'Change interface language', exact: true }).click();
  const {page:morph,errors:morphErrors,requests:morphRequests}=await pageFor('morphology');
  await navigate(morph,base+'#/learning');
  await morph.getByRole('heading',{name:'happiness',exact:true}).waitFor();
  assert.equal(await morph.locator('.word-title .morpheme-segment').allTextContents().then(parts=>parts.join('|')),'happi|ness');
  assert.equal(await morph.locator('.morpheme-legend').innerText(),'词基\n后缀');
  assert.equal(await morph.locator('.morpheme-segment').first().getAttribute('title'),'词基 · happy');
  assert.equal(await morph.locator('.word-morphology').count(),0);
  await answerCurrent(morph);
  assert.ok((await morph.locator('.word-title .morpheme-segment').first().getAttribute('title')).includes('快乐的'));
  const hint=morph.locator('.word-morphology');
  await hint.waitFor();assert.equal(await hint.getAttribute('open'),null);
  await hint.locator('summary').first().focus();await morph.keyboard.press('Enter');
  await hint.getByText('快乐的',{exact:true}).waitFor();
  assert.equal(await hint.locator('.part-kind').allTextContents().then(x=>x.join(',')),'词基,后缀');
  await hint.getByText('happy → happi（y → i）',{exact:true}).waitFor();
  await hint.locator('.morph-sources summary').click();
  assert.equal(await hint.getByRole('link',{name:'CC BY-SA 3.0',exact:true}).first().getAttribute('href'),'https://creativecommons.org/licenses/by-sa/3.0/');
  await morph.screenshot({path:path.join(root,'runtime','speech-qa','morphology-desktop.png'),fullPage:true});
  await morph.setViewportSize({width:320,height:780});
  assert.equal(await morph.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await morph.screenshot({path:path.join(root,'runtime','speech-qa','morphology-mobile.png'),fullPage:true});
  await advanceChoice(morph);
  await morph.getByRole('heading',{name:'transport',exact:true}).waitFor();
  await answerCurrent(morph);
  assert.equal(await morph.locator('.word-morphology').getAttribute('open'),null);
  await morph.locator('.word-morphology>summary').click();
  await morph.getByText('搬运、携带（拉丁语词根）',{exact:true}).waitFor();
  assert.deepEqual(await morph.locator('.word-title .morpheme-segment').allTextContents(),['trans','port']);
  const topRootColour=await morph.locator('.word-title .morpheme-tone-root').evaluate(el=>getComputedStyle(el).color);
  assert.equal(await morph.locator('.morph-parts .morpheme-tone-root strong').evaluate(el=>getComputedStyle(el).color),topRootColour);
  await advanceChoice(morph);await morph.getByRole('heading',{name:'ruler',exact:true}).waitFor();
  assert.deepEqual(await morph.locator('.word-title .morpheme-segment').allTextContents(),['rul','er']);
  assert.equal(await morph.locator('.word-title h2').innerText(),'ruler');
  await morph.setViewportSize({width:1366,height:950});
  await morph.locator('.learning-card').screenshot({path:path.join(root,'runtime','speech-qa','morpheme-colours-desktop.png')});
  await morph.setViewportSize({width:320,height:780});
  assert.equal(await morph.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await morph.locator('.learning-card').screenshot({path:path.join(root,'runtime','speech-qa','morpheme-colours-mobile.png')});
  await navigate(morph,base+'#/memorize');
  await morph.getByRole('button',{name:'查看答案',exact:true}).waitFor();
  assert.equal(await morph.locator('.word-morphology,.morpheme-segment,.morpheme-legend').count(),0);
  await morph.getByRole('button',{name:'查看答案',exact:true}).click();
  await morph.locator('.word-morphology').waitFor();
  assert.equal(await morph.locator('.revealed-answer .morpheme-segment').count(),2);
  assert.equal(morphRequests.some(r=>r.url.includes('/books/')&&r.url.includes('/words')),false);
  await morph.screenshot({path:path.join(root,'runtime','speech-qa','morphology-spelling.png'),fullPage:true});
  assert.deepEqual(morphErrors,[]);await morph.close();
  const { page: scoped, errors: scopeErrors } = await pageFor('scope');
  await navigate(scoped,base + '#/learning'); await scoped.getByRole('heading', { name: 'apple', exact: true }).waitFor();
  await answerCurrent(scoped);
  await scoped.locator('.example-translation').getByText('我每天吃一个苹果。',{exact:true}).waitFor();
  await scoped.screenshot({path:path.join(root,'runtime','speech-qa','bilingual-example-learning.png'),fullPage:true});
  await scoped.getByLabel('学习词书', { exact: true }).selectOption('1');
  await advanceChoice(scoped);
  await scoped.getByRole('heading', { name: 'banana', exact: true }).waitFor();
  await advanceChoice(scoped);
  await scoped.getByRole('heading', { name: '这一轮，已经完成。', exact: true }).waitFor();
  await scoped.getByLabel('学习词书', { exact: true }).selectOption('2');
  try { await scoped.getByRole('heading', { name: 'orange', exact: true }).waitFor({ timeout: 5000 }); }
  catch (error) { console.log(scopeErrors); console.log(JSON.stringify(await scoped.evaluate(() => ({ scope: document.querySelector('#study-book')?.value, text: document.querySelector('.learning-page')?.innerText, cache: JSON.parse(localStorage.getItem('fluxword_learning::./api::999')), preferences: JSON.parse(localStorage.getItem('fluxword_preferences::./api::999')) })),null,2)); throw error; }
  assert.equal(await scoped.locator('.study-book-scope>span').innerText(), '1 / 2 词已熟悉');
  await answerCurrent(scoped);
  await scoped.getByRole('button', { name: '切换界面语言', exact: true }).click();
  await scoped.getByRole('button', { name: 'Change interface language', exact: true }).waitFor();
  assert.equal(await scoped.locator('.word-definition').innerText(), '橙子');
  await scoped.setViewportSize({ width: 320, height: 780 });
  assert.equal(await scoped.locator('.word-content').evaluate(el => el.scrollWidth <= el.clientWidth), true);
  await scoped.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'learning-english-mobile.png'), fullPage: true });
  await navigate(scoped,base + '#/memorize'); await scoped.locator('.word-meaning').getByText('苹果', { exact: true }).waitFor(); // Meaning success does not suppress untested spelling.
  await scoped.getByRole('button', { name: 'Reveal answer', exact: true }).click();
  await scoped.getByRole('button', { name: 'Read word', exact: true }).waitFor();
  assert.deepEqual(scopeErrors, []); await scoped.close();
  // 3,743 词词书加入只订阅；每日目标为10时每轮只取10，不后台灌入整本。
  const {page:large,requests:largeRequests,errors:largeErrors}=await pageFor('large');
  await navigate(large,base+'#/library');
  await large.getByRole('button',{name:'加入学习 · 高中',exact:true}).click();
  await large.getByRole('heading',{name:'word-0000',exact:true}).waitFor();
  assert.equal(largeRequests.filter(r=>r.url.includes('/books/')&&r.url.includes('/words')).length,0);
  assert.equal(largeRequests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.limit,10);
  assert.equal(await large.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).words.length),10);
  for(let i=0;i<10;i++) await advanceChoice(large);
  await large.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();
  await large.getByRole('button',{name:/继续加练/}).click();
  await large.getByRole('heading',{name:'word-0010',exact:true}).waitFor();
  assert.equal(await large.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).words.length),20);
  await navigate(large,base+'#/memorize');await large.locator('#spelling-answer').waitFor();
  assert.equal(largeRequests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.limit,10);
  assert.ok(largeRequests.filter(r=>r.url.includes('/learning/sync')).every(r=>r.url.includes('compact=true')));
  assert.deepEqual(largeErrors,[]);await large.close();
  // 今日已有1词时只补9词；主动加练后目标封顶，额外数量与实际累计分别显示。
  const {page:goalPage,requests:goalRequests,errors:goalErrors}=await pageFor('goalNear');
  await navigate(goalPage,base+'#/learning');await goalPage.getByRole('heading',{name:'word-0001',exact:true}).waitFor();
  assert.equal(goalRequests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.limit,9);
  for(let i=0;i<9;i++) await advanceChoice(goalPage);
  await goalPage.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();
  await goalPage.locator('.session-daily-goal .goal-complete').waitFor();
  assert.equal(await goalPage.locator('.session-daily-goal strong').innerText(),'10 / 10');
  assert.equal(await goalPage.locator('.goal-extra').count(),0);
  await goalPage.getByRole('button',{name:/继续加练/}).click();
  await goalPage.getByRole('heading',{name:'word-0010',exact:true}).waitFor();
  await advanceChoice(goalPage);await goalPage.getByRole('heading',{name:'word-0011',exact:true}).waitFor();
  await goalPage.locator('.goal-extra').getByText('额外复习 1 词',{exact:true}).waitFor();
  assert.equal(await goalPage.getByRole('progressbar',{name:'今日复习目标',exact:true}).getAttribute('aria-valuenow'),'10');
  await goalPage.locator('.session-summary').screenshot({path:path.join(root,'runtime','speech-qa','goal-complete-extra.png')});
  await navigate(goalPage,base+'#/statistics');await goalPage.locator('.daily-ring').waitFor();
  assert.equal(await goalPage.locator('.daily-ring strong').innerText(),'10');
  assert.equal(await goalPage.locator('.stats-overview>div').last().locator('strong').innerText(),'11词');
  await goalPage.locator('.daily-card .goal-extra').getByText('额外复习 1 词',{exact:true}).waitFor();
  await navigate(goalPage,base+'#/');await goalPage.locator('.daily-goal').waitFor();
  assert.equal(await goalPage.locator('.daily-goal strong').innerText(),'10 / 10 词');
  await goalPage.locator('.daily-goal .goal-extra').getByText('额外复习 1 词',{exact:true}).waitFor();
  await navigate(goalPage,base+'#/settings');await goalPage.getByLabel('每日目标',{exact:true}).selectOption('20');
  await navigate(goalPage,base+'#/learning');await goalPage.getByRole('heading',{name:'word-0011',exact:true}).waitFor();
  assert.equal(goalRequests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.limit,9);
  assert.equal(await goalPage.locator('.session-daily-goal strong').innerText(),'11 / 20');
  assert.equal(await goalPage.locator('.goal-extra,.goal-complete').count(),0);
  assert.deepEqual(goalErrors,[]);await goalPage.close();
  const {page:cloudPage,requests:cloudRequests,errors:cloudErrors}=await pageFor('cloud');
  await navigate(cloudPage,base+'#/learning');
  await cloudPage.waitForFunction(()=>document.querySelector('#study-book')?.value==='2'&&document.querySelector('.learning-caption')?.textContent.includes('01 / 01'));
  await cloudPage.waitForTimeout(650); // Let the obsolete all-books response arrive.
  assert.equal(await cloudPage.getByLabel('学习词书',{exact:true}).inputValue(),'2');
  assert.ok((await cloudPage.locator('.learning-caption').innerText()).includes('01 / 01'));
  assert.equal(cloudRequests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.limit,10);
  assert.deepEqual(cloudErrors,[]);await cloudPage.close();
  const {page:translated}=await pageFor('scope');
  await navigate(translated,base+'#/memorize');await translated.locator('#spelling-answer').waitFor();
  assert.equal(await translated.locator('.example-translation').count(),0);
  await translated.getByRole('button',{name:'查看答案',exact:true}).click();
  await translated.locator('.example-translation').getByText('我每天吃一个苹果。',{exact:true}).waitFor();
  assert.equal(await translated.locator('.revealed-answer').getByRole('button',{name:'朗读单词',exact:true}).count(),1);
  assert.equal(await translated.locator('.example-line').getByRole('button',{name:'朗读例句',exact:true}).count(),1);
  assert.equal(await translated.locator('.example-credit a[href*="creativecommons.org/licenses/by/2.0/fr/"]').count(),2);
  await translated.screenshot({path:path.join(root,'runtime','speech-qa','bilingual-example-spelling.png'),fullPage:true});await translated.close();
  // 真实页面验证选择题锁定、键盘、保存失败重试及答错分级。
  const {page:quiz,errors:quizErrors}=await pageFor();
  await navigate(quiz,base+'#/learning');await quiz.locator('.choice-option').first().waitFor();
  await quiz.locator('.learning-card').screenshot({path:path.join(root,'runtime','speech-qa','choice-desktop.png')});
  await quiz.getByLabel('学习词书',{exact:true}).focus();await quiz.keyboard.press('1');
  assert.equal(await quiz.locator('.choice-result').count(),0);
  await quiz.evaluate(()=>document.activeElement.blur());
  const answerIndex=await quiz.locator('.choice-label').allTextContents().then(options=>options.indexOf('苹果')+1);
  await quiz.keyboard.press(String(answerIndex));await quiz.getByText('选对了，记忆又深了一点。',{exact:true}).waitFor();
  assert.equal(await quiz.locator('.choice-option:disabled').count(),4);
  await quiz.evaluate(()=>{window.__originalSetItem=Storage.prototype.setItem;Storage.prototype.setItem=function(key,value){if(key.startsWith('fluxword_learning::'))throw new Error('fixture-full-storage');return window.__originalSetItem.call(this,key,value);};});
  await quiz.keyboard.press('Enter');await quiz.getByRole('alert').getByText('本机保存失败，请检查设备存储后重新继续。',{exact:true}).waitFor();
  assert.equal(await quiz.locator('.learning-word h2').innerText(),'apple');
  await quiz.evaluate(()=>{Storage.prototype.setItem=window.__originalSetItem;});
  await quiz.keyboard.press('Enter');await quiz.getByRole('heading',{name:'banana',exact:true}).waitFor();
  let saved=await quiz.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')));
  assert.equal(saved.progress.find(p=>p.word_id===saved.words.find(w=>w.word==='apple').id).repetitions,1);
  const wrongIndex=await quiz.locator('.choice-label').allTextContents().then(options=>options.findIndex(text=>text!=='香蕉')+1);
  await quiz.keyboard.press(String(wrongIndex));await quiz.getByText('这次选错了，再记一遍。',{exact:true}).waitFor();
  await quiz.setViewportSize({width:320,height:780});
  assert.equal(await quiz.locator('body').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await quiz.locator('.learning-card').screenshot({path:path.join(root,'runtime','speech-qa','choice-wrong-mobile.png')});
  await quiz.keyboard.press('Enter');await quiz.locator('.reinforcement-note').waitFor();await advanceChoice(quiz);await quiz.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();
  saved=await quiz.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')));
  const wrong=saved.progress.find(p=>p.word_id===saved.words.find(w=>w.word==='banana').id);
  assert.equal(wrong.repetitions,0);assert.equal(wrong.interval,1);assert.deepEqual(quizErrors,[]);await quiz.close();
  const {page:unknown,errors:unknownErrors}=await pageFor();
  await navigate(unknown,base+'#/learning');await unknown.getByRole('button',{name:/还不认识/}).click();
  await unknown.getByText('没关系，我们再认识一次。',{exact:true}).waitFor();
  assert.equal(await unknown.locator('.choice-option:disabled').count(),4);
  await unknown.keyboard.press('Enter');await unknown.getByRole('heading',{name:'banana',exact:true}).waitFor();
  const unknownState=await unknown.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')));
  assert.equal(unknownState.progress.find(p=>p.word_id===unknownState.words.find(w=>w.word==='apple').id).repetitions,0);
  assert.deepEqual(unknownErrors,[]);await unknown.close();
  const {page:limited,errors:limitedErrors}=await pageFor('insufficient');
  await navigate(limited,base+'#/learning');await limited.locator('.choice-insufficient').waitFor();
  assert.equal(await limited.locator('.choice-option').count(),0);
  await limited.getByRole('button',{name:/查看释义/}).click();await limited.locator('.word-definition').waitFor();
  await limited.keyboard.press('Enter');await limited.getByRole('heading',{name:'banana',exact:true}).waitFor();
  assert.deepEqual(limitedErrors,[]);await limited.close();
  // 登录、注册使用真实请求流程，失败不会显示成功。
  const { page: guest, errors: guestErrors, requests: guestRequests } = await pageFor('guest');
  await navigate(guest,base + '#/login');
  const characters = guest.locator('.left-panel.embedded');
  await characters.waitFor();
  await guest.getByRole('button', { name: '切换界面语言', exact: true }).click();
  await guest.getByLabel('Username', { exact: true }).waitFor();
  await guest.getByRole('heading', { name: 'Welcome back.', exact: true }).waitFor();
  await guest.reload(); await guest.getByLabel('Username', { exact: true }).waitFor();
  await guest.getByRole('button', { name: 'Change interface language', exact: true }).click();
  assert.equal(await guest.locator('.character').count(), 4);
  await guest.mouse.move(800, 400);
  const initialPupil = await guest.locator('#char-purple .pupil').first().getAttribute('style');
  await guest.mouse.move(0, 0);
  await guest.waitForFunction(previous => document.querySelector('#char-purple .pupil').getAttribute('style') !== previous, initialPupil);
  for (const color of ['purple', 'black', 'orange', 'yellow']) {
    await guest.locator('#char-' + color).hover({ force: true });
    await guest.locator('#char-' + color + ' .hover-extra.active').waitFor();
  }
  await guest.mouse.move(900, 50);
  await guest.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'login-characters-desktop.png'), fullPage: true });
  await guest.locator('.flying-card').first().waitFor({ timeout: 6000 });
  await guest.getByLabel('用户名', { exact: true }).fill('bad');
  assert.equal(await characters.getAttribute('data-state'), 'typing');
  await guest.getByLabel('密码', { exact: true }).fill('test-only-password');
  assert.equal(await characters.getAttribute('data-state'), 'password');
  await guest.getByText('非礼勿视', { exact: true }).waitFor();
  await guest.getByRole('button', { name: /登录，继续学习/ }).click();
  await guest.getByRole('alert').getByText('用户名或密码不正确，请检查后重试。').waitFor();
  assert.equal(await characters.getAttribute('data-state'), 'error');
  await guest.locator('.orange-mouth.visible').waitFor();
  await guest.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'login-error-desktop.png'), fullPage: true });
  await guest.waitForFunction(() => document.querySelector('.left-panel.embedded').dataset.state !== 'error');
  await guest.getByRole('button', { name: '显示密码', exact: true }).click();
  assert.equal(await guest.getByLabel('密码', { exact: true }).getAttribute('type'), 'text');
  assert.equal(await characters.getAttribute('data-state'), 'peek');
  await guest.getByRole('button', { name: '隐藏密码', exact: true }).click();
  assert.notEqual(await characters.getAttribute('data-state'), 'peek');
  await guest.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'login-desktop.png'), fullPage: true });
  await guest.getByRole('link', { name: '创建账号', exact: true }).click();
  await guest.getByLabel('用户名', { exact: true }).fill('taken');
  await guest.getByLabel('邮箱', { exact: true }).fill('test@example.test');
  await guest.getByLabel('密码', { exact: true }).fill('test-only-password');
  await guest.getByLabel('确认密码', { exact: true }).fill('different-password');
  await guest.getByRole('button', { name: /创建账号，开始学习/ }).click();
  await guest.getByRole('alert').getByText('两次密码不一致，请再检查一下。').waitFor();
  assert.equal(guestRequests.filter(r => r.url.endsWith('/auth/register')).length, 0);
  await guest.getByLabel('确认密码', { exact: true }).fill('test-only-password');
  await guest.getByRole('button', { name: /创建账号，开始学习/ }).click();
  await guest.getByRole('alert').getByText('用户名或邮箱已被使用，请换一个试试。').waitFor();
  await guest.setViewportSize({ width: 320, height: 780 });
  assert.equal(await guest.locator('.left-panel.embedded').isVisible(), true);
  assert.equal(await guest.locator('.character').count(), 4);
  await guest.screenshot({ path: path.join(root, 'runtime', 'speech-qa', 'register-mobile.png'), fullPage: true });
  assert.equal(await guest.locator('body').evaluate(el => el.scrollWidth <= el.clientWidth), true);
  await guest.getByLabel('用户名', { exact: true }).fill('new-learner');
  await guest.getByRole('button', { name: /创建账号，开始学习/ }).click();
  await guest.getByRole('heading', { name: '从第一本词书开始。', exact: true }).waitFor();
  await navigate(guest,base + '#/learning');
  await guest.getByRole('link', { name: /去选词书/ }).waitFor();
  assert.deepEqual(guestErrors, []);
  await guest.close();
  for (const mode of ['unsupported', 'noEnglish']) {
    const { page: other, errors: otherErrors } = await pageFor(mode);
    await navigate(other,base + '#/learning');
    const button = other.getByRole('button', { name: '朗读单词', exact: true }); await button.waitFor();
    if (mode === 'unsupported') assert.equal(await button.isDisabled(), true);
    else { await button.click(); await other.getByText('设备没有可用的英语声音，请先安装英语语音包后重试。', { exact: true }).waitFor(); }
    assert.deepEqual(otherErrors, []); await other.close();
  }
  // Every entry point uses the same word reader; reviewing never exposes it before answering.
  const continuous=await pageFor();const cp=continuous.page;
  await navigate(cp,base+'#/learning');await cp.getByRole('heading',{name:'apple',exact:true}).waitFor();
  assert.equal(await cp.getByRole('button',{name:/查看完整详情/}).count(),0);
  await cp.getByRole('button',{name:/海洋/}).click();
  const beforeDetailReview=continuous.requests.filter(r=>r.url.endsWith('/learning/practice-events')).length;
  await cp.getByRole('button',{name:/查看完整详情/}).click();
  const unified=cp.locator('.word-detail-dialog');
  await unified.getByText('我每天吃一个苹果。',{exact:true}).waitFor();
  await cp.keyboard.press('Alt+s');await cp.keyboard.press('1');await cp.keyboard.press('Enter');
  assert.equal(await cp.locator('.current-spelling').count(),0);
  assert.equal(continuous.requests.filter(r=>r.url.endsWith('/learning/practice-events')).length,beforeDetailReview);
  await cp.keyboard.press('Escape');await cp.locator('.choice-result').waitFor();
  await cp.getByRole('button',{name:/^下一词/}).click();
  await cp.getByRole('heading',{name:'banana',exact:true}).waitFor();
  await cp.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).difficulties.some(d=>d.word==='apple'&&d.kind==='meaning'));
  await cp.getByRole('button',{name:/释义待巩固/}).click();
  await cp.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await cp.getByRole('button',{name:/苹果/}).click();await cp.getByRole('button',{name:/完成本轮/}).click();
  await cp.waitForFunction(()=>!JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).difficulties.some(d=>d.word==='apple'&&d.kind==='meaning'));
  await navigate(cp,base+'#/library');await cp.getByRole('tab',{name:/我的单词/}).click();
  const collectionTrigger=cp.getByRole('button',{name:'查看单词详情 · apple',exact:true});await collectionTrigger.click();
  await unified.getByText('我每天吃一个苹果。',{exact:true}).waitFor();
  await cp.setViewportSize({width:320,height:780});
  assert.equal(await unified.evaluate(el=>el.getBoundingClientRect().height),780);
  assert.equal(await unified.evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await cp.screenshot({path:path.join(root,'runtime/speech-qa/unified-word-detail-mobile.png'),fullPage:true});
  await cp.keyboard.press('ArrowRight');await unified.getByRole('heading',{name:'banana',exact:true}).waitFor();
  await cp.keyboard.press('ArrowLeft');await unified.getByRole('heading',{name:'apple',exact:true}).waitFor();
  await cp.keyboard.press('Escape');assert.equal(await collectionTrigger.evaluate(el=>document.activeElement===el),true);
  assert.deepEqual(continuous.errors,[]);await cp.close();
  // Spelling keeps wrong-character history after a correction, until a later independent answer.
  const classified=await pageFor();const sp=classified.page;
  await navigate(sp,base+'#/memorize');const answer=sp.locator('#spelling-answer');await answer.waitFor();
  assert.equal(await sp.getByRole('button',{name:/查看完整详情/}).count(),0);
  await answer.fill('apxle');await answer.press('Enter');
  await sp.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).difficulties.some(d=>d.kind==='spelling'&&d.error_position===3));
  await answer.fill('apple');await answer.press('Enter');
  await sp.getByRole('button',{name:/查看完整详情/}).click();await sp.locator('.word-detail-dialog .example-translation').waitFor();
  await sp.keyboard.press('Escape');await sp.locator('.practice-primary[type=submit]').click();
  await sp.getByRole('heading',{name:'香蕉',exact:true}).waitFor();
  await sp.getByRole('button',{name:/拼写待巩固/}).click();
  await sp.getByRole('heading',{name:'苹果',exact:true}).waitFor();
  await sp.getByText('上次第 3 个字符容易出错，留意这里。',{exact:true}).waitFor();
  await answer.fill('apple');await answer.press('Enter');
  await sp.waitForFunction(()=>!JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).difficulties.some(d=>d.kind==='spelling'&&d.word==='apple'));
  assert.deepEqual(classified.errors,[]);await sp.close();
  // Network failures retain the exact event UUID through reload and reconnect.
  const pending=await pageFor();const pp=pending.page;
  await pp.route('**/api/learning/practice-events',route=>route.fulfill({status:503,json:{}}));
  await navigate(pp,base+'#/learning');await pp.getByRole('button',{name:/海洋/}).click();await pp.getByRole('button',{name:/^下一词/}).click();
  await pp.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).practiceEvents.length===1);
  const pendingId=await pp.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).practiceEvents[0].event_id);
  await pp.reload();await pp.getByRole('button',{name:'继续上次',exact:false}).click();await pp.locator('.learning-card').waitFor();
  assert.equal(await pp.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).practiceEvents[0].event_id),pendingId);
  await pp.unroute('**/api/learning/practice-events');await pp.evaluate(()=>window.dispatchEvent(new Event('online')));
  await pp.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).practiceEvents.length===0);
  assert.deepEqual(pending.errors,[]);await pp.close();
  // A retained answer stays visible through an interrupted retry, and success stays visible after its panel closes.
  const recovery=await pageFor(), recoveryPage=recovery.page;
  const practiceRoute='**/api/learning/practice-events';
  await recoveryPage.route(practiceRoute, route=>route.fulfill({status:404,json:{}}));
  await navigate(recoveryPage,base+'#/learning');
  await recoveryPage.getByRole('button',{name:/海洋/}).click();
  await recoveryPage.getByRole('button',{name:/^下一词/}).click();
  const retainedId=await recoveryPage.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).quarantinedEvents[0]?.event_id).then(value=>value.jsonValue());
  await navigate(recoveryPage,base+'#/settings');
  const recoveryPanel=recoveryPage.locator('.quarantine-settings');
  const recoverySummary=recoveryPanel.locator('summary');
  const recoveryStatus=recoveryPage.locator('.quarantine-status');
  await recoverySummary.click();
  await recoveryPanel.getByRole('button',{name:'重试全部',exact:true}).click();
  await recoveryStatus.getByText('服务器仍拒绝 1 条，已保留在本机。',{exact:true}).waitFor();
  assert.equal(await recoverySummary.textContent(),'本机保留的作答记录 (1)');
  await recoveryPage.unroute(practiceRoute);
  let finishInterruptedRetry;
  const interruptedRetry=new Promise(resolve=>{finishInterruptedRetry=resolve;});
  await recoveryPage.route(practiceRoute,async route=>{
    await interruptedRetry;
    try { await route.fulfill({status:503,json:{}}); } catch { /* the reload may cancel the request */ }
  });
  const outgoing=recoveryPage.waitForRequest(request=>request.url().endsWith('/learning/practice-events'));
  await recoveryPanel.getByRole('button',{name:'重试全部',exact:true}).click();
  assert.equal((await outgoing).postDataJSON()[0].event_id,retainedId);
  assert.equal(await recoverySummary.isVisible(),true);
  await recoveryPage.reload();
  finishInterruptedRetry();
  await recoveryPage.unroute(practiceRoute);
  assert.equal(await recoverySummary.textContent(),'本机保留的作答记录 (1)');
  await recoverySummary.click();
  const refreshedDifficulties=recoveryPage.waitForResponse(response=>response.ok()&&response.url().endsWith('/learning/difficulties'));
  await recoveryPanel.getByRole('button',{name:'重试全部',exact:true}).click();
  await recoveryStatus.getByText('已同步 1 条作答。',{exact:true}).waitFor();
  const refreshed=await (await refreshedDifficulties).json();
  assert.ok(refreshed.some(event=>event.event_id===retainedId));
  assert.equal(await recoveryPanel.count(),0);
  assert.deepEqual(recovery.errors,[]);await recoveryPage.close();
  const detailEnglish=await pageFor();
  await navigate(detailEnglish.page,base+'#/library');
  await detailEnglish.page.getByRole('button',{name:'切换界面语言',exact:true}).click();
  await detailEnglish.page.getByRole('button',{name:'Preview book · CET-4 English',exact:true}).click();
  const englishPreview=detailEnglish.page.getByRole('dialog');
  await englishPreview.getByText('21 words · Select a word to explore',{exact:true}).waitFor();
  await englishPreview.getByRole('button',{name:'Next →',exact:true}).click();
  await englishPreview.getByRole('button',{name:'View word details · preview-21',exact:true}).click();
  await englishPreview.getByText('No example has been collected for this word yet.',{exact:true}).waitFor();
  assert.equal(await englishPreview.locator('.detail-missing-morphology,.word-morphology').count(),0);
  await englishPreview.getByText('CET-4 English · Page 2',{exact:true}).waitFor();
  await englishPreview.getByRole('button',{name:'Back to book',exact:true}).click();
  await englishPreview.getByRole('button',{name:'View word details · preview-21',exact:true}).waitFor();
  assert.deepEqual(detailEnglish.errors,[]);await detailEnglish.page.close();

  }
  // One failed original gets exactly one reinforcement slot and never earns mastery in that slot.
  const reinforcement=await pageFor();const qp=reinforcement.page;
  await navigate(qp,base+'#/learning');await qp.getByRole('button',{name:/海洋/}).click();await qp.getByRole('button',{name:/^下一词/}).click();
  await qp.getByRole('heading',{name:'banana',exact:true}).waitFor();await advanceChoice(qp);
  await qp.getByRole('heading',{name:'apple',exact:true}).waitFor();await qp.locator('.reinforcement-note').waitFor();
  await qp.reload();await qp.getByRole('button',{name:/继续上次/}).click();await qp.locator('.reinforcement-note').waitFor();
  await answerCurrent(qp);await qp.getByText('本轮已纠正，之后仍需独立答对。',{exact:true}).waitFor();await qp.getByRole('button',{name:/^完成本轮/}).click();
  await qp.getByRole('heading',{name:'这一轮，已经完成。',exact:true}).waitFor();assert.match(await qp.locator('.session-summary').innerText(),/2\s*\/\s*2/);
  await qp.waitForFunction(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).difficulties.some(d=>d.kind==='meaning'&&d.word==='apple'));
  await navigate(qp,base+'#/memorize');await qp.getByRole('heading',{name:'苹果',exact:true}).waitFor();
  assert.deepEqual(reinforcement.errors,[]);await qp.close();
  // Weakness links target exactly the clicked word, including navigation within the same route.
  const targeting=await pageFor();const fp=targeting.page;
  await navigate(fp,base+'#/learning');await fp.getByRole('button',{name:/海洋/}).click();await fp.getByRole('button',{name:/^下一词/}).click();await fp.getByRole('button',{name:/海洋/}).click();await fp.getByRole('button',{name:/^下一词/}).click();
  await fp.route('**/api/learning/statistics*',route=>route.fulfill({json:{totals:[],timeline:[],weaknesses:[{word:'banana',kind:'meaning',meaning:'香蕉',errors:1}]}}));
  await navigate(fp,base+'#/statistics');await fp.locator('.weakness-list a').click();await fp.getByRole('heading',{name:'banana',exact:true}).waitFor();assert(fp.url().includes('word=banana'));
  await fp.evaluate(()=>location.hash='#/learning?scope=mistakes&word=apple');await fp.getByRole('heading',{name:'apple',exact:true}).waitFor();
  assert(targeting.requests.filter(r=>r.url.endsWith('/learning/round')).some(r=>r.body.focusWord==='apple'));
  await fp.getByRole('button',{name:'随机巩固',exact:true}).click();await fp.locator('.learning-card').waitFor();assert.equal(targeting.requests.filter(r=>r.url.endsWith('/learning/round')).at(-1).body.focusWord,undefined);
  await fp.reload();await fp.getByRole('button',{name:/继续上次/}).click();await fp.locator('.learning-card').waitFor();
  await fp.evaluate(()=>location.hash='#/learning?scope=mistakes&word=not-in-my-library');await fp.locator('.session-error').filter({hasText:'该词已不在待练范围，可能已经掌握或移出学习。'}).waitFor();assert.equal(await fp.locator('.learning-card').count(),0);
  assert.deepEqual(targeting.errors,[]);await fp.close();
  // Private tools keep failed/conflicting drafts, acknowledged feedback, and reversible removal.
  const personal=await pageFor();const tp=personal.page;
  let note={meaning:null,phonetic:null,example:null,example_translation:null,favorite:false,removed:false,version:0},failSave=true,conflictSave=false;
  await tp.route('**/api/learning/word-notes*',route=>{
    if(route.request().method()==='PUT'){
      if(failSave){failSave=false;return route.fulfill({status:503,json:{}});}
      if(conflictSave){conflictSave=false;note={...note,meaning:'服务器新释义',version:note.version+1};return route.fulfill({status:409,json:{}});}
      const incoming=route.request().postDataJSON();note={...incoming,...Object.fromEntries(['meaning','phonetic','example','example_translation'].map(field=>[field,incoming[field]?.trim()||null])),version:note.version+1};
    }
    return route.fulfill({json:note});
  });
  const feedbackAttempts=[];let feedbackFail=true;
  await tp.route('**/api/learning/feedback',route=>{
    if(route.request().method()==='POST'){feedbackAttempts.push(route.request().postDataJSON());if(feedbackFail){feedbackFail=false;return route.fulfill({status:503,json:{}});}return route.fulfill({json:{id:42,status:'pending'}});}
    return route.fulfill({json:feedbackAttempts.length?[{id:42,word:'apple',message:'例句译文需要核对',status:'pending'}]:[]});
  });
  await tp.route('**/api/learning/managed-words*',route=>{const filter=new URL(route.request().url()).searchParams.get('filter');const visible=filter==='removed'?note.removed:note.favorite&&!note.removed;return route.fulfill({json:{total:visible?1:0,items:visible?[{word:'apple',meaning:note.meaning||'苹果'}]:[]}});});
  await tp.route('**/api/learning/export',route=>route.fulfill({contentType:'text/csv',body:'word,meaning\r\napple,苹果\r\n'}));
  await navigate(tp,base+'#/library');await tp.getByRole('tab',{name:/我的单词/}).click();
  await tp.getByRole('button',{name:'查看单词详情 · apple',exact:true}).click();
  let tools=tp.locator('.word-tools-panel');await tools.getByRole('button',{name:'编辑我的资料',exact:true}).click();
  await tools.getByLabel('我的释义',{exact:true}).fill('n. 我的苹果');await tools.getByRole('button',{name:'保存我的资料',exact:true}).click();
  await tools.getByText('保存未成功，请恢复连接后重试；输入仍在这里。',{exact:true}).waitFor();
  assert.equal(await tools.getByLabel('我的释义',{exact:true}).inputValue(),'n. 我的苹果');
  await tp.reload();await tp.getByRole('tab',{name:/我的单词/}).click();await tp.getByRole('button',{name:'查看单词详情 · apple',exact:true}).click();
  await tools.getByText('已恢复未保存的笔记草稿。',{exact:true}).waitFor();assert.equal(await tools.getByLabel('我的释义',{exact:true}).inputValue(),'n. 我的苹果');
  conflictSave=true;await tools.getByRole('button',{name:'保存我的资料',exact:true}).click();
  await tools.getByRole('button',{name:'保留我的草稿',exact:true}).waitFor();assert.equal(await tools.getByLabel('我的释义',{exact:true}).inputValue(),'n. 我的苹果');await tools.getByText('服务器新释义',{exact:true}).waitFor();
  await tp.setViewportSize({width:320,height:820});await tools.locator('.note-conflict').scrollIntoViewIfNeeded();assert.equal(await tools.evaluate(el=>el.scrollWidth<=el.clientWidth),true);await tp.screenshot({path:path.join(root,'runtime/speech-qa/note-conflict-mobile.png')});
  await tools.getByRole('button',{name:'保留我的草稿',exact:true}).click();
  await tools.getByRole('button',{name:'保存我的资料',exact:true}).click();await tools.getByRole('button',{name:'编辑我的资料',exact:true}).waitFor();
  assert.equal(note.meaning,'n. 我的苹果');
  await tools.getByRole('button',{name:'编辑我的资料',exact:true}).click();await tools.getByLabel('我的音标',{exact:true}).fill('/draft/');
  await tools.getByRole('button',{name:'☆ 收藏',exact:true}).click();await tools.getByRole('button',{name:'★ 已收藏',exact:true}).waitFor();
  assert.equal(await tools.getByLabel('我的音标',{exact:true}).inputValue(),'/draft/');assert.equal(note.phonetic,null);
  note={...note,phonetic:'/server/',version:note.version+1};await tp.reload();await tp.getByRole('tab',{name:/我的单词/}).click();await tp.getByRole('button',{name:'查看单词详情 · apple',exact:true}).click();
  await tools.getByRole('button',{name:'采用服务器资料',exact:true}).click();assert.equal(await tools.getByLabel('我的音标',{exact:true}).inputValue(),'/server/');
  await tools.getByLabel('我的音标',{exact:true}).fill('/temporary/');await tools.getByText('草稿已保存在当前设备。',{exact:true}).waitFor();
  await tools.getByLabel('我的音标',{exact:true}).fill('/server/');assert.equal(await tools.locator('.draft-status').count(),0);
  assert.equal(await tp.evaluate(()=>localStorage.getItem('fluxword_note_draft::./api::999::apple')),null);await tools.getByRole('button',{name:'收起编辑',exact:true}).click();
  await tools.getByRole('button',{name:'资料有误？',exact:true}).click();await tools.getByLabel('具体哪里需要调整',{exact:true}).fill('例句译文需要核对');
  await tools.getByRole('button',{name:'提交审核',exact:true}).click();await tools.getByText('反馈未确认，请重试；重复提交不会新增同一条记录。',{exact:true}).waitFor();
  await tools.getByRole('button',{name:'提交审核',exact:true}).click();await tools.getByText('反馈 #42 已提交，等待审核。',{exact:true}).waitFor();
  assert.equal(feedbackAttempts[0].event_id,feedbackAttempts[1].event_id);
  await tp.setViewportSize({width:320,height:820});await tools.getByRole('button',{name:'编辑我的资料',exact:true}).click();
  assert.equal(await tools.evaluate(el=>el.scrollWidth<=el.clientWidth),true);await tp.screenshot({path:path.join(root,'runtime/speech-qa/private-tools-mobile.png'),fullPage:true});
  await tools.getByRole('button',{name:'收起编辑',exact:true}).click();await tools.locator('.remove-note summary').click();await tools.getByRole('button',{name:'移出学习',exact:true}).click();await tools.getByText('已移出的单词',{exact:true}).waitFor();
  await tp.keyboard.press('Escape');await tp.getByRole('button',{name:'已移出',exact:true}).click();await tp.getByRole('button',{name:'查看单词详情 · apple',exact:true}).click();
  await tools.locator('.remove-note summary').click();await tools.getByRole('button',{name:'恢复到学习',exact:true}).click();await tools.getByText('学习范围',{exact:true}).waitFor();assert.equal(note.removed,false);
  await tp.keyboard.press('Escape');await tp.getByRole('button',{name:'导出我的词库',exact:false}).click();await tp.getByText('词库已导出为 CSV，可用于备份或再次导入。',{exact:true}).waitFor();
  await tp.locator('.feedback-history summary').click();await tp.locator('.feedback-history').getByText('待审核',{exact:true}).waitFor();
  await navigate(tp,base+'#/statistics');await tp.getByText('还没有这类作答记录，练过再看。',{exact:true}).first().waitFor();assert.deepEqual(await tp.locator('.skill-grid strong').allTextContents(),['—','—']);
  await navigate(tp,base+'#/settings');await tp.getByLabel('朗读方式',{exact:true}).waitFor();assert.equal(await tp.locator('#speech-provider option[value=cloud]').isDisabled(),true);
  assert.deepEqual(personal.errors,[]);await tp.close();
  // Recovery keeps the exact question, spelling draft and idempotent receipt.
  const resumed=await pageFor();const rp=resumed.page;
  await rp.goto(base+'#/learning');await rp.locator('.choice-option').first().waitFor();
  const originalOptions=await rp.locator('.choice-label').allTextContents();
  await rp.getByRole('button',{name:/海洋/}).click();
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();
  assert.deepEqual(await rp.locator('.choice-label').allTextContents(),originalOptions);
  assert.equal(await rp.locator('.choice-option:disabled').count(),4);
  const committedIntent=await rp.evaluate(()=>sessionStorage.getItem('fluxword_round::./api::999::choice::all'));
  assert.ok(committedIntent);
  await rp.getByRole('button',{name:/^下一词/}).click();
  const afterFirst=await rp.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).progress.map(p=>({id:p.word_id,repetitions:p.repetitions,at:p.updated_at_ms})));
  // Simulate a crash after the atomic progress/receipt commit but before the checkpoint advanced.
  await rp.evaluate(saved=>sessionStorage.setItem('fluxword_round::./api::999::choice::all',saved),committedIntent);
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();
  await rp.getByRole('button',{name:/^下一词/}).click();
  assert.deepEqual(await rp.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).progress.map(p=>({id:p.word_id,repetitions:p.repetitions,at:p.updated_at_ms}))),afterFirst);
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();
  assert.deepEqual(await rp.evaluate(()=>JSON.parse(localStorage.getItem('fluxword_learning::./api::999')).progress.map(p=>({id:p.word_id,repetitions:p.repetitions,at:p.updated_at_ms}))),afterFirst);
  await rp.locator('.previous-word').click();assert.deepEqual(await rp.locator('.choice-label').allTextContents(),originalOptions);
  await rp.getByRole('button',{name:/^下一词/}).click();
  await rp.getByRole('button',{name:/拼写当前词/}).click();await rp.locator('#current-spelling-input').fill('banx');
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();
  assert.equal(await rp.locator('#current-spelling-input').inputValue(),'banx');
  await rp.keyboard.press('Escape');await rp.goto(base+'#/memorize');await rp.locator('#spelling-answer').fill('ban');
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();assert.equal(await rp.locator('#spelling-answer').inputValue(),'ban');
  await rp.setViewportSize({width:320,height:820});await rp.screenshot({path:path.join(root,'runtime','speech-qa','resumed-spelling-mobile.png'),fullPage:true});
  await rp.locator('.practice-scopes button').last().click();
  await rp.locator('#spelling-answer').waitFor();
  const wordBeforeScoring=await rp.locator('.word-meaning').innerText();
  assert.equal(wordBeforeScoring, '苹果');
  await rp.locator('#spelling-answer').fill('apple');
  await rp.locator('#spelling-answer').press('Enter');
  await rp.waitForFunction(()=>{
    const draft=JSON.parse(sessionStorage.getItem('fluxword_round::./api::999::spelling::all'));
    const learning=JSON.parse(localStorage.getItem('fluxword_learning::./api::999'));
    return draft?.payload.session.phase==='correct' && !!learning.reviewReceipts[draft.payload.operationId];
  });
  await rp.evaluate(()=>{
    const key='fluxword_round::./api::999::spelling::all';
    const draft=JSON.parse(sessionStorage.getItem(key));
    const {session}=draft.payload;
    draft.payload.pendingReview={wordId:session.words[session.index].id,rating:4};
    sessionStorage.setItem(key,JSON.stringify(draft));
  });
  // The score is already durable even though this checkpoint still asks to save it.
  await rp.reload();await rp.getByRole('button',{name:/继续上次/}).click();
  assert.equal(await rp.getByRole('button',{name:/重试保存/}).count(),0);
  const advanceRecovered=rp.locator('.answer-actions button[type="submit"]');
  assert.match(await advanceRecovered.innerText(),/下一个单词/);
  await advanceRecovered.click();
  await rp.getByRole('heading',{name:'香蕉',exact:true}).waitFor();
  assert.equal([...resumed.practiceCloud.values()].filter(event=>event.kind==='spelling'&&event.word==='apple').length,1);
  assert.deepEqual(resumed.errors,[]);await rp.close();
  console.log(process.env.FLUXWORD_REVIEW_ONLY?'FluxWord targeted review UI passed: independent spelling due, bounded reinforcement, focused mistakes, note draft refresh/conflicts, and crash receipt recovery.':'FluxWord UI passed: speech, saved preferences, safe review rounds, preview pagination/retry, on-demand word details with return scroll/focus, detail retry/aborted stale responses/empty states/bilingual copy/mobile, books, keyboard tabs, all routes at 320px, auth validation/errors, original character interactions on desktop/mobile, empty library. Audio engine mocked; no audible-output assertion.');
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(async () => {
  await browser?.close(); await new Promise(resolve => server.close(resolve));
});
