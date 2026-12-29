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
from server.site import ROUTES


class ReleasePackageTests(unittest.TestCase):
    def test_readme_structure(self):
        readme = Path('README.md').read_text(encoding='utf-8')
        section = readme.split('## 项目目录结构', 1)[1].split('## 按功能找代码', 1)
        tree = section[0].split('```text', 1)[1].split('```', 1)[0]
        documented = set()
        for line in tree.splitlines():
            prefix, branch, item = line.partition('── ')
            if not branch:
                continue
            name = item.split('#', 1)[0].strip()
            if len(prefix) == 1:
                parent = name
                documented.add(name)
            else:
                documented.add(parent + name)

        expected = {name.split('/')[0] + '/' for name in RELEASE_FILES if '/' in name}
        expected.update({'runtime/', 'outputs/', 'dist/', 'main.py'})
        for directory in ('modules', 'server'):
            for path in Path(directory).iterdir():
                if path.name.startswith(('.', '__')):
                    continue
                if path.is_dir() or path.suffix == '.py':
                    expected.add(path.as_posix() + ('/' if path.is_dir() else ''))
        self.assertEqual(documented, expected, '请同步更新 README.md 的项目目录结构')
        table = section[1].split('\n## ', 1)[0]
        for module, route in ROUTES.items():
            self.assertIn(f'(modules/{module}/) | `{route}`', table)

    def test_release_covers_routes_migrations_and_service_sources(self):
        self.assertEqual(len(RELEASE_FILES), len(set(RELEASE_FILES)))
        self.assertEqual(set(SQL_FILES), {p.name for p in Path('deploy/sql').glob('*.sql')})
        self.assertEqual(sorted(INCREMENTAL_SQL), list(INCREMENTAL_SQL))
        self.assertEqual(len(SQL_FILES), len({name.split('_')[0] for name in SQL_FILES}))
        manifest = json.loads(Path('server/learning/source-manifest.json').read_text('utf-8'))
        for source in Path('modules').glob('*/backend/src/**/*.java'):
            self.assertIn(source.as_posix(), manifest)
        for root in (Path('modules'), Path('server')):
            for source in root.rglob('*.py'):
                if source.name not in {'diagnose_ai_connection.py','fetch_public_rules.py'}:
                    self.assertIn(source.as_posix(), RELEASE_FILES)
        for directory in [Path('server/web'), *Path('modules').glob('*/web')]:
            for source in directory.rglob('*'):
                if source.is_file() and source.suffix in {'.js', '.css', '.html', '.ico', '.svg', '.png'}:
                    collection = manifest if directory == Path('modules/fluxword/web') else RELEASE_FILES
                    self.assertIn(source.as_posix(), collection)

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
                self.assertIn('DLT/modules/home/web/index.html', archive.namelist())
                self.assertIn('DLT/modules/gold/backend/quotes.py', archive.namelist())
                self.assertIn('DLT/modules/gold/backend/calendar.py', archive.namelist())
                for name in ('modules/gold/backend/history.py', 'modules/gold/web/gold-history.js', 'modules/gold/docs/gold-history-api.md',
                             'deploy/sql/001_gold_daily_prices.sql'):
                    self.assertIn('DLT/' + name, archive.namelist())
                info = json.loads(archive.read('DLT/RELEASE-INFO.json'))
                self.assertEqual(info['routes']['fluxexam'], '/flux-exam/')
                self.assertIn('020_fluxexam_tables.sql', info['incremental_migrations'])
                self.assertIn('022_fluxexam_national.sql', info['incremental_migrations'])
                self.assertIn('023_fluxexam_essays.sql',info['incremental_migrations'])
                for entry in ('modules/fluxexam/scripts/import_shenlun.py','modules/fluxexam/scripts/sync_shenlun.py','modules/fluxexam/web/training.js',
                              'modules/fluxexam/web/essay-storage.js','modules/fluxexam/web/essay-drafts.js',
                              'modules/fluxexam/web/training.css','modules/fluxexam/web/mock/recovery.js',
                              'modules/fluxexam/web/round-storage.js','modules/fluxexam/web/round-recovery.js',
                              'deploy/sql/023_fluxexam_essays.sql',
                              'modules/fluxexam/backend/src/main/java/com/fluxword/exam/TrainingController.java'):
                    self.assertIn('DLT/'+entry,archive.namelist())
                for entry in ('modules/fluxexam/scripts/sync_national.py','modules/fluxexam/scripts/import_national.py','deploy/fluxexam-sync.timer',
                              'deploy/fluxexam-sync.service','deploy/sql/022_fluxexam_national.sql'):
                    self.assertIn('DLT/'+entry,archive.namelist())
                self.assertIn('021_seed_fluxexam_henan.sql', info['optional_seeds'])
                self.assertIn('DLT/modules/fluxexam/scripts/sync_henan.py',archive.namelist())
                self.assertIn('DLT/modules/fluxexam/scripts/import_henan.py',archive.namelist())
                self.assertFalse(any('/runtime/' in n or '/candidates/' in n or 'local-preview.txt' in n
                                     for n in archive.namelist()))
                for entry in ('modules/fluxexam/web/app.js','deploy/sql/020_fluxexam_tables.sql',
                              'deploy/sql/021_seed_fluxexam_henan.sql','modules/fluxexam/scripts/import_fluxexam.py',
                              'modules/fluxexam/backend/src/main/java/com/fluxword/exam/FluxExamController.java'):
                    self.assertIn('DLT/'+entry, archive.namelist())
                self.assertIn('domestic-gold-trading-hours-only-notifications', info['features'])
                self.assertIn('gold-history-postgresql-pagination-and-close-chart', info['features'])
                self.assertNotIn('DLT/data/dlt.json', archive.namelist())
                self.assertIn('DLT/modules/dlt/backend/database.py',archive.namelist())
                self.assertIn('DLT/deploy/sql/006_postgres_cutover.sql',archive.namelist())
                self.assertIn('DLT/deploy/sql/007_gold_history_ingestion.sql',archive.namelist())
                self.assertIn('DLT/modules/gold/backend/ingestion.py',archive.namelist())
                self.assertIn('gold-daily-history-automatic-incremental-collection',info['features'])
                self.assertIn('fluxword-browser-speech-synthesis', info['features'])
                self.assertIn('fluxword-unified-editorial-ui-and-book-preview', info['features'])
                self.assertIn('fluxword-learning-preferences-and-safe-review-rounds', info['features'])
                self.assertIn('DLT/modules/fluxword/docs/fluxword-ui.md', archive.namelist())
                self.assertIn('DLT/modules/fluxword/docs/fluxword-pronunciation.md', archive.namelist())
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
                for name in ('scripts/postgres_backup.py','modules/fluxword/scripts/review_fluxword_feedback.py','modules/fluxword/scripts/apply_fluxword_learning_tools.py','deploy/dlt-backup.timer','modules/fluxword/docs/fluxword-reliability.md','modules/fluxword/scripts/apply_fluxword_independent_review.py'):
                    self.assertIn('DLT/'+name,archive.namelist())
                self.assertIn('fluxword-resumable-rounds-and-atomic-review-receipts',info['features'])
                self.assertIn('fluxword-current-word-spelling-shortcut-and-live-error-highlighting',info['features'])
                self.assertIn('fluxword-restored-click-word-floating-easter-eggs',info['features'])
                self.assertIn('fluxword-sourced-morphology-and-chinese-morpheme-meanings',info['features'])
                self.assertIn('DLT/modules/fluxword/scripts/fluxword_morphology_catalog.py',archive.namelist())
                self.assertIn('DLT/modules/fluxword/docs/fluxword-morphology.md',archive.namelist())
                self.assertIn('DLT/modules/fluxword/backend/src/main/java/com/fluxword/service/MorphologyService.java',archive.namelist())
                self.assertIn('fluxword-goal-sized-server-rounds-and-paged-library',info['features'])
                self.assertIn('DLT/modules/fluxword/backend/src/main/java/com/fluxword/controller/LearningReadController.java',archive.namelist())
                self.assertIn('DLT/modules/fluxword/backend/src/main/java/com/fluxword/controller/PreferencesController.java', archive.namelist())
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
