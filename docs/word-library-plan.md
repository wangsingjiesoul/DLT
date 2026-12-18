# FluxWord 数据库

当前实现与迁移状态见 [PostgreSQL 切换记录](postgres-cutover.md)，部署见 [PACKAGING.md](../PACKAGING.md)。

独立复习计划：`fluxword_user_skill_progress`，主键 `(user_id, word_id, kind)`，`kind` 为 `meaning` 或 `spelling`。来自实际作答事件的派生状态，旧 `fluxword_user_learning_progress` 保留；迁移见 `deploy/sql/019_fluxword_independent_review.sql`。
