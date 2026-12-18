# FluxWord independent review Implementation Plan

**Goal:** Separate meaning/spelling review schedules, revisit errors once in a round, target clicked weaknesses and preserve private note drafts across refresh/conflicts.

**Architecture:** Keep legacy learning progress for compatibility and daily distinct-word counts. Add `fluxword_user_skill_progress` as a per-account/word/kind projection of immutable practice events; derive schedules on the server and replay safely after out-of-order or duplicate events. The frontend persists matching offline projections atomically with events/receipts. Queue retry slots are bounded and distinguished from first encounters. Drafts are account/word scoped, expire and never auto-publish.

**Tech Stack:** Vue/Pinia/TypeScript, Spring JDBC, PostgreSQL, Python packaging.

## Selected design

Rejected copying a mixed legacy interval into both skills because it invents spelling mastery. Rejected merely changing statistics because due queues would still interfere. Use additive per-kind projection seeded conservatively from actual classified events; preserve every account, legacy progress row and event. Correct independent answers use 1 day, 6 days, then 2.5x intervals; failures/assisted answers remain due in ten minutes. Replaying historical events is deterministic by occurrence time/event UUID. No external model calls.

## Implementation and checks

1. Add migration019, projection service and bounded read endpoint; invoke projection after practice-event insert. Update round due filters/order and exact-word focus, return per-word skill snapshots. Summary/book counts expose per-kind due counts. Test account isolation, chronological/duplicate event replay, absent-skill due, target membership, removal and unchanged legacy data.
2. Add `skillProgress.ts`, store skills alongside existing local progress/events/receipts; apply projections from rounds and confirmed event sync without overwriting pending local events. Use skill-specific queues/counts; old aggregate is retained for compatibility. Test independent due state, atomic rollback and reconnect.
3. Add bounded once-per-word retry slots shared by choice and spelling. Retry is reinforcement, never independent mastery; preserve fixed history/options, original distinct-word counts and checkpoint crash receipts. Focus links carry normalized target and must work on same-route navigation. Test one-word/100-word/error/reload cases.
4. Add validated expiring draft storage, automatic recovery, explicit discard, and side-by-side conflict comparison with explicit keep-mine or adopt-server actions. Saving a favorite must not discard an unsaved edit. Test refresh, new account, conflict/new revision and storage failure paths.
5. Add English copy and browser coverage for all flows at320px; inspect screenshots. Run frontend tests/build, isolated PostgreSQL Java/Python migration tests and relevant existing suites. Back up/apply/replay019 only after preserving checks, if configured DB reachable. Mirror backend, synchronize manifest, rebuild fixed server/Windows artifacts and validate packaged assets/native smoke. No remote app deploy or timer activation implied.

## Execution context

Approved directly by user; continue in existing dirty workspace, no unsolicited commits, no subagent delegation. Preserve environment files, credentials, runtime/research outputs, green/cream style, four login characters and click-word floating interactions.

## Verified implementation

All four items implemented. Frontend110 tests passed across16 files; Java32 tests passed in disposable PostgreSQL schemas (26 learning integration cases, two choice-label cases, one signing-key case, three fake-provider speech cases). Python migration/operations checks6 and release/sync/site checks9 passed. The dedicated browser flow passed independent spelling due state, bounded reinforcement and refresh, same-route targeted weaknesses, note draft restoration, optimistic conflict choices, unsaved edits surviving favorite actions, and atomic receipt crash recovery. New conflict screenshots were visually inspected at320px.

Migration019 was applied and replayed on the configured database after a custom-format backup. All16 existing FluxWord table counts/content checksums were unchanged;12 skill rows were conservatively seeded from actual events. A post-migration backup was restored into a disposable local PostgreSQL18 database with29 tables, verified, and dropped; the task-only restore server was stopped.

Canonical/standalone backend source and executable JAR match. Windows native smoke passed with an isolated profile: four login characters, detail navigation, identical Space opening/closing, and missing-English-voice guidance. This device has three Chinese voices and no English voice; audible English output was not tested. No paid provider calls, remote app deployment or remote backup timer activation occurred. Fixed-name archives retain current source metadata and checksums; real environments, keys, backups and runtime data are excluded.
