// 离线运行：node --test tests/test_frontend.js。不启动浏览器，也不请求真实 AI。
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

function goldPage(fetch) {
  const nodes = {};
  const document = { getElementById(id) { return nodes[id] ||= {
    textContent: "", disabled: false, classes: new Set(),
    classList: { add(name) { nodes[id].classes.add(name); }, remove(name) { nodes[id].classes.delete(name); } },
    addEventListener(name, handler) { this[name] = handler; },
  }; } };
  const sandbox = vm.createContext({ document, fetch });
  vm.runInContext(readFileSync("web/gold.js", "utf8"), sandbox);
  return nodes;
}
const goldQuote = { price:"3653.39", quote_currency:"USD", unit:"troy_ounce", delayed_minutes:15,
  is_stale:false, computed_at:"2026-12-01T09:27:00Z", fetched_at:"2026-12-01T09:28:00Z" };
const settled = () => new Promise((resolve) => setImmediate(resolve));
const goldResponse = (quote) => ({ ok:true, json:async()=>({quotes:[{...quote,market:"international"},
  {...goldQuote,market:"domestic",price:"780.00",quote_currency:"CNY",unit:"gram"}],errors:[]}) });

test("gold initial load and each click make independent no-store requests", async () => {
  const calls = [];
  const nodes = goldPage(async (url, opts) => { calls.push([url,opts.cache]); return goldResponse({...goldQuote,price:calls.length===1?"3653.39":"3654.00"}); });
  await settled();
  assert.equal(nodes.goldPrice.textContent,"3,653.39");
  assert.equal(nodes.goldDomesticPrice.textContent,"780.00");
  assert.equal(nodes.goldQuality.textContent,"来源延迟 15 分钟");
  assert.ok(nodes.goldComputed.textContent.includes("17:27:00"));
  await nodes.goldRefresh.click();
  assert.equal(nodes.goldPrice.textContent,"3,654.00");
  assert.deepEqual(calls,[["/api/gold","no-store"],["/api/gold","no-store"]]);
});

test("gold refresh failure clears old quote and re-enables button", async () => {
  let calls = 0;
  const nodes = goldPage(async()=>++calls===1?goldResponse(goldQuote):{ok:false,json:async()=>({error:"金价来源调用额度或频率受限"})});
  await settled();await nodes.goldRefresh.click();
  assert.equal(nodes.goldPrice.textContent,"—");
  assert.ok(nodes.goldStatus.textContent.includes("额度"));
  assert.equal(nodes.goldRefresh.disabled,false);
  assert.ok(nodes.goldStatus.classes.has("error-text"));
});

test("gold stale status is shown without calling it live", async () => {
  const nodes = goldPage(async()=>goldResponse({...goldQuote,is_stale:true}));
  await settled();
  assert.ok(nodes.goldQuality.textContent.includes("陈旧"));
  assert.ok(nodes.goldStatus.textContent.includes("报价较早"));
});

test("gold disables duplicate clicks while a request is in flight", async () => {
  let resolve;let calls=0;
  const nodes = goldPage(()=>{calls++;return new Promise(r=>{resolve=r;});});
  await nodes.goldRefresh.click();
  assert.equal(calls,1);assert.equal(nodes.goldRefresh.disabled,true);
  resolve(goldResponse(goldQuote));await settled();
  assert.equal(nodes.goldRefresh.disabled,false);
});

test("invalid gold currency and proxy HTML cannot leave an old successful price", async () => {
  for (const response of [goldResponse({...goldQuote,quote_currency:"CNY"}),{ok:false,json:async()=>{throw new Error("代理暂不可用");}}]) {
    const nodes=goldPage(async()=>response);await settled();
    assert.equal(nodes.goldPrice.textContent,"—");assert.equal(nodes.goldRefresh.disabled,false);
    assert.ok(nodes.goldStatus.classes.has("error-text"));
  }
});

