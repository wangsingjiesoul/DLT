# FluxWord reliability and learning Implementation Plan

**Goal:** Deliver reliable pronunciation diagnostics, resumable learning, accountable content feedback, private word management, actionable learning statistics and repeatable operations.

**Architecture:** Keep the current Vue/Pinia UI and PostgreSQL Java API. Add account-scoped browser checkpoints and atomic local review receipts; use additive `fluxword_` tables for private annotations, feedback and optional audio cache/usage. Public reference data is never overwritten by a user's edit or feedback.

**Tech Stack:** Vue 3, TypeScript, Spring Boot/JdbcTemplate, PostgreSQL, Python release and operations scripts.

## Approved direction

The user approved the seven improvements in the preceding message. Preserve the green/cream visual language, animated login characters and click-word decorations. Implement in this session without unrelated commits or resets.

Considered: automatic AI content replacement (rejected: unreviewed meanings), a full new learning engine (deferred: unnecessary), additive improvements to the current flow (selected). Optional paid TTS stays disabled until explicit server configuration is supplied; existing browser speech remains the default.

## Tasks and acceptance

1. `src/roundMemory.ts`, `choiceReview.ts`, `Learning.vue`, `Memorize.vue`, `CurrentWordSpelling.vue`, `stores/wordStore.ts`: save a bounded account-scoped round with fixed options, drafts, review intent UUIDs and local receipts. Offer resume/discard; reject corrupt/expired/foreign snapshots; refresh cannot double-score a saved result. Verify with unit and browser refresh/crash-window cases.
2. `src/components/SpeechSettings.vue`, `speech.ts`, optional `cloudSpeech.ts`, `Pronunciation.vue`; backend `SpeechController`/`SpeechService`: inspect installed voices, show usable accent/fallback and installation guidance. Optional configured TTS accepts only accessible vocabulary content, caches audio, bounds attempts and input, never exposes keys. Test disabled/missing voice/timeout/cache/quota paths.
3. Migration `018_fluxword_learning_tools.sql`; `WordToolsController`/`WordToolsService`: private override fields, favorites and reversible removal, optimistic versions, feedback UUID deduplication. Read/sync/round filters must honor removal and personal overrides. Preserve progress, shared words and other users. Provide feedback review CLI; no auto publishing.
4. `WordTools.vue`, word details, Library/BookPicker: accessible private editor, favorites/removed filters, bounded paged CSV export with formula-safe cells, restore, explicit unsubscribe action. Failed writes remain visible and retryable; only server acknowledgements show success.
5. `Statistics.vue`, `PracticeController`: recent per-kind real outcomes, latest weakness list and direct practice links; separate meaning and spelling states. Zero data shows no invented accuracy. Learning page exposes supplementary spelling after an answer; details stay below the answer.
6. Operations: PostgreSQL backup CLI and systemd sample timer; archive integrity and isolated restore verification, restrictive backup permissions and manifests. Health checks cover schedulers/database; version endpoint permits comparing packaged and running application. No remote deploy or remote scheduler activation implied.
7. Update active documentation, mark historical review as superseded, maintain canonical backend sync. Run targeted TS/Java/PostgreSQL/Python tests and real built-page browser checks including 320px and retained login characters; rebuild fixed server and desktop artifacts and verify archives.

## Validation commands

- Frontend: `npm test`, `npm run build` in `D:/Study/Project/flux-word`.
- Backend: existing `scripts/check_postgres.py` isolated-schema harness plus new Java integration cases.
- Python: targeted migration, data isolation, backup/recovery, health and release tests.
- Browser: `node tests/browser_fluxword_speech.cjs` plus new learning tools cases against actual built assets.
- Delivery: `python scripts/sync_fluxword.py --source D:/Study/Project/flux-word`, `python scripts/build_server_release.py`; `npm run desktop:build`.

## Preservation and limits

Preserve `.env`, credentials, real account/progress data, runtime and research outputs. Database changes are additive and replayable. Backups and audio are purpose-specific artifacts, not a return to JSON/SQLite/H2 business storage. A local package does not deploy the remote application. English audible output and optional paid TTS need actual voice/provider availability; report their verification boundary honestly.

## Verified outcome — 2026-12-04

All seven work items implemented. Migration 018 applied and replayed against the configured database; six existing business-table counts and content checksums remained identical. Pre-migration backup restored successfully into an isolated local PostgreSQL 18 database (24 tables); post-migration backup likewise restored successfully (28 tables). Both disposable databases were dropped, and the task-only local verification server was stopped. Private backups remain outside the source/release directory.

Frontend: 99 tests across 13 files passed and production build succeeded. Backend: 29 tests passed using disposable PostgreSQL schemas, including three speech-provider tests against a local fake service. Python: migration preservation/replay check passed; 13 release, sync, HTTP and operations tests passed. The built-page browser suite passed, including deliberate stale-checkpoint replay after an atomic scoring receipt commit, personal editor failures/conflicts, feedback retry UUID reuse, removal/restoration, export, zero-data statistics, disabled cloud speech and 320px layouts. New screenshots were visually inspected.

The actual packaged Windows application started with an isolated profile; four original login characters, word detail navigation, same-space-key opening/closing and missing-English-voice guidance passed. This device has three Chinese voices and no English voice, so audible English output was not verified. No paid TTS requests, remote app deployment or remote timer activation occurred.

Canonical and standalone backend sources/JAR are synchronized. Fixed-name server and Windows archives were rebuilt; packaged assets, archive integrity, checksums, secret exclusion and absence of legacy business database files were verified. Current validation records are in `dist/VALIDATION.json`, the standalone `release/VALIDATION.json` and `data/imports/FLUXWORD-LEARNING-TOOLS-VALIDATION.json`.
