"use strict";

// The home page and the exam workspace share the same account-scoped recovery keys.
const essayStorage = (() => {
  const draftKey = (accountId, id) => "fluxexam:essay:" + accountId + ":" + id;
  const eventPattern = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;

  function sameMarks(a, b) {
    return Array.isArray(b) && a.length === b.length && a.every((mark, i) =>
      ["material","start","end"].every(k => mark[k] === b[i]?.[k]));
  }

  function read(accountId, id) {
    let raw;
    try {
      raw = localStorage.getItem(draftKey(accountId, id));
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

  function catalog(accountId) {
    const entries = [];
    if (accountId) {
      const prefix = draftKey(accountId, "");
      try {
        for (const key of Object.keys(localStorage)) {
          if (!key.startsWith(prefix)) continue;
          const id = Number(key.slice(prefix.length));
          if (!Number.isSafeInteger(id) || id <= 0) continue;
          const draft = read(accountId, id);
          if (draft?.body == null) continue;
          const updated = Number.isFinite(draft.updated) ? draft.updated : 0;
          entries.push({id, updated, pending:!!draft.pending});
        }
      } catch {}
    }
    entries.sort((a, b) => b.updated - a.updated);
    return new Map(entries.map(item => [item.id, item.pending]));
  }

  function planPath() {
    let accountId;
    try {
      accountId = JSON.parse(localStorage.getItem("fluxword_user"))?.id;
    } catch {}
    const pending = [], drafts = [];
    for (const [id, retry] of catalog(accountId)) {
      const ids = retry ? pending : drafts;
      if (ids.length < 100) ids.push(id);
    }
    const params = new URLSearchParams();
    if (pending.length) params.set("pending", pending.join(","));
    if (drafts.length) params.set("drafts", drafts.join(","));
    return "exam/plan" + (params.size ? "?" + params : "");
  }

  return {draftKey, read, sameMarks, catalog, planPath};
})();