test("gold has its own page, navigation and dice favicon without lottery scripts", () => {
  const dlt=readFileSync("web/index.html","utf8");
  const html=readFileSync("web/gold.html","utf8");
  assert.ok(dlt.includes('href="/gold/"'));
  assert.ok(!dlt.includes('id="goldTitle"'));assert.ok(!dlt.includes('src="gold.js"'));
  assert.ok(html.includes('href="favicon.svg"'));assert.ok(html.includes('href="favicon.ico"'));
  assert.ok(html.includes('href="styles.css"'));assert.ok(html.includes('href="/dlt/"'));
  assert.ok(html.includes('id="goldPrice"'));assert.ok(html.includes('id="goldDomesticPrice"'));
  assert.deepEqual([...html.matchAll(/<script\s+src="([^"]+)"/g)].map(match=>match[1]), ["gold.js", "gold-history.js"]);
  const gold=readFileSync("web/gold.js","utf8");
  assert.ok(!gold.includes("innerHTML"));assert.ok(!gold.includes("Authorization"));
  assert.ok(!gold.includes("setInterval"));assert.ok(!gold.includes("ga_live_"));
});

test("partial gold result clears only unavailable market and exposes last quote age", async () => {
  const nodes=goldPage(async()=>({ok:true,json:async()=>({quotes:[{...goldQuote,market:"domestic",price:"780.00",quote_currency:"CNY",unit:"gram",is_stale:true,stale_reason:"quote_age",delayed_minutes:null}],errors:[{market:"international",error:"国际来源暂不可用"}]})}));
  await settled();
  assert.equal(nodes.goldPrice.textContent,"—");assert.equal(nodes.goldDomesticPrice.textContent,"780.00");
  assert.ok(nodes.goldDomesticQuality.textContent.includes("可能休市或未更新"));
  assert.ok(nodes.goldStatus.textContent.includes("部分报价"));
});

const script = readFileSync("web/app.js", "utf8");
const start = script.indexOf("async function predictionResponse(");
const end = script.indexOf('\nfetch("/api/prediction"', start);
assert.ok(start >= 0 && end > start);
const context = vm.createContext({});
vm.runInContext(script.slice(start, end), context);
const readResponse = context.predictionResponse;

test("503 JSON shows the server error instead of HTTP-only text", async () => {
  await assert.rejects(readResponse({ ok: false, status: 503, json: async () => ({ error: "AI 候选重排失败" }) }), /AI 候选重排失败/);
});

test("non-JSON proxy failure falls back to HTTP status", async () => {
  await assert.rejects(readResponse({ ok: false, status: 502, json: async () => { throw new Error("HTML"); } }), /HTTP 502/);
});

test("successful JSON is returned unchanged", async () => {
  const data = { recommendations: [] };
  assert.equal(await readResponse({ ok: true, json: async () => data }), data);
});

test("invalid successful body produces clear error", async () => {
  await assert.rejects(readResponse({ ok: true, json: async () => null }), /有效的预测 JSON/);
});

test("visible failure remains text-only and keeps history independent", () => {
  const body = script.slice(script.indexOf("function showError("), script.indexOf("function renderCoverage("));
  assert.ok(body.includes("message.textContent"));
  assert.ok(!body.includes("innerHTML"));
  assert.ok(script.includes(".then(predictionResponse)"));
  assert.ok(script.includes(".catch(showError)"));
  assert.ok(script.includes("loadHistory();"));
});

test("admin scripts have explicit payment and restart confirmations, no token storage", () => {
  const admin = readFileSync("web/admin.js", "utf8");
  assert.ok(admin.includes('confirm_paid: true'));
  assert.ok(admin.includes('confirm_restart: true'));
  assert.ok(admin.includes('window.confirm'));
  assert.ok(!admin.includes('localStorage.setItem'));
  assert.ok(!admin.includes('sessionStorage.setItem'));
  assert.ok(!admin.includes('setInterval'));
  assert.ok(admin.includes('message.textContent') || admin.includes(').textContent'));
});

test("prediction journal is text-only, independently read-only and has a free admin action", () => {
  const journal = readFileSync("web/journal.js", "utf8");
  const admin = readFileSync("web/admin.js", "utf8");
  assert.ok(journal.includes('/api/journal?page='));
  assert.ok(journal.includes('node.textContent'));
  assert.ok(!journal.includes('innerHTML'));
  assert.ok(!journal.includes('method: "POST"'));
  assert.ok(!journal.includes('/api/prediction'));
  assert.ok(admin.includes('adminRequest("reconcile", {})'));
});

test("divination hybrid details are rendered as text-only audit rows", () => {
  assert.ok(script.includes('divination: "术数综合分"'));
  assert.ok(script.includes("起卦时刻"));
  assert.ok(script.includes("统计 90% · 术数 10%"));
  assert.ok(script.includes("梅花"));
  assert.ok(script.includes("小六壬"));
  assert.ok(script.includes("数字六爻"));
  assert.ok(!script.includes("innerHTML"));
});

test("evidence gate mode and fallback reason are rendered explicitly", () => {
  assert.ok(script.includes('method.policy === "evidence_gated"'));
  assert.ok(script.includes("优势模型已启用"));
  assert.ok(script.includes("均匀覆盖回退"));
  assert.ok(script.includes("门控原因"));
});

function coverageRenderer() {
  const values = {};
  const sandbox = vm.createContext({ text: (id, value) => { values[id] = value; } });
  const start = script.indexOf("function renderCoverage(");
  const end = script.indexOf("// 历史开奖和预测", start);
  vm.runInContext(script.slice(start, end), sandbox);
  return { render: sandbox.renderCoverage, values };
}

test("ten-ticket coverage renders 30 yuan and an explicitly approximate denominator", () => {
  const { render, values } = coverageRenderer();
  const probability = { one_in: 2142571.2, fraction: "5/10712856" };
  render({ticket_count:10, unique_front_combinations:10, additional_enabled:true,
    basic_cost_yuan:20, additional_cost_yuan:10, total_cost_yuan:30,
    first_prize:probability, second_prize:probability, first_or_second_prize:probability});
  assert.equal(values.portfolioBudget, "¥30");
  assert.equal(values.portfolioCostDetail, "基本 ¥20 + 追加 ¥10");
  assert.equal(values.coverageStatus, "10 / 10 前区组合不重复 · 校验通过");
  assert.equal(values.firstProbability, "≈ 1 / 2,142,571");
  assert.equal(values.firstExact, "精确值 5/10712856");
});

test("old three-ticket and duplicate-front portfolios are not labeled as ten-ticket validated", () => {
  for (const [count, unique] of [[3,3], [10,9]]) {
    const { render, values } = coverageRenderer();
    const probability = { one_in:7141904, fraction:"1/7141904" };
    render({ticket_count:count, unique_front_combinations:unique, additional_enabled:true,
      total_cost_yuan:count*3, basic_cost_yuan:count*2, additional_cost_yuan:count,
      first_prize:probability, second_prize:probability, first_or_second_prize:probability});
    assert.equal(values.coverageStatus, "组合未满足十注覆盖约束");
  }
});

function auditRenderer(startName, endName) {
  const nodes = {};
  const element = (tag) => ({ tag, children: [], textContent: "", hidden: false,
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; } });
  const document = { createElement: element, getElementById: (id) => nodes[id] ||= element("div") };
  const sandbox = vm.createContext({ document, text: (id, value) => { document.getElementById(id).textContent = value; } });
  vm.runInContext(script.slice(script.indexOf(`function ${startName}(`), script.indexOf(`function ${endName}(`)), sandbox);
  return { render: sandbox[startName], nodes };
}

