// 管理令牌仅保留在当前页面内存；不进入 URL、日志或 localStorage。
let adminToken = "";
let adminBusy = false;

// 复用现有管理控件样式；只有 SSH 管理页解锁后才能操作。
const reconcileButton = document.createElement("button");
reconcileButton.id = "adminReconcile";
reconcileButton.type = "button";
reconcileButton.textContent = "核对预测 / 复盘 · 免费";
document.querySelector(".admin-actions").append(reconcileButton);
reconcileButton.addEventListener("click", () => adminAction(async () => {
  const data = await adminRequest("reconcile", {});
  adminMessage(data.message);
  await loadJournal();
}));

function adminMessage(message) {
  document.getElementById("adminMessage").textContent = message;
}

async function adminRequest(action, value) {
  if (!adminToken) throw new Error("请先输入管理令牌并解锁");
  const response = await fetch(`/api/admin/${action}`, {
    method: value === undefined ? "GET" : "POST",
    headers: { "X-Admin-Token": adminToken, ...(value === undefined ? {} : { "Content-Type": "application/json" }) },
    ...(value === undefined ? {} : { body: JSON.stringify(value) }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

async function adminStatus() {
  const data = await adminRequest("status");
  const draw = data.latest_draw;
  const attempts = data.attempt.attempts || 0;
  document.getElementById("adminSummary").textContent = `本地 ${draw.issue} 期 · ${draw.date} · 本期已尝试 ${attempts}/3 次 · 通知异常 ${data.notification_failures} 项`;
  document.getElementById("adminTask").textContent = data.state.message || "等待任务。访问本页不会调用 AI。";
  document.getElementById("manualDate").value ||= draw.date;
  return data;
}

async function adminAction(action) {
  if (adminBusy) return;
  adminBusy = true;
  document.querySelectorAll("#adminControls button").forEach((button) => { button.disabled = true; });
  try {
    await action();
  } catch (error) {
    adminMessage(error.message);
  } finally {
    adminBusy = false;
    document.querySelectorAll("#adminControls button").forEach((button) => { button.disabled = false; });
  }
}

document.getElementById("adminUnlock").addEventListener("submit", (event) => {
  event.preventDefault();
  adminToken = document.getElementById("adminToken").value.trim();
  document.getElementById("adminToken").value = "";
  adminAction(async () => {
    await adminStatus();
    document.getElementById("adminControls").hidden = false;
    adminMessage("已解锁。检查开奖、录入、刷新和重启均不触发 AI；生成需单独确认。");
  });
});

document.getElementById("manualDrawForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const numbers = (id) => document.getElementById(id).value.trim().split(/[\s,，]+/).map((number) => number.padStart(2, "0"));
  adminAction(async () => {
    const result = await adminRequest("draw", {
      draw: { issue: document.getElementById("manualIssue").value.trim(), date: document.getElementById("manualDate").value,
        front: numbers("manualFront"), back: numbers("manualBack") },
      confirm_replace: document.getElementById("confirmReplace").checked,
    });
    adminMessage(result.message);
    await adminStatus();
    loadHistory(1);
    loadJournal();
  });
});

document.getElementById("adminRefresh").addEventListener("click", () => adminAction(adminStatus));
document.getElementById("adminCheck").addEventListener("click", () => adminAction(async () => {
  const expectedDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());
  const data = await adminRequest("check", { expected_date: expectedDate });
  adminMessage(data.message);
  await adminStatus();
  loadHistory(1);
  loadJournal();
}));
document.getElementById("adminGenerate").addEventListener("click", () => {
  if (!window.confirm("确认生成/重试一次？无有效缓存时会调用付费 AI。本期自动最多1次、总共最多3次，失败重试需间隔10分钟。")) return;
  adminAction(async () => {
    const data = await adminRequest("generate", { confirm_paid: true });
    adminMessage(data.message);
    await adminStatus();
    const response = await fetch("/api/prediction");
    renderPrediction(await predictionResponse(response));
    loadJournal();
  });
});
document.getElementById("adminRestart").addEventListener("click", () => {
  if (!window.confirm("确认重启本项目服务？不是重启Linux。保留次数记录，启动后推送缓存预测；没有缓存则提醒，重启本身不调用AI。")) return;
  adminAction(async () => {
    const data = await adminRequest("restart", { confirm_restart: true });
    adminMessage(`${data.message}。请约10秒后手动刷新状态。`);
  });
});

fetch("/api/status").then((response) => response.json()).then((data) => {
  document.getElementById("operationStatus").textContent = data.message;
  document.getElementById("adminLocal").hidden = !data.admin_port;
  document.getElementById("adminPublicNote").hidden = data.admin_port;
}).catch(() => {
  document.getElementById("operationStatus").textContent = "无法读取任务状态；本页不会自动调用 AI。";
});
