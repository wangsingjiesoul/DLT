"use strict";

const essayDrafts = (() => {
  const draftKey = id => "fluxexam:essay:" + accountId + ":" + id;
  const eventPattern = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;

  function sameMarks(a, b) {
    return Array.isArray(b) && a.length === b.length && a.every((mark, i) =>
      ["material","start","end"].every(k => mark[k] === b[i]?.[k]));
  }

  function readLocalDraft(id) {
    let raw;
    try {
      raw = localStorage.getItem(draftKey(id));
      if (!raw) return null;
      const draft = JSON.parse(raw);
      if (typeof draft.body !== "string" || !Array.isArray(draft.marks) ||
          !Number.isSafeInteger(draft.version) || !Number.isFinite(draft.elapsed_ms) ||
          draft.marks.some(m => !m || !Number.isInteger(m.material) ||
            !Number.isInteger(m.start) || !Number.isInteger(m.end))) return {raw};
      // A damaged retry record must never turn into a normal draft POST with no event ID.
      const pending = draft.pending;
      if (pending && (!eventPattern.test(pending.eventId) || pending.body !== draft.body ||
          !Number.isSafeInteger(pending.version) || pending.elapsedMs !== draft.elapsed_ms ||
          !sameMarks(draft.marks, pending.marks))) draft.pending = null;
      return {...draft, raw};
    } catch {
      return {raw};
    }
  }

  function catalog() {
    const drafts = new Map();
    if (!accountId) return drafts;
    const prefix = draftKey("");
    try {
      for (const key of Object.keys(localStorage)) {
        if (!key.startsWith(prefix)) continue;
        const id = Number(key.slice(prefix.length));
        const draft = readLocalDraft(id);
        if (draft?.body != null) drafts.set(id, !!draft.pending);
      }
    } catch {}
    return drafts;
  }

  function remember(w) {
    if (!w || w.submitted || !accountId) return;
    try {
      const key = draftKey(w.id);
      if (localStorage.getItem("fluxword_token") !== sessionToken) return;
      if (localStorage.getItem(key) !== w.localRaw) {
        $("saveState").textContent = "其他页面已更新本机稿，请保存到云端";
        return;
      }
      const raw = JSON.stringify({
        version:w.version, body:w.body, marks:w.marks, elapsed_ms:elapsedWriting(w), pending:w.pending
      });
      localStorage.setItem(key, raw);
      w.localRaw = raw;
      return true;
    } catch {
      $("saveState").textContent = "本机存储不可用，请保存至云端";
    }
  }

  function forgetDraft(w) {
    try {
      const key = draftKey(w.id);
      if (localStorage.getItem(key) !== w.localRaw) return;
      if (w.localRaw) localStorage.removeItem(key);
      w.localRaw = null;
      return true;
    } catch {}
  }

  function confirmed(w) {
    // Another tab may already have started a new draft for this question.
    const local = readLocalDraft(w.id);
    if (local?.pending?.eventId === w.pending.eventId) {
      forgetDraft({id:w.id, localRaw:local.raw});
    }
  }

  function restore(w, cloud) {
    $("conflict").hidden = true;
    $("readCloud").disabled = false;
    const local = readLocalDraft(w.id);
    w.localRaw = local?.raw ?? null;
    if (local?.body == null) return;
    const same = local.body === w.body && sameMarks(w.marks, local.marks);
    if (!local.pending && same && local.elapsed_ms <= w.elapsed) {
      forgetDraft(w);
      return;
    }
    w.conflict = !local.pending && !same && local.version !== w.version;
    // Keep the original base version across reloads until the writer resolves the conflict.
    if (local.pending) w.version = local.pending.version;
    else if (!same) w.version = local.version;
    w.body = local.body;
    w.marks = local.marks;
    w.elapsed = local.elapsed_ms;
    w.pending = local.pending;
    w.dirty = true;
    if (w.conflict) {
      $("conflict").hidden = false;
      showCloudDraft(w, cloud);
    }
  }

  function acceptCloud(w, cloud) {
    if (cloud.version !== w.cloudVersion) {
      showCloudDraft(w, cloud);
      $("saveState").textContent = "云端稿已更新，请核对后重新选择";
      return false;
    }
    if (!forgetDraft(w)) {
      throw new Error("未能清理本机稿，请检查其他页面是否已更新草稿");
    }
    return true;
  }

  function showCloudDraft(w, cloud) {
    w.cloudVersion = cloud.version;
    const words = Array.from(cloud.body.replace(/\s/g, "")).length;
    const marks = JSON.parse(cloud.marks).length;
    $("cloudSummary").textContent = `云端稿 · ${words} 字 · ${marks} 处标注 · ${durationText(cloud.elapsed_ms)}`;
    $("cloudBody").textContent = cloud.body || "云端正文为空";
    $("cloudBody").scrollTop = 0;
    $("restore").disabled = $("discard").disabled = false;
  }

  async function loadCloudDraft(w) {
    $("restore").disabled = $("discard").disabled = true;
    $("readCloud").disabled = true;
    $("cloudSummary").textContent = "正在读取云端稿…";
    $("cloudBody").textContent = "";
    try {
      const cloud = await api("exam/essays/" + w.id);
      if (writing === w && w.conflict) showCloudDraft(w, cloud);
    } catch {
      if (writing === w) $("cloudSummary").textContent = "读取失败，请刷新云端稿";
    } finally {
      if (writing === w) $("readCloud").disabled = false;
    }
  }

  function conflict(w) {
    w.conflict = true;
    w.dirty = true;
    $("saveState").textContent = "草稿版本冲突";
    $("conflict").hidden = false;
    wordCount();
    remember(w);
    return loadCloudDraft(w);
  }

  $("readCloud").onclick = () => loadCloudDraft(writing);
  $("restore").onclick = () => run(async () => {
    const w = writing;
    if (!confirm("用上方编辑框中的内容替换已预览的云端稿？")) return;
    w.version = w.cloudVersion;
    w.conflict = false;
    $("conflict").hidden = true;
    remember(w);
    wordCount();
    await save(w);
  });
  $("discard").onclick = () => run(async () => {
    if (!confirm("放弃本机修改，改用已预览的云端稿？")) return;
    await displayWriting(writingIndex, writing);
  });

  function markDirty() {
    const w = writing;
    if (!w || w.submitted || w.pending) return;
    w.body = $("answerText").value;
    w.dirty = true;
    w.change++;
    wordCount();
    $("saveState").textContent = w.conflict ? "请先选择保留的版本" : "保存中…";
    remember(w);
    clearTimeout(w.defer);
    if (!w.conflict) w.defer = setTimeout(() => save(w).catch(() => {}), 850);
  }
  $("answerText").oninput = markDirty;

  async function save(w) {
    clearTimeout(w.defer);
    while (w.saving) await w.saving;
    if (w.conflict) {
      if (remember(w)) return;
      throw new Error("请先处理草稿冲突，再离开本题");
    }
    if (w.pending || w.submitted || (!w.dirty && !w.body && !w.marks.length)) return;
    const change = w.change;
    const data = {body:w.body, marks:w.marks, version:w.version, elapsedMs:elapsedWriting(w)};
    w.saving = api("exam/essays/" + w.id, data).then(result => {
      w.version = result.version;
      if (change === w.change) {
        w.dirty = false;
        forgetDraft(w);
        if (w === writing) $("saveState").textContent = "已保存";
      } else remember(w);
    }).catch(async error => {
      if (error.status === 409 && w === writing) {
        await conflict(w);
      } else {
        if (w === writing) $("saveState").textContent = "云端保存失败，请重试";
        remember(w);
      }
      throw error;
    }).finally(() => { w.saving = null; });
    await w.saving;
  }

  return {catalog, restore, markDirty, remember, save, conflict, acceptCloud, confirmed};
})();
