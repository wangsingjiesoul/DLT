"use strict";

const mockRecovery = (() => {
  const key = id => "fluxexam:mock:v1:" + accountId + ":" + id;
  const validId = id => Number.isSafeInteger(id) && id > 0;

  function read(session) {
    if (!accountId) return null;
    try {
      const raw = localStorage.getItem(key(session.id));
      if (!raw) return null;
      const entry = JSON.parse(raw);
      const data = entry.payload;
      if (entry.startedAt !== session.started_at || !validId(entry.questionId) ||
          !validId(entry.nextPosition) || !validId(data.position) ||
          !Number.isInteger(data.version) || data.version < 0 ||
          !Number.isInteger(data.elapsedMs) || data.elapsedMs < 0 || data.elapsedMs > 86400000 ||
          typeof data.marked !== "boolean" || typeof data.finish !== "boolean" ||
          (data.choice !== null && !letters.includes(data.choice))) return null;
      return {...entry, raw};
    } catch {
      return null;
    }
  }

  function stage(session, payload, questionId, nextPosition) {
    const entry = {startedAt:session.started_at, questionId, nextPosition, payload};
    try {
      if (accountId && sessionToken === localStorage.getItem("fluxword_token")) {
        const raw = JSON.stringify(entry);
        localStorage.setItem(key(session.id), raw);
        entry.raw = raw;
      }
    } catch {} // The open tab can still retry when browser storage is unavailable.
    return entry;
  }

  function current(session, entry) {
    if (!entry.raw) return true;
    try {
      return localStorage.getItem(key(session.id)) === entry.raw;
    } catch {
      return false;
    }
  }

  function clear(session, entry) {
    if (!entry.raw || !current(session, entry)) return;
    try { localStorage.removeItem(key(session.id)); } catch {}
  }

  function check(session, entry) {
    const data = entry.payload;
    const row = session.rows.find(q => q.position === data.position && q.id === entry.questionId);
    if (!row) return "missing";
    if (session.finished_at) return "finished";
    if (session.version === data.version) return "pending";
    if (!data.finish && session.version === data.version + 1 &&
        row.choice === data.choice && row.marked === data.marked && row.elapsed_ms === data.elapsedMs) return "saved";
    return "conflict";
  }

  function restore(session) {
    const entry = read(session);
    if (!entry) return {};
    const state = check(session, entry);
    const {payload, nextPosition} = entry;
    const index = session.rows.findIndex(q => q.position === payload.position);
    const next = session.rows.findIndex(q => q.position === nextPosition);
    if (state === "pending" || state === "conflict") {
      return {entry, index, next:next < 0 ? index : next, conflict:state === "conflict"};
    }

    clear(session, entry);
    if (state === "missing") return {notice:"待核对的试题已下架，请查看其余试题。"};
    if (state === "saved") return {index:next < 0 ? index : next};
    const row = session.rows[index];
    if (row.choice !== payload.choice) {
      const local = payload.choice ? "选 " + payload.choice : "未答";
      return {notice:`本场已结束。第 ${index + 1} 题本机${local}，交卷时保存的答案为${row.choice || "未答"}。`};
    }
    if (row.marked !== payload.marked) {
      return {notice:`本场已结束。第 ${index + 1} 题交卷时${row.marked ? "已标记" : "未标记"}。`};
    }
    return {};
  }

  return {read, stage, current, clear, check, restore};
})();
