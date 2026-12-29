"use strict";

const roundRecovery = (() => {
  const {prefix, labels, read, savedRounds, forDay} = roundStorage(accountId);
  const panel = $("resumePanel");
  const list = $("roundList");
  const warning = $("roundWarning");

  function showDetail() {
    const entry = read(list.value);
    if (!entry) return;
    const {day, region, filter, items, active, kind} = entry.data;
    const single = kind === "receipt";
    $("resumeRound").firstChild.textContent = single ? "核对提交" : "继续练习";
    if (single) {
      const [item] = items;
      const paper = papers.find(p => p.id === item.paper_id);
      $("roundDetail").textContent = `${day} · ${paper?.title || "原试卷"} · 第 ${item.position} 题 · 选 ${item.pending}`;
      return;
    }
    const scope = filter ? drawLabel(filter) : region || "全国";
    const position = items.findIndex(item => item.id === active) + 1;
    const status = entry.pending ? "有提交待确认" : `上次停在第 ${position} 题`;
    $("roundDetail").textContent = `${day} · ${scope} · ${status}`;
  }

  function show(preserveSelection = false) {
    const rounds = course === "choice" ? savedRounds() : [];
    panel.hidden = !rounds.length;
    if (panel.hidden) return;
    const previous = preserveSelection ? list.value : "";
    list.replaceChildren(...rounds.map(({key, data}) => {
      const done = data.items.filter(item => item.eventId && !item.pending).length;
      const time = new Date(data.updated).toLocaleTimeString("zh-CN", {
        timeZone:"Asia/Shanghai", hour:"2-digit", minute:"2-digit", hour12:false
      });
      const updated = rounds.length > 1 ? time + " · " : "";
      if (data.kind === "receipt") {
        const [item] = data.items;
        return new Option(`${updated}${labels.receipt} · 第 ${item.position} 题 · 选 ${item.pending}`, key);
      }
      return new Option(`${updated}${labels[data.kind]} · 已答 ${done} / ${data.items.length} 题`, key);
    }));
    if (rounds.some(entry => entry.key === previous)) list.value = previous;
    showDetail();
  }

  function begin(scope) {
    warning.hidden = true;
    if (!accountId || (!scope.random && !scope.training)) return null;
    return scope.checkpoint || {key:prefix + crypto.randomUUID(), raw:null};
  }

  // Outside a resumable round, each submission survives filters and page changes independently.
  function stageAnswer(q) {
    if (selection.checkpoint) save();
    if (selection.checkpoint || !accountId) return;
    try {
      if (localStorage.getItem("fluxword_token") !== sessionToken) return;
      const {eventId, choice, elapsedMs} = q.pending;
      const item = {id:q.id, paper_id:q.paper_id, position:q.source_position || q.position,
        eventId, pending:choice, spent:elapsedMs};
      localStorage.setItem(prefix + eventId, JSON.stringify({
        kind:"receipt", day:todayCN(), updated:Date.now(), active:q.id, items:[item]
      }));
    } catch {
      warning.textContent = "本机存储不可用，提交失败时请留在本页重试。";
      warning.hidden = false;
    }
  }

  function clearReceipt(eventId) {
    try { localStorage.removeItem(prefix + eventId); } catch {}
  }

  function save() {
    const checkpoint = selection?.checkpoint;
    const current = queue[index];
    if (!checkpoint || !current || $("workspace").hidden) return;
    try {
      if (localStorage.getItem("fluxword_token") !== sessionToken) return;
      // A different tab may have finished, discarded or updated this same round.
      if (localStorage.getItem(checkpoint.key) !== checkpoint.raw) {
        selection.checkpoint = null;
        warning.textContent = "其他页面已更新这组练习，本页已停止保存续练进度。";
        warning.hidden = false;
        return;
      }
      if (questions.every(q => q.result)) {
        localStorage.removeItem(checkpoint.key);
        checkpoint.raw = null;
        warning.hidden = true;
        return;
      }
      const items = questions.map(q => ({
        id:q.id, paper_id:q.paper_id, reason:q.reason,
        spent:q === current ? elapsed(q) : q.spent || 0,
        eventId:q.pending?.eventId || q.result?.eventId,
        pending:q.pending?.choice
      }));
      const raw = JSON.stringify({
        kind:selection.random ? "random" : selection.training,
        day:selection.day, region:selection.region, filter:selection.random,
        active:current.id, updated:Date.now(), items
      });
      const pending = items.some(item => item.pending);
      const trim = !pending && (!checkpoint.raw || checkpoint.pending);
      localStorage.setItem(checkpoint.key, raw);
      checkpoint.raw = raw;
      checkpoint.pending = pending;
      warning.hidden = true;
      if (trim) {
        // Keep unconfirmed submissions until the user retries or discards them.
        const older = savedRounds().filter(entry => entry.key !== checkpoint.key && !entry.pending);
        for (const entry of older.slice(2)) {
          if (localStorage.getItem(entry.key) === entry.raw) localStorage.removeItem(entry.key);
        }
      }
    } catch {
      warning.textContent = "浏览器存储不可用，本轮续练进度未保存。";
      warning.hidden = false;
    }
  }

  function dailyProgress(rows, active, remaining, confirmed) {
    const start = Math.max(0, rows.findIndex(q => q.id === active));
    const ordered = rows.slice(start).concat(rows.slice(0, start));
    const pending = ordered.filter(q => q.pending);
    const available = ordered.filter(q => !q.pending && !q.result && !q.answeredToday);
    // A lost acknowledgement can be the last answer that completed today's goal.
    const target = pending[0] || confirmed || (remaining > 0 && available[0]);
    if (!target) return null;
    // Keep the original order and feedback, even if the goal was reduced.
    const slots = Math.max(0, remaining - pending.length);
    const keep = new Set(available.slice(0, slots));
    const adjusted = rows.filter(q => q.result || q.pending || keep.has(q));
    return {rows:adjusted, target:target.id, skipped:rows.length - adjusted.length};
  }

  async function restore(checkpoint, remaining) {
    const {items, active} = checkpoint.data;
    const refs = items.map(({id, paper_id, eventId}) => ({id, paper_id, eventId}));
    const progress = await api("exam/round/resume", {questions:refs});
    const byId = new Map(progress.map(row => [row.id, row]));
    const rows = [];
    let confirmed;
    let missingPending = 0;
    for (const saved of items) {
      const row = byId.get(saved.id);
      if (!row || row.paper_id !== saved.paper_id) {
        if (saved.pending) missingPending++;
        continue;
      }
      row.reason = saved.reason;
      row.spent = row.result?.elapsedMs ?? saved.spent;
      if (row.result && saved.pending) confirmed ??= row;
      if (!row.result && saved.pending) {
        row.pending = {eventId:saved.eventId, choice:saved.pending, elapsedMs:saved.spent};
      }
      rows.push(row);
    }
    const missing = items.length - rows.length;
    if (missingPending) {
      if (remaining != null) {
        throw new Error("有待确认的题目已不可用。请在行测题库的「本机续练」中检查这组练习。");
      }
      if (rows.length && !confirm(`有 ${missingPending} 道待确认的题目已不可用。继续将移除这些题的本机记录，是否继续？`)) {
        throw new Error("已保留这组练习的本机进度。");
      }
    }
    if (remaining != null) {
      const progress = dailyProgress(rows, active, remaining, confirmed);
      if (progress) return {...progress, missing};
      if (localStorage.getItem(checkpoint.key) === checkpoint.raw) localStorage.removeItem(checkpoint.key);
      return null;
    }
    if (!rows.length) throw new Error("这组题目已不可用，可移除本机进度后重新选题。");
    const target = rows.find(q => q.pending) || confirmed || rows.find(q => q.id === active) ||
      rows.find(q => !q.result) || rows[0];
    return {rows, target:target.id, missing};
  }

  list.onchange = showDetail;
  $("resumeRound").onclick = () => {
    const checkpoint = read(list.value);
    if (!checkpoint) return show();
    const {kind, day, region, filter} = checkpoint.data;
    if (kind === "receipt") return openPractice({checkpoint, day, receipt:true});
    openPractice({checkpoint, day, region, random:filter, training:kind === "random" ? null : kind});
  };
  $("discardRound").onclick = () => {
    const entry = read(list.value);
    if (!entry) return show();
    const detail = entry.pending ? "未确认的提交也会被移除。" : "已提交的答题记录会保留。";
    if (!confirm(`移除这组本机续练进度？${detail}`)) return;
    if (localStorage.getItem(entry.key) === entry.raw) localStorage.removeItem(entry.key);
    show();
    studyPlan.updateChoices();
  };
  window.addEventListener("storage", event => {
    if (event.key?.startsWith(prefix) && !$("catalog").hidden) {
      show(true);
      studyPlan.updateChoices();
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) save();
    else if (!$("catalog").hidden) show(true);
  });
  window.addEventListener("pagehide", save);
  return {begin, stageAnswer, clearReceipt, save, restore, show, forDay};
})();