test("AI seed audit shows ten source rows and separate smoothed area weights, hides for other modes", () => {
  const { render, nodes } = auditRenderer("renderAiSeeds", "renderPipeline");
  const area = (maximum, field) => Object.fromEntries(Array.from({length: maximum}, (_, i) => [String(i + 1).padStart(2, "0"), field(i)]));
  const seeds = Array.from({length: 10}, (_, i) => ({front:["01","02","03","04",String(i+5).padStart(2,"0")], back:["01","02"]}));
  render({ai_seed:{seeds, frequencies:{front:area(35, i=>i<4?10:0),back:area(12,i=>i<2?10:0)}, priors:{front:area(35,()=>1/35),back:area(12,()=>1/12)}}});
  assert.equal(nodes.aiSeedPanel.hidden, false);
  assert.equal(nodes.aiSeedRows.children.length, 10);
  assert.equal(nodes.aiSeedRows.children[9].children[1].children.length, 7);
  assert.equal(nodes.aiFrontWeights.children.length, 35);
  assert.equal(nodes.aiBackWeights.children.length, 12);
  assert.match(nodes.aiSeedSummary.textContent, /历史统计 75% \+ AI 先验 25%/);
  render({});
  assert.equal(nodes.aiSeedPanel.hidden, true);
});

test("AI-seeded methodology identifies sampling weights and avoids unrelated divination audit", () => {
  const { render, nodes } = auditRenderer("renderMethodology", "renderAiSeeds");
  render({history_count:1000, methodology:{policy:"ai_seeded",ai_history_count:200,ai_role:"一次请求后本地生成",scientific_limit:"采样权重不是开奖概率"}});
  const text = nodes.methodList.children.map(item=>item.textContent).join(" ");
  assert.match(text,/历史统计 75% \+ AI 先验 25%/);
  assert.match(text,/最近 200 期/);
  assert.ok(!text.includes("起卦"));
  assert.ok(!text.includes("术数"));
});

test("pipeline follows the active policy instead of always claiming AI reranking", () => {
  const { render, nodes } = auditRenderer("renderPipeline", "renderPrediction");
  render({methodology:{policy:"ai_seeded"}});
  const steps = nodes.pipelineSteps.children.filter(x=>x.tag==="span");
  assert.equal(steps.length,6);
  assert.equal(steps[1].textContent,"AI 十组");
  assert.equal(steps[2].textContent,"参考权重");
  assert.equal(steps[3].textContent,"系统候选");
  render({methodology:{policy:"evidence_gated"}});
  assert.ok(nodes.pipelineSteps.children.some(x=>x.children.some(y=>y.textContent==="本期不调用AI")));
});
