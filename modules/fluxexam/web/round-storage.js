"use strict";

// Both the home shortcut and the practice screen must select the same pending round.
function roundStorage(accountId) {
  const prefix = `fluxexam:round:v1:${accountId}:`;
  const labels = {
    random:"随机刷题", adaptive:"自适应训练", daily:"每日行测",
    consolidation:"隔日巩固", correction:"本轮错题订正", receipt:"待核对作答"
  };
  const letters = ["A", "B", "C", "D"];
  const eventPattern = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
  const isId = value => Number.isSafeInteger(value) && value > 0;
  const isList = value => Array.isArray(value) && value.every(item => typeof item === "string");

  function read(key) {
    if (!accountId || !key.startsWith(prefix)) return null;
    try {
      const raw = localStorage.getItem(key);
      const data = JSON.parse(raw);
      if (!data || !Object.hasOwn(labels, data.kind) || !Array.isArray(data.items) ||
          !data.items.length || data.items.length > 200 || !Number.isFinite(data.updated)) return null;
      if (data.kind === "random") {
        if (!isList(data.filter?.regions) || !isList(data.filter?.categories)) return null;
      } else if (data.filter != null) return null;
      if (!data.items.every(item => isId(item?.id) && isId(item.paper_id) &&
          Number.isInteger(item.spent) && item.spent >= 0 && item.spent <= 86400000 &&
          (item.eventId == null || (typeof item.eventId === "string" && eventPattern.test(item.eventId))) &&
          (item.pending == null || (letters.includes(item.pending) && item.eventId)))) return null;
      if (data.kind === "receipt") {
        const [item] = data.items;
        if (data.items.length !== 1 || !item.pending || key !== prefix + item.eventId ||
            !isId(item.position)) return null;
      }
      const ids = new Set(data.items.map(item => item.id));
      if (ids.size !== data.items.length || !ids.has(data.active)) return null;
      return {key, raw, data, pending:data.items.some(item => item.pending)};
    } catch {
      return null;
    }
  }

  function savedRounds() {
    if (!accountId) return [];
    try {
      return Object.keys(localStorage).filter(key => key.startsWith(prefix))
        .map(read).filter(Boolean).sort((a, b) => b.data.updated - a.data.updated);
    } catch {
      return [];
    }
  }

  function forDay(kind, day, region) {
    const rounds = savedRounds().filter(({data}) => data.kind === kind && data.day === day &&
      (region == null || data.region === region));
    return rounds.find(entry => entry.pending) || rounds[0];
  }

  return {prefix, labels, read, savedRounds, forDay};
}
