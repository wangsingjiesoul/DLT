"""前端独立升级不得覆盖统一站点已经迁移的数据库后端。"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.sync_fluxword import sync


class FluxwordSyncTests(unittest.TestCase):
    def test_legacy_backend_is_rejected_before_overwriting_any_server_file(self):
        with tempfile.TemporaryDirectory() as folder:
            source,target=Path(folder)/'source',Path(folder)/'target'
            (source/'dist').mkdir(parents=True); (source/'dist/index.html').write_text('new')
            config=source/'backend/src/main/resources/application.properties';config.parent.mkdir(parents=True)
            (source/'backend/pom.xml').write_text('<project/>')
            config.write_text('spring.datasource.password=${SPRING_DATASOURCE_PASSWORD:}\nspring.datasource.driver-class-name=org.h2.Driver\n')
            with self.assertRaisesRegex(ValueError,'PostgreSQL'): sync(source,target)
            self.assertFalse(target.exists())

    def test_postgres_backend_supports_required_password_environment_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            source,target=Path(folder)/'source',Path(folder)/'target'
            (source/'dist').mkdir(parents=True); (source/'dist/index.html').write_text('new')
            config=source/'backend/src/main/resources/application.properties';config.parent.mkdir(parents=True)
            (source/'backend/pom.xml').write_text('<project/>')
            config.write_bytes(b'spring.datasource.password=${SPRING_DATASOURCE_PASSWORD}\r\nspring.datasource.driver-class-name=org.postgresql.Driver\r\n')
            sync(source,target)
            self.assertEqual((target/'integrations/fluxword/backend/src/main/resources/application.properties').read_text(),config.read_text())
            manifest = target/'integrations/fluxword/source-manifest.json'
            normalized = config.read_bytes().replace(b'\r\n', b'\n')
            relative = 'backend/src/main/resources/application.properties'
            self.assertEqual((manifest.parent / relative).read_bytes(), normalized)
            self.assertEqual(json.loads(manifest.read_text())[relative], hashlib.sha256(normalized).hexdigest())
            exam = 'backend/src/main/java/com/fluxword/exam/FluxExamController.java'
            manifest.write_text(json.dumps({exam:'local'}))
            sync(source,target)
            self.assertEqual(json.loads(manifest.read_text())[exam], 'local')

    def test_frontend_only_keeps_backend_manifest_and_removes_stale_web_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / 'source', Path(folder) / 'target'
            (source / 'dist/assets').mkdir(parents=True)
            (source / 'dist/index.html').write_text('<script src="assets/new.js"></script>')
            (source / 'dist/assets/new.js').write_text('speechSynthesis')
            backend = target / 'integrations/fluxword/backend/pom.xml'
            backend.parent.mkdir(parents=True)
            backend.write_bytes(b'postgresql-backend')
            digest = hashlib.sha256(backend.read_bytes()).hexdigest()
            manifest = target / 'integrations/fluxword/source-manifest.json'
            manifest.write_text(json.dumps({'backend/pom.xml': digest, 'web/assets/old.js': 'old'}))
            old = target / 'web/flux-word/assets/old.js'
            old.parent.mkdir(parents=True)
            old.write_text('retired')
            sync(source, target, frontend_only=True)
            self.assertEqual(backend.read_bytes(), b'postgresql-backend')
            updated = json.loads(manifest.read_text())
            self.assertEqual(updated['backend/pom.xml'], digest)
            self.assertNotIn('web/assets/old.js', updated)
            self.assertFalse(old.exists())
            self.assertEqual(updated['web/assets/new.js'], hashlib.sha256(b'speechSynthesis').hexdigest())

