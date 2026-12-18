// 可选真实浏览器离线检查；仅模拟 API，绝不加载 .env、访问开奖源或发送推送。
// PLAYWRIGHT_MODULE 可指向本机 Playwright；默认使用正常 node_modules。
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

(async () => {
  const root = path.resolve(__dirname, '../../..');
  const output = path.join(root, 'runtime', 'journal-ui-qa');
  fs.mkdirSync(output, { recursive: true });
  const draw = { issue: '26121', date: '2026-10-24', front: ['06', '08', '19', '24', '25'], back: ['01', '08'] };
  const posts = [];
  const imported = {
    id: 'offline-fixture', target_issue: '26123', target_date: '2026-10-28', based_on_issue: '26122',
    version: 1, prospective: false, recorded_at: '2026-10-29T08:00:00+00:00',
    simulated_cost_yuan: 9, model_version: '<img src=x onerror=alert(1)>', ai_used: false,
    eligibility_note: '聊天补录，不纳入事前成绩', evaluation_revision: 1,
    tickets: [
      { front: ['03', '10', '14', '21', '25'], back: ['01', '04'] },
      { front: ['06', '11', '15', '26', '33'], back: ['04', '09'] },
      { front: ['02', '05', '13', '23', '28'], back: ['05', '10'] },
    ],
    evaluation: { status: 'matched', actual: { front: ['13', '18', '19', '20', '28'], back: ['09', '11'] },
      tickets: [
        { front_hits: 0, back_hits: 0, matched_front: [], matched_back: [], first_prize: false, second_prize: false },
        { front_hits: 0, back_hits: 1, matched_front: [], matched_back: ['09'], first_prize: false, second_prize: false },
        { front_hits: 2, back_hits: 0, matched_front: ['13', '28'], matched_back: [], first_prize: false, second_prize: false },
      ] },
  };
  let local = true;
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname.startsWith('/api/')) {
      let body = '';
      request.on('data', data => { body += data; });
      request.on('end', () => {
        let result;
        if (request.method === 'POST') {
          posts.push({ action: url.pathname, value: JSON.parse(body) });
          result = { message: '离线模拟操作已完成；没有实际调用 AI 或推送' };
        } else if (url.pathname === '/api/admin/status') {
          result = { latest_draw: draw, attempt: {}, notification_failures: 0, state: { message: '等待人工录入；不会自动调用 AI' } };
        } else if (url.pathname === '/api/status') {
          result = { message: '开奖源未更新，已停止本轮 AI；请通过管理入口核对。', admin_port: local };
        } else if (url.pathname === '/api/health') {
          result = { status: 'ok', draw_count: 1, latest_issue: draw.issue };
        } else if (url.pathname === '/api/journal') {
          const pageNumber = Number(url.searchParams.get('page') || 1);
          result = { items: pageNumber === 1 ? [imported] : [], total: 6, page: pageNumber, total_pages: 2,
            summary: { prospective_evaluated_issues: 0, first_or_second_issues: 0, pending_records: 1 },
            review: { message: '事前有效样本0/30，继续积累，不自动调参。',
              change_proposal: { actions: ['核对开奖源', '保持三注全追加，不追损', '离线验证后再发布新版本'] } } };
        } else if (url.pathname.startsWith('/api/history')) {
          result = { items: [draw], page: 1, page_size: 30, total: 1, total_pages: 1 };
        } else {
          response.statusCode = 503;
          result = { code: 'prediction_pending', error: '暂无有效预测；本次访问未调用 AI。' };
        }
        response.setHeader('Content-Type', 'application/json; charset=utf-8');
        response.end(JSON.stringify(result));
      });
      return;
    }
    const filename = { '/dlt/': 'index.html', '/dlt/base.css': 'base.css', '/dlt/styles.css': 'styles.css', '/dlt/app.js': 'app.js', '/dlt/journal.js': 'journal.js', '/dlt/admin.js': 'admin.js' }[url.pathname];
    if (!filename) { response.writeHead(404); response.end(); return; }
    response.setHeader('Content-Type', filename.endsWith('.css') ? 'text/css' : filename.endsWith('.js') ? 'application/javascript' : 'text/html; charset=utf-8');
    response.end(fs.readFileSync(path.join(root, filename === 'base.css' ? 'server/web' : 'modules/dlt/web', filename)));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({ channel: 'msedge', headless: true });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://127.0.0.1:' + server.address().port + '/dlt/');
    await page.waitForFunction(() => !document.getElementById('adminLocal').hidden);
    await page.waitForFunction(() => document.querySelectorAll('.journal-ticket').length === 3);
    assert.equal(await page.locator('.journal-hit').count(), 3);
    assert.equal(await page.locator('#journalRows img').count(), 0);
    assert.ok((await page.locator('.journal-meta').textContent()).includes('<img'));
    assert.deepEqual(await page.locator('.journal-result').allTextContents(), ['0+0 · 未中一/二等奖', '0+1 · 未中一/二等奖', '2+0 · 未中一/二等奖']);
    await page.locator('#journalNext').click();
    await page.waitForFunction(() => document.getElementById('journalPageMeta').textContent.includes('2 / 2'));
    await page.locator('#journalPrevious').click();
    await page.waitForFunction(() => document.querySelectorAll('.journal-ticket').length === 3);
    assert.equal(await page.locator('#adminControls').isVisible(), false);
    await page.locator('#adminToken').fill('offline-test-token-not-a-real-credential');
    await page.locator('#adminUnlock button').click();
    await page.locator('#adminControls').waitFor({ state: 'visible' });
    assert.equal(await page.locator('#adminToken').inputValue(), '');
    await page.locator('#manualIssue').fill('26122');
    await page.locator('#manualDate').fill('2026-10-26');
    await page.locator('#manualFront').fill('1 8,16，24 35');
    await page.locator('#manualBack').fill('3 12');
    await page.locator('#manualDrawForm button').click();
    await page.waitForFunction(() => document.getElementById('adminMessage').textContent.includes('离线模拟'));
    assert.deepEqual(posts[0].value.draw.front, ['01', '08', '16', '24', '35']);
    assert.deepEqual(posts[0].value.draw.back, ['03', '12']);
    page.once('dialog', dialog => dialog.dismiss());
    await page.locator('#adminGenerate').click();
    assert.equal(posts.length, 1);
    page.once('dialog', dialog => dialog.accept());
    await page.locator('#adminRestart').click();
    await page.waitForFunction(() => document.getElementById('adminMessage').textContent.includes('10秒'));
    assert.equal(posts[1].value.confirm_restart, true);
    assert.ok(!posts.some(item => item.action.endsWith('/generate')));
    await page.locator('#adminReconcile').click();
    await page.waitForFunction(() => document.getElementById('adminMessage').textContent.includes('离线模拟'));
    assert.equal(posts[2].action, '/api/admin/reconcile');
    await page.locator('.operations').screenshot({ path: path.join(output, 'admin-desktop.png') });
    await page.locator('.journal-panel').screenshot({ path: path.join(output, 'journal-desktop.png') });
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'page overflow at ' + width);
      await page.locator('.operations').screenshot({ path: path.join(output, 'admin-mobile-' + width + '.png') });
      await page.locator('.journal-panel').screenshot({ path: path.join(output, 'journal-mobile-' + width + '.png') });
    }
    local = false;
    await page.reload();
    await page.waitForFunction(() => !document.getElementById('adminPublicNote').hidden);
    assert.equal(await page.locator('#adminLocal').isVisible(), false);
    assert.deepEqual(errors, []);
    console.log('Offline browser checks passed: unlock, manual numbers, payment cancel, restart confirm, public isolation, 1440/390/320 layouts.');
    console.log(output);
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
