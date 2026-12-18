"""将 FluxWord 已构建网页与后端源码同步至发布目录，排除本地配置与数据库。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sync(source: Path, destination: Path, *, frontend_only: bool = False) -> None:
    source, destination = source.resolve(), destination.resolve()
    frontend = source / 'dist'
    if not (frontend / 'index.html').is_file():
        raise ValueError('请先在 FluxWord 项目运行 npm run build')
    files = {}
    if not frontend_only:
        files['backend/pom.xml'] = source / 'backend/pom.xml'
        for path in (source / 'backend/src').rglob('*'):
            if path.is_file() and path.suffix in {'.java', '.properties', '.csv'}:
                files[path.relative_to(source).as_posix()] = path
    web_files = [p for p in frontend.rglob('*') if p.is_file()]
    for path in web_files:
        name = path.relative_to(frontend).as_posix()
        if name != 'index.html' and not name.startswith(('assets/', 'icons/')):
            continue
        files['web/' + name] = path
    # 只允许默认配置中的密码环境变量占位符，拒绝误打包原始本机密码。
    if not frontend_only:
        properties = (source / 'backend/src/main/resources/application.properties').read_text(encoding='utf-8')
        if not any(value in properties for value in (
                'spring.datasource.password=${SPRING_DATASOURCE_PASSWORD:}',
                'spring.datasource.password=${SPRING_DATASOURCE_PASSWORD}')):
            raise ValueError('后端默认配置包含非标准密码设置，请先改为环境变量')
        if 'spring.datasource.driver-class-name=org.postgresql.Driver' not in properties:
            raise ValueError('统一站点仅接受 PostgreSQL 后端；禁止重新引入旧文件数据库或 MySQL 配置')
    expected_web = set()
    target_backend = destination / 'integrations/fluxword'
    # 独立网页升级保留统一站点的 PostgreSQL 后端及其校验记录。
    manifest_path = target_backend / 'source-manifest.json'
    preserved = {}
    if frontend_only:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        preserved = {name: digest for name, digest in manifest.items() if not name.startswith('web/')}
    elif manifest_path.exists():
        # The unified site owns the exam controller; upstream FluxWord does not ship it.
        exam = ('backend/src/main/java/com/fluxword/exam/', 'backend/src/test/java/com/fluxword/exam/')
        if any(name.startswith(exam) for name in files):
            raise ValueError('上游源码与统一站点的公考模块冲突')
        preserved = {name: digest for name, digest in json.loads(manifest_path.read_text('utf-8')).items()
                     if name.startswith(exam)}
    manifest = dict(preserved)
    for name, path in sorted(files.items()):
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError('拒绝链接到项目外的文件')
        if name.startswith('web/'):
            target = destination / 'web/flux-word' / name.removeprefix('web/')
            expected_web.add(target)
        else:
            target = target_backend / name
        target.parent.mkdir(parents=True, exist_ok=True)
        content = path.read_bytes()
        if name.startswith('backend/') and path.suffix in {'.java', '.properties', '.xml'}:
            content = content.replace(b'\r\n', b'\n')
        target.write_bytes(content)
        manifest[name] = hashlib.sha256(content).hexdigest()
    # 只清理当前生成目录内的旧哈希资源，不涉及源码和运行数据。
    web_target = (destination / 'web/flux-word').resolve()
    for path in web_target.rglob('*'):
        if path.is_file() and path not in expected_web:
            path.unlink()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8', newline='\n')
    print(f'FluxWord 同步完成：{len(files)} 个文件')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--frontend-only', action='store_true', help='只更新网页，保留统一站点后端')
    args = parser.parse_args()
    sync(args.source, Path(__file__).resolve().parents[1], frontend_only=args.frontend_only)
