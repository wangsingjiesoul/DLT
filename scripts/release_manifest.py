"""Explicit source allowlist and ordered database inputs for releases and checks."""

from dlt.site import PUBLIC_PATHS

BASE_SQL = (
    "001_gold_daily_prices.sql",
    "002_fluxword_tables.sql",
    "003_dlt_tables.sql",
    "004_seed_dlt_data.sql",
    "005_seed_fluxword_data.sql",
)

INCREMENTAL_SQL = (
    "006_postgres_cutover.sql",
    "007_gold_history_ingestion.sql",
    "008_fluxword_learning_details.sql",
    "009_seed_fluxword_details.sql",
    "010_fluxword_example_translations.sql",
    "011_seed_fluxword_translations.sql",
    "012_fluxword_morphology.sql",
    "013_seed_fluxword_morphology.sql",
    "014_fluxword_spelling_shortcut.sql",
    "015_fluxword_practice_events.sql",
    "016_seed_fluxword_additional_details.sql",
    "017_fluxword_custom_shortcuts.sql",
    "018_fluxword_learning_tools.sql",
    "019_fluxword_independent_review.sql",
    "020_fluxexam_tables.sql",
    "022_fluxexam_national.sql",
    "023_fluxexam_essays.sql",
    "024_fluxexam_study_plans.sql",
)

OPTIONAL_SQL = (
    "021_seed_fluxexam_henan.sql",
)

SCHEMA_SQL = tuple(name for name in (*BASE_SQL, *INCREMENTAL_SQL) if "_seed_" not in name)
SQL_FILES = (*BASE_SQL, *INCREMENTAL_SQL, *OPTIONAL_SQL)
# The separately versioned FluxWord build supplies its own index and assets.
WEB_FILES = sorted({"web/" + path for path in PUBLIC_PATHS.values() if not path.startswith("flux-word/")})

SERVER = (
    ".dockerignore",
    ".env.example",
    "AGENTS.md",
    "DEPLOY.md",
    "Dockerfile",
    "PACKAGING.md",
    "README.md",
    "compose.yaml",
    "deploy/dlt-backup.service",
    "deploy/dlt-backup.timer",
    "deploy/nginx-unified.locations.conf",
    "docs/architecture.md",
    "docs/dlt-database-plan.md",
    "docs/postgres-cutover.md",
    "main.py",
    "requirements.txt",
    "scripts/build_server_release.py",
    "scripts/check_postgres.py",
    "scripts/postgres_backup.py",
    "scripts/release_manifest.py",
    "scripts/verify_postgres_cutover.py",
    "tests/__init__.py",
    "tests/fixtures.py",
    "tests/postgres_fixture.py",
    "tests/test_database_seed.py",
    "tests/test_frontend.js",
    "tests/test_postgres_cutover.py",
    "tests/test_release_package.py",
    "tests/test_site.py",
)

DLT = (
    "dlt/__init__.py",
    "dlt/admin.py",
    "dlt/ai.py",
    "dlt/ai_seeded.py",
    "dlt/automation.py",
    "dlt/config.py",
    "dlt/coverage.py",
    "dlt/data.py",
    "dlt/database.py",
    "dlt/divination_time.py",
    "dlt/journal.py",
    "dlt/journal_seed.py",
    "dlt/notifier.py",
    "dlt/predictor.py",
    "dlt/runtime.py",
    "dlt/scheduler.py",
    "dlt/site.py",
    "dlt/updater.py",
    "dlt/web.py",
    "tests/browser_admin_smoke.cjs",
    "tests/test_admin.py",
    "tests/test_ai.py",
    "tests/test_ai_seeded.py",
    "tests/test_coverage.py",
    "tests/test_data.py",
    "tests/test_notifier.py",
)

GOLD = (
    "dlt/gold.py",
    "dlt/gold_calendar.py",
    "dlt/gold_history.py",
    "dlt/gold_ingestion.py",
    "docs/gold-history-api.md",
    "docs/gold-history-ingestion.md",
    "docs/gold-history-postgres.md",
    "tests/test_gold.py",
    "tests/test_gold_history.py",
    "tests/test_gold_history_frontend.js",
    "tests/test_gold_ingestion.py",
)

FLUXWORD = (
    "docs/THIRD-PARTY-LICENSES.md",
    "docs/fluxword-learning-data.md",
    "docs/fluxword-morphology.md",
    "docs/fluxword-pronunciation.md",
    "docs/fluxword-reliability.md",
    "docs/fluxword-ui.md",
    "docs/word-library-plan.md",
    "scripts/apply_fluxword_independent_review.py",
    "scripts/apply_fluxword_learning_tools.py",
    "scripts/enrich_fluxword.py",
    "scripts/enrich_fluxword_additional_details.py",
    "scripts/enrich_fluxword_morphology.py",
    "scripts/enrich_fluxword_translations.py",
    "scripts/fluxword_morphology_catalog.py",
    "scripts/review_fluxword_feedback.py",
    "scripts/sync_fluxword.py",
    "scripts/vocabulary_source.py",
    "tests/browser_fluxword_speech.cjs",
    "tests/native_fluxword_smoke.cjs",
    "tests/test_fluxword_additional_details.py",
    "tests/test_fluxword_enrichment.py",
    "tests/test_fluxword_independent_review.py",
    "tests/test_fluxword_learning_tools.py",
    "tests/test_fluxword_morphology.py",
    "tests/test_fluxword_shortcuts.py",
    "tests/test_fluxword_translations.py",
    "tests/test_sync_fluxword.py",
)

FLUXEXAM = (
    "deploy/fluxexam-sync.service",
    "deploy/fluxexam-sync.timer",
    "docs/fluxexam.md",
    "scripts/import_fluxexam.py",
    "scripts/import_henan.py",
    "scripts/import_national.py",
    "scripts/import_shenlun.py",
    "scripts/preview_fluxexam.py",
    "scripts/sync_henan.py",
    "scripts/sync_national.py",
    "scripts/sync_shenlun.py",
    "tests/browser_fluxexam.cjs",
    "tests/browser_national.cjs",
    "tests/browser_training.cjs",
    "tests/preview_fluxexam_private.py",
    "tests/preview_training.py",
    "tests/test_fluxexam.py",
    "tests/test_henan_sync.py",
    "tests/test_national.py",
    "tests/test_shenlun.py",
)

RELEASE_FILES = (
    *SERVER, *DLT, *GOLD, *FLUXWORD, *FLUXEXAM, *WEB_FILES,
    *("deploy/sql/" + name for name in SQL_FILES),
)
