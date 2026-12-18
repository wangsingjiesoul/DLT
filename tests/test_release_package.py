"""固定名称完整发布包、重复覆盖与失败保留原包的离线验证。"""

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts.build_server_release import build_release
from scripts.release_manifest import INCREMENTAL_SQL, RELEASE_FILES, SQL_FILES


class ReleasePackageTests(unittest.TestCase):
    def test_release_covers_routes_migrations_and_service_sources(self):
        self.assertEqual(len(RELEASE_FILES), len(set(RELEASE_FILES)))
        self.assertEqual(set(SQL_FILES), {p.name for p in Path('deploy/sql').glob('*.sql')})
        self.assertEqual(sorted(INCREMENTAL_SQL), list(INCREMENTAL_SQL))
        self.assertEqual(len(SQL_FILES), len({name.split('_')[0] for name in SQL_FILES}))
        manifest = json.loads(Path('integrations/fluxword/source-manifest.json').read_text('utf-8'))
        for source in Path('integrations/fluxword/backend/src').rglob('*.java'):
            self.assertIn(source.relative_to('integrations/fluxword').as_posix(), manifest)
        for source in Path('dlt').rglob('*.py'):
            self.assertIn(source.as_posix(), RELEASE_FILES)
        for source in Path('web').rglob('*'):
            if source.is_file() and source.suffix in {'.js', '.css', '.html', '.ico', '.svg', '.png'}:
                if source.is_relative_to('web/flux-word'):
                    self.assertIn('web/' + source.relative_to('web/flux-word').as_posix(), manifest)
                else:
                    self.assertIn(source.as_posix(), RELEASE_FILES)

    def test_fixed_archives_and_metadata_are_replaced_without_new_version_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            tar_path, zip_path = build_release(Path('.'), output)
            self.assertEqual(tar_path.name, 'dlt-server.tar.gz')
            self.assertEqual(zip_path.name, 'dlt-server.zip')
            expected = {path.name for path in output.iterdir()}
            first = zip_path.read_bytes()
            zip_path.write_bytes(b'obsolete archive')
            (output / 'LATEST-RELEASE.json').write_text('{}', encoding='utf-8')
            build_release(Path('.'), output)
            self.assertEqual(zip_path.read_bytes(), first)
            self.assertEqual({path.name for path in output.iterdir()}, expected)
            self.assertFalse(any(path.is_dir() for path in output.iterdir()))
            latest = json.loads((output / 'LATEST-RELEASE.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['zip'], 'dlt-server.zip')
            self.assertEqual(latest['tar_gz'], 'dlt-server.tar.gz')
            with zipfile.ZipFile(zip_path) as archive:
                self.assertIn('DLT/web/home/index.html', archive.namelist())
                self.assertIn('DLT/dlt/gold.py', archive.namelist())
                self.assertIn('DLT/dlt/gold_calendar.py', archive.namelist())
                for name in ('dlt/gold_history.py', 'web/gold-history.js', 'docs/gold-history-api.md',
                             'deploy/sql/001_gold_daily_prices.sql'):
                    self.assertIn('DLT/' + name, archive.namelist())
                info = json.loads(archive.read('DLT/RELEASE-INFO.json'))
                self.assertEqual(info['routes']['fluxexam'], '/flux-exam/')
                self.assertIn('020_fluxexam_tables.sql', info['incremental_migrations'])
                self.assertIn('022_fluxexam_national.sql', info['incremental_migrations'])
                self.assertIn('023_fluxexam_essays.sql',info['incremental_migrations'])
                for entry in ('scripts/import_shenlun.py','scripts/sync_shenlun.py','web/flux-exam/training.js',
                              'web/flux-exam/training.css','deploy/sql/023_fluxexam_essays.sql',
                              'integrations/fluxword/backend/src/main/java/com/fluxword/exam/TrainingController.java'):
                    self.assertIn('DLT/'+entry,archive.namelist())
                for entry in ('scripts/sync_national.py','scripts/import_national.py','deploy/fluxexam-sync.timer',
                              'deploy/fluxexam-sync.service','deploy/sql/022_fluxexam_national.sql'):
                    self.assertIn('DLT/'+entry,archive.namelist())
                self.assertIn('021_seed_fluxexam_henan.sql', info['optional_seeds'])
                self.assertIn('DLT/scripts/sync_henan.py',archive.namelist())
                self.assertIn('DLT/scripts/import_henan.py',archive.namelist())
                self.assertFalse(any('/runtime/' in n or '/candidates/' in n or 'local-preview.txt' in n
                                     for n in archive.namelist()))
                for entry in ('web/flux-exam/app.js','deploy/sql/020_fluxexam_tables.sql',
                              'deploy/sql/021_seed_fluxexam_henan.sql','scripts/import_fluxexam.py',
                              'integrations/fluxword/backend/src/main/java/com/fluxword/exam/FluxExamController.java'):
                    self.assertIn('DLT/'+entry, archive.namelist())
                self.assertIn('domestic-gold-trading-hours-only-notifications', info['features'])
                self.assertIn('gold-history-postgresql-pagination-and-close-chart', info['features'])
                self.assertNotIn('DLT/data/dlt.json', archive.namelist())
                self.assertIn('DLT/dlt/database.py',archive.namelist())
                self.assertIn('DLT/deploy/sql/006_postgres_cutover.sql',archive.namelist())
                self.assertIn('DLT/deploy/sql/007_gold_history_ingestion.sql',archive.namelist())
                self.assertIn('DLT/dlt/gold_ingestion.py',archive.namelist())
                self.assertIn('gold-daily-history-automatic-incremental-collection',info['features'])
                self.assertIn('fluxword-browser-speech-synthesis', info['features'])
                self.assertIn('fluxword-unified-editorial-ui-and-book-preview', info['features'])
                self.assertIn('fluxword-learning-preferences-and-safe-review-rounds', info['features'])
                self.assertIn('DLT/docs/fluxword-ui.md', archive.namelist())
                self.assertIn('DLT/docs/fluxword-pronunciation.md', archive.namelist())
                self.assertIn('fluxword-account-preferences-postgresql-sync', info['features'])
                self.assertIn('008_fluxword_learning_details.sql', info['incremental_migrations'])
                self.assertIn('009_seed_fluxword_details.sql', info['incremental_migrations'])
                self.assertIn('010_fluxword_example_translations.sql', info['incremental_migrations'])
                self.assertIn('011_seed_fluxword_translations.sql', info['incremental_migrations'])
                self.assertIn('012_fluxword_morphology.sql', info['incremental_migrations'])
                self.assertIn('013_seed_fluxword_morphology.sql', info['incremental_migrations'])
                self.assertIn('014_fluxword_spelling_shortcut.sql', info['incremental_migrations'])
                self.assertIn('DLT/deploy/sql/014_fluxword_spelling_shortcut.sql',archive.namelist())
                for migration in ('015_fluxword_practice_events.sql','016_seed_fluxword_additional_details.sql','017_fluxword_custom_shortcuts.sql','018_fluxword_learning_tools.sql','019_fluxword_independent_review.sql'):
                    self.assertIn(migration,info['incremental_migrations'])
                    self.assertIn('DLT/deploy/sql/'+migration,archive.namelist())
                for feature in ('fluxword-continuous-fullscreen-unified-word-reader',
                                'fluxword-classified-mistakes-offline-idempotent-practice-history',
                                'fluxword-additional-attributed-bilingual-phrase-examples'):
                    self.assertIn(feature,info['features'])
                for name in ('scripts/postgres_backup.py','scripts/review_fluxword_feedback.py','scripts/apply_fluxword_learning_tools.py','deploy/dlt-backup.timer','docs/fluxword-reliability.md','scripts/apply_fluxword_independent_review.py'):
                    self.assertIn('DLT/'+name,archive.namelist())
                self.assertIn('fluxword-resumable-rounds-and-atomic-review-receipts',info['features'])
                self.assertIn('fluxword-current-word-spelling-shortcut-and-live-error-highlighting',info['features'])
                self.assertIn('fluxword-restored-click-word-floating-easter-eggs',info['features'])
                self.assertIn('fluxword-sourced-morphology-and-chinese-morpheme-meanings',info['features'])
                self.assertIn('DLT/scripts/fluxword_morphology_catalog.py',archive.namelist())
                self.assertIn('DLT/docs/fluxword-morphology.md',archive.namelist())
                self.assertIn('DLT/integrations/fluxword/backend/src/main/java/com/fluxword/service/MorphologyService.java',archive.namelist())
                self.assertIn('fluxword-goal-sized-server-rounds-and-paged-library',info['features'])
                self.assertIn('DLT/integrations/fluxword/backend/src/main/java/com/fluxword/controller/LearningReadController.java',archive.namelist())
                self.assertIn('DLT/integrations/fluxword/backend/src/main/java/com/fluxword/controller/PreferencesController.java', archive.namelist())
                self.assertIn('DLT/deploy/sql/009_seed_fluxword_details.sql', archive.namelist())
                self.assertFalse(any('material-symbols' in n for n in archive.namelist()))
                self.assertFalse(any(n.endswith(('.sqlite3','.sqlite','.mv.db','.h2.db')) for n in archive.namelist()))
                self.assertNotIn('DLT/.env', archive.namelist())
                for line in archive.read('DLT/RELEASE-MANIFEST.sha256').decode().splitlines():
                    digest, name = line.split('  ', 1)
                    self.assertEqual(hashlib.sha256(archive.read('DLT/' + name)).hexdigest(), digest)

    def test_failed_build_preserves_existing_archives_and_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            build_release(Path('.'), output)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            with patch('scripts.build_server_release.release_payload', side_effect=ValueError('invalid source')):
                with self.assertRaises(ValueError):
                    build_release(Path('.'), output)
            self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, before)


if __name__ == '__main__':
    unittest.main()
