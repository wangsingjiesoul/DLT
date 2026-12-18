"""以固定名称构建完整源码包，验证后替换当前发布文件。"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import tarfile
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


RELEASE_NAME = "dlt-server"
RELEASE_FILES = (
    '.dockerignore',
    '.env.example',
    'AGENTS.md',
    'Dockerfile',
    'README.md',
    'PACKAGING.md',
    'DEPLOY.md',
    'compose.yaml',
    'main.py',
    'requirements.txt',
    'deploy/nginx-unified.locations.conf',
    'docs/gold-history-api.md',
    'docs/gold-history-postgres.md',
    'docs/gold-history-ingestion.md',
    'docs/word-library-plan.md',
    'docs/fluxword-pronunciation.md',
    'docs/fluxword-ui.md',
    'docs/dlt-database-plan.md',
    'docs/postgres-cutover.md',
    'dlt/__init__.py',
    'dlt/admin.py',
    'dlt/ai.py',
    'dlt/ai_seeded.py',
    'dlt/automation.py',
    'dlt/coverage.py',
    'dlt/data.py',
    'dlt/database.py',
    'dlt/divination_time.py',
    'dlt/gold.py',
    'dlt/gold_calendar.py',
    'dlt/gold_history.py',
    'dlt/gold_ingestion.py',
    'dlt/journal.py',
    'dlt/journal_seed.py',
    'dlt/notifier.py',
    'dlt/predictor.py',
    'dlt/runtime.py',
    'dlt/updater.py',
    'dlt/web.py',
    'deploy/sql/001_gold_daily_prices.sql',
    'deploy/sql/002_fluxword_tables.sql',
    'deploy/sql/003_dlt_tables.sql',
    'deploy/sql/004_seed_dlt_data.sql',
    'deploy/sql/005_seed_fluxword_data.sql',
    'deploy/sql/006_postgres_cutover.sql',
    'deploy/sql/007_gold_history_ingestion.sql',
    'deploy/sql/008_fluxword_learning_details.sql',
    'deploy/sql/009_seed_fluxword_details.sql',
    'deploy/sql/010_fluxword_example_translations.sql',
    'deploy/sql/011_seed_fluxword_translations.sql',
    'deploy/sql/012_fluxword_morphology.sql',
    'deploy/sql/013_seed_fluxword_morphology.sql',
    'deploy/sql/014_fluxword_spelling_shortcut.sql',
    'deploy/sql/015_fluxword_practice_events.sql',
    'deploy/sql/016_seed_fluxword_additional_details.sql',
    'deploy/sql/017_fluxword_custom_shortcuts.sql',
    'tests/test_fluxword_shortcuts.py',
    'scripts/enrich_fluxword_additional_details.py',
    'tests/test_fluxword_additional_details.py',
    'scripts/enrich_fluxword_morphology.py',
    'scripts/fluxword_morphology_catalog.py',
    'tests/test_fluxword_morphology.py',
    'docs/fluxword-morphology.md',
    'scripts/enrich_fluxword.py',
    'scripts/enrich_fluxword_translations.py',
    'tests/test_fluxword_enrichment.py',
    'tests/test_fluxword_translations.py',
    'docs/fluxword-learning-data.md',
    'scripts/build_server_release.py',
    'scripts/sync_fluxword.py',
    'scripts/vocabulary_source.py',
    'scripts/verify_postgres_cutover.py',
    'scripts/check_postgres.py',
    'tests/__init__.py',
    'tests/browser_admin_smoke.cjs',
    'tests/browser_fluxword_speech.cjs',
    'tests/native_fluxword_smoke.cjs',
    'tests/fixtures.py',
    'tests/postgres_fixture.py',
    'tests/test_ai.py',
    'tests/test_ai_seeded.py',
    'tests/test_coverage.py',
    'tests/test_data.py',
    'tests/test_database_seed.py',
    'tests/test_frontend.js',
    'tests/test_gold.py',
    'tests/test_gold_history.py',
    'tests/test_gold_ingestion.py',
    'tests/test_gold_history_frontend.js',
    'tests/test_notifier.py',
    'tests/test_postgres_cutover.py',
    'tests/test_release_package.py',
    'tests/test_site.py',
    'tests/test_sync_fluxword.py',
    'web/admin.js',
    'web/app.js',
    'web/favicon.ico',
    'web/favicon.svg',
    'web/gold-history.js',
    'web/gold.html',
    'web/gold.js',
    'web/home/app.js',
    'web/home/favicon.svg',
    'web/home/index.html',
    'web/home/style.css',
    'web/index.html',
    'web/journal.js',
    'web/styles.css',
)
RELEASE_FILES += ('docs/THIRD-PARTY-LICENSES.md','tests/test_admin.py')
RELEASE_FILES += ('deploy/sql/018_fluxword_learning_tools.sql', 'scripts/postgres_backup.py',
                  'scripts/apply_fluxword_learning_tools.py', 'scripts/review_fluxword_feedback.py',
                  'deploy/dlt-backup.service', 'deploy/dlt-backup.timer',
                  'docs/fluxword-reliability.md', 'tests/test_fluxword_learning_tools.py')
RELEASE_FILES += ('deploy/sql/019_fluxword_independent_review.sql',
                  'scripts/apply_fluxword_independent_review.py', 'tests/test_fluxword_independent_review.py')
RELEASE_FILES += ('deploy/sql/020_fluxexam_tables.sql', 'deploy/sql/021_seed_fluxexam_henan.sql',
                  'web/flux-exam/index.html', 'web/flux-exam/app.js', 'web/flux-exam/style.css',
                  'web/flux-exam/icons.svg', 'scripts/import_fluxexam.py', 'docs/fluxexam.md',
                  'tests/test_fluxexam.py', 'tests/browser_fluxexam.cjs', 'scripts/preview_fluxexam.py')
RELEASE_FILES += ('scripts/sync_henan.py', 'scripts/import_henan.py', 'tests/test_henan_sync.py')
RELEASE_FILES += ('deploy/sql/022_fluxexam_national.sql','scripts/sync_national.py','scripts/import_national.py',
                  'tests/test_national.py','tests/browser_national.cjs','deploy/fluxexam-sync.timer','deploy/fluxexam-sync.service')
RELEASE_FILES += ('deploy/sql/023_fluxexam_essays.sql','scripts/sync_shenlun.py','scripts/import_shenlun.py',
                  'web/flux-exam/training.js','web/flux-exam/training.css','tests/browser_training.cjs',
                  'tests/test_shenlun.py','tests/preview_training.py','tests/preview_fluxexam_private.py')
FEATURES = [
    "homepage-daily-learning-draw-and-gold-overview",
    "fluxexam-adaptive-practice-by-accuracy-and-time",
    "fluxexam-random-up-to-200-questions-with-lazy-content-batches",
    "fluxexam-essay-drafts-references-optional-ai-review",
    "fluxexam-random-multi-region-category-and-timed-answer-history",
    "fluxexam-national-private-deduplication-illustrated-practice-and-weekly-review",
    "fluxexam-henan-incremental-study-archive-and-private-import",
    "fluxexam-category-and-knowledge-point-library-with-cross-paper-review",
    "fluxexam-henan-practice-private-imports-and-account-review",
    "fluxword-independent-round-recovery-per-tab-and-book",
    "fluxword-spelling-recovery-honors-committed-scores-and-open-input",
    "fluxword-shared-learning-cache-with-cross-tab-write-coordination",
    "fluxword-immediate-difficulty-refresh-after-practice-recovery",
    "fluxword-refresh-daily-goal-after-syncing-newly-queued-scores",
    "fluxword-retained-practice-recovery-with-persisted-confirmations",
    "fluxword-book-preview-cross-page-neighbors-on-detail-failure",
    "fluxword-throttled-background-refresh-and-machine-rejected-answer-isolation",
    "fluxword-durable-batched-single-flight-practice-sync-and-payload-conflicts",
    "fluxword-validated-long-note-drafts-and-accurate-sync-status",
    "fluxword-independent-skill-schedules-and-bounded-round-reinforcement",
    "fluxword-targeted-weakness-practice-and-private-note-draft-conflicts",
    "fluxword-resumable-rounds-and-atomic-review-receipts",
    "fluxword-private-notes-favorites-removal-and-safe-csv-export",
    "fluxword-private-idempotent-editorial-feedback",
    "fluxword-independent-meaning-and-spelling-insights",
    "fluxword-voice-diagnostics-and-optional-quota-controlled-ai-speech",
    "postgresql-backup-isolated-restore-and-service-version-health",
    "fluxword-continuous-fullscreen-unified-word-reader",
    "fluxword-classified-mistakes-offline-idempotent-practice-history",
    "fluxword-additional-attributed-bilingual-phrase-examples",
    "fluxword-on-demand-book-word-detail-with-return-position",
    "fluxword-restored-click-word-floating-easter-eggs",
    "fluxword-current-word-spelling-shortcut-and-live-error-highlighting",
    "fluxword-custom-open-close-and-navigation-shortcuts",
    "fluxword-review-history-without-duplicate-grading",
    "fluxword-choice-options-preserve-part-of-speech",
    "fluxword-hidden-empty-morphology-and-speech-timeout-recovery",
    "fluxword-coloured-morphemes-in-word-headings",
    "fluxword-capped-daily-goals-and-remaining-rounds",
    "fluxword-inline-word-and-example-svg-speech-controls",
    "fluxword-choice-review-with-answer-feedback",
    "fluxword-global-pronunciation-settings-and-preview",
    "fluxword-sourced-morphology-and-chinese-morpheme-meanings",
    "fluxword-goal-sized-server-rounds-and-paged-library",
    "fluxword-linked-chinese-example-translations",
    "fluxword-book-scoped-study-and-shared-mastery",
    "fluxword-account-preferences-postgresql-sync",
    "fluxword-phonetics-and-licensed-examples",
    "fluxword-complete-bilingual-ui-and-svg-icons",
    "fluxword-unified-editorial-ui-and-book-preview",
    "fluxword-learning-preferences-and-safe-review-rounds",
    "fluxword-original-interactive-login-characters",
    "fluxword-browser-speech-synthesis",
    "gold-daily-history-automatic-incremental-collection",
    "postgresql-only-business-storage", "fluxword-shared-books-and-user-progress", "gold-candlestick-zoom",
    "fluxword-web-desktop-shared-learning",
    "fluxword-meaning-to-word-spelling-practice",
    "integrated-homepage", "dlt-and-gold-navigation", "separate-gold-page",
    "international-and-domestic-gold", "hourly-wechat", "dice-favicon",
    "domestic-gold-price-notification-title",
    "domestic-gold-trading-hours-only-notifications",
    "gold-history-postgresql-pagination-and-close-chart",
]
ROUTES = {"home": "/", "dlt": "/dlt/", "gold": "/gold/", "fluxword": "/flux-word/", "fluxexam": "/flux-exam/"}


def _fluxword_files(root: Path) -> tuple[str, ...]:
    """构建产物按来源清单取文件，拒绝数据库、额外配置及未知资源。"""
    manifest_name = "integrations/fluxword/source-manifest.json"
    manifest_path = root / manifest_name
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    names = [manifest_name, "integrations/fluxword/Dockerfile"]
    for source, digest in sorted(manifest.items()):
        parts = Path(source).parts
        if ".." in parts or "\\" in source or Path(source).is_absolute():
            raise ValueError("FluxWord 来源路径无效")
        if source.startswith("web/"):
            asset = source.removeprefix("web/")
            if asset != "index.html" and not (
                    asset.startswith(("assets/", "icons/")) and Path(asset).suffix.lower() in
                    {".js", ".css", ".png", ".svg", ".ico", ".woff", ".woff2", ".ttf"}):
                raise ValueError("FluxWord 网页资源不在允许范围")
            name = "web/flux-word/" + asset
        elif (source == "backend/pom.xml" or
              (source.startswith("backend/src/") and source.endswith(".java")) or
              source in {"backend/src/main/resources/application.properties",
                         "backend/src/main/resources/application-standalone.properties",
                         "backend/src/main/resources/data/ecdict.csv"}):
            name = "integrations/fluxword/" + source
        else:
            raise ValueError("FluxWord 后端资源不在允许范围")
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("FluxWord 来源清单与文件不一致，请重新同步")
        names.append(name)
    if "web/flux-word/index.html" not in names:
        raise ValueError("FluxWord 网页未构建")
    return tuple(names)


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _manifest(payload) -> bytes:
    return "".join(f"{hashlib.sha256(body).hexdigest()}  {name}\n"
                   for name, body in sorted(payload.items())).encode("utf-8")


def release_payload(root: Path) -> dict[str, bytes]:
    """显式白名单防止旧归档、私有配置及运行记录进入部署包。"""
    root = root.resolve()
    payload = {}
    source_files = (*RELEASE_FILES, *_fluxword_files(root))
    for name in source_files:
        path = root / name
        if (path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file()
                or name.startswith(("runtime/", "dist/", "outputs/", ".git/", ".venv/"))
                or (name.startswith(".env") and name != ".env.example")):
            raise ValueError(f"发布文件缺失或不安全: {name}")
        payload[name] = path.read_bytes()

    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    payload["RELEASE-INFO.json"] = _json_bytes({
        "release": RELEASE_NAME, "date": today, "policy": "ai_seeded",
        "features": FEATURES, "routes": ROUTES, "source_only": True,
        "contains_secrets": False,
        "storage": "postgresql-only", "requires_incremental_migration": "023_fluxexam_essays.sql",
        "incremental_migrations": ["006_postgres_cutover.sql", "007_gold_history_ingestion.sql", "008_fluxword_learning_details.sql", "009_seed_fluxword_details.sql", "010_fluxword_example_translations.sql", "011_seed_fluxword_translations.sql", "012_fluxword_morphology.sql", "013_seed_fluxword_morphology.sql", "014_fluxword_spelling_shortcut.sql", "015_fluxword_practice_events.sql", "016_seed_fluxword_additional_details.sql", "017_fluxword_custom_shortcuts.sql", "018_fluxword_learning_tools.sql", "019_fluxword_independent_review.sql", "020_fluxexam_tables.sql", "022_fluxexam_national.sql", "023_fluxexam_essays.sql"],
        "optional_seeds": ["021_seed_fluxexam_henan.sql"],
        "gold_default_source": "sina", "gold_api_optional": True,
        "nginx_migration_required_for_old_sites": True,
    })
    payload["START-HERE.md"] = payload["PACKAGING.md"]
    payload["RELEASE-CODE.sha256"] = _manifest(
        {name: body for name, body in payload.items()
         if name in source_files and not name.startswith("data/")})
    payload["RELEASE-MANIFEST.sha256"] = _manifest(payload)

    # 只在内存中检查私有值，不把密钥或命中内容写进日志与产物。
    env_path = root / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            match = re.match(r"^\s*(?:export\s+)?([A-Z_]*(?:KEY|TOKEN|SECRET|PASSWORD))\s*=\s*(.*)$", line)
            if not match:
                continue
            value = match[2].strip().strip("\"'")
            if len(value) >= 8 and any(value.encode() in body for body in payload.values()):
                raise ValueError("发布包命中真实敏感值，保留原发布文件")
    return payload


def _write_archives(payload, folder):
    tar_path = folder / f"{RELEASE_NAME}.tar.gz"
    zip_path = folder / f"{RELEASE_NAME}.zip"
    with tar_path.open("xb") as target, gzip.GzipFile(
            filename="", mode="wb", fileobj=target, mtime=0) as stream:
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, body in sorted(payload.items()):
                item = tarfile.TarInfo(f"DLT/{name}")
                item.size, item.mode = len(body), 0o644
                archive.addfile(item, io.BytesIO(body))
    with zipfile.ZipFile(zip_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted(payload.items()):
            item = zipfile.ZipInfo(f"DLT/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, body, compress_type=zipfile.ZIP_DEFLATED)
    return tar_path, zip_path


def _verify_archives(payload, tar_path, zip_path):
    with zipfile.ZipFile(zip_path) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP 归档校验失败")
        zip_files = {name.removeprefix("DLT/"): archive.read(name)
                     for name in archive.namelist()}
    with tarfile.open(tar_path, "r:gz") as archive:
        tar_files = {item.name.removeprefix("DLT/"): archive.extractfile(item).read()
                     for item in archive.getmembers() if item.isfile()}
    if payload != zip_files or payload != tar_files:
        raise ValueError("归档内容与当前源码不一致，保留原发布文件")
    for line in payload["RELEASE-MANIFEST.sha256"].decode().splitlines():
        digest, name = line.split("  ", 1)
        if hashlib.sha256(zip_files[name]).hexdigest() != digest:
            raise ValueError("包内文件摘要不一致，保留原发布文件")


def build_release(root: Path, output_dir: Path) -> tuple[Path, Path]:
    """先构建和验证，成功后覆盖同名文件；失败时保留当前交付包。"""
    payload = release_payload(root)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    info = json.loads(payload["RELEASE-INFO.json"])
    with tempfile.TemporaryDirectory(prefix=".dlt-release-", dir=output_dir) as temporary:
        staged = Path(temporary)
        tar_path, zip_path = _write_archives(payload, staged)
        _verify_archives(payload, tar_path, zip_path)
        (staged / "上传与部署.md").write_bytes(payload["START-HERE.md"])
        (staged / "SHA256SUMS").write_bytes(_manifest(
            {path.name: path.read_bytes() for path in (tar_path, zip_path)}))
        (staged / "VALIDATION.json").write_bytes(_json_bytes({
            "date": info["date"],
            "package": {
                "file_count": len(payload), "zip_tar_content_equal": True,
                "current_source_bytes_verified": True, "all_manifest_hashes_verified": True,
                "private_value_scan_passed": True, "no_live_env_or_runtime": True,
            },
            "production": {"deployed": False, "notifications_sent": False},
        }))
        (staged / "LATEST-RELEASE.json").write_bytes(_json_bytes({
            "date": info["date"], "policy": "ai_seeded", "features": FEATURES, "routes": ROUTES,
            "directory": ".", "zip": f"{RELEASE_NAME}.zip",
            "tar_gz": f"{RELEASE_NAME}.tar.gz", "instructions": "上传与部署.md",
        }))
        # 最后更新指向；所有文件固定名称，不产生按日期分开的发布目录。
        for name in (tar_path.name, zip_path.name, "上传与部署.md", "SHA256SUMS",
                     "VALIDATION.json", "LATEST-RELEASE.json"):
            (staged / name).replace(output_dir / name)
    return output_dir / f"{RELEASE_NAME}.tar.gz", output_dir / f"{RELEASE_NAME}.zip"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project = Path(__file__).resolve().parents[1]
    parser.add_argument("--output", type=Path, default=project / "dist")
    args = parser.parse_args()
    for path in build_release(project, args.output):
        print(f"{path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
