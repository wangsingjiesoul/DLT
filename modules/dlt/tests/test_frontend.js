// 离线运行：node --test modules/dlt/tests/test_frontend.js。不启动浏览器，也不请求真实 AI。
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

const script = readFileSync("modules/dlt/web/app.js", "utf8");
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
  const admin = readFileSync("modules/dlt/web/admin.js", "utf8");
  assert.ok(admin.includes('confirm_paid: true'));
  assert.ok(admin.includes('confirm_restart: true'));
  assert.ok(admin.includes('window.confirm'));
  assert.ok(!admin.includes('localStorage.setItem'));
  assert.ok(!admin.includes('sessionStorage.setItem'));
  assert.ok(!admin.includes('setInterval'));
  assert.ok(admin.includes('message.textContent') || admin.includes(').textContent'));
});

test("prediction journal is text-only, independently read-only and has a free admin action", () => {
  const journal = readFileSync("modules/dlt/web/journal.js", "utf8");
  const admin = readFileSync("modules/dlt/web/admin.js", "utf8");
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
