// 离线运行：node --test modules/gold/tests/test_frontend.js。不启动浏览器，也不请求真实 AI。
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
  vm.runInContext(readFileSync("modules/gold/web/gold.js", "utf8"), sandbox);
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
  const dlt=readFileSync("modules/dlt/web/index.html","utf8");
  const html=readFileSync("modules/gold/web/index.html","utf8");
  assert.ok(dlt.includes('href="/gold/"'));
  assert.ok(!dlt.includes('id="goldTitle"'));assert.ok(!dlt.includes('src="gold.js"'));
  assert.ok(html.includes('href="favicon.svg"'));assert.ok(html.includes('href="favicon.ico"'));
  assert.ok(html.includes('href="styles.css"'));assert.ok(html.includes('href="/dlt/"'));
  assert.ok(html.includes('id="goldPrice"'));assert.ok(html.includes('id="goldDomesticPrice"'));
  assert.deepEqual([...html.matchAll(/<script\s+src="([^"]+)"/g)].map(match=>match[1]), ["gold.js", "gold-history.js"]);
  const gold=readFileSync("modules/gold/web/gold.js","utf8");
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
