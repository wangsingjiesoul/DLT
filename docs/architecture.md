# 系统架构

```mermaid
flowchart LR
    browser[站点与学习客户端] --> proxy[Nginx]
    proxy -->|页面及 /api/| python[Python 站点服务]
    proxy -->|/flux-word/api/| java[Java 学习服务]
    python --> games[大乐透与黄金]
    java --> learning[流词与知岸]
    games --> db[(PostgreSQL)]
    learning --> db
```

## 模块边界

| 入口 | 职责 |
| --- | --- |
| `main.py` | 组装 CLI、服务与任务。维护脚本通过 `dlt/config.py` 读取配置 |
| `dlt/scheduler.py` | 解析开奖调度时间、星期和重试间隔，调用自动任务 |
| `dlt/site.py` | 页面路由、兼容跳转、静态资源映射、响应安全头 |
| `dlt/web.py` | HTTP 请求处理，公开只读接口与管理端口分离 |
| `integrations/fluxword/backend` | 流词认证、词库与学习。统一站点维护 `com.fluxword.exam` 下的知岸实现与测试 |
| `web/flux-word` | 由 `scripts/sync_fluxword.py` 同步构建结果及来源摘要 |
| `scripts/release_manifest.py` | 模块文件清单、SQL 顺序、可选种子及测试建表清单 |

## 设计决策 · 服务内按业务拆分

流词与知岸共享登录、授权和 PostgreSQL 用户主键，数据分别使用 `fluxword_` 和 `fluxexam_` 前缀。两者共同部署，跨模块改动可以在同一个测试库里验证。代价是 Java 服务升级会同时影响两个学习模块。首页分项读取摘要，单个接口失败时其他入口仍可使用。

## 开发与发布检查

1. 新增页面或静态资源时更新 `dlt/site.py` 的 `PAGES`。发布脚本据此收集文件。流词构建资源由来源清单管理。
2. 在 `deploy/sql` 新增独立编号的 SQL，登记到 `scripts/release_manifest.py`。数据种子使用 `编号_seed_名称.sql`，结构测试自动排除种子。只在测试专用 schema 内执行建表检查。
3. 知岸 Java 源码或测试变更需要更新 `integrations/fluxword/source-manifest.json` 中相应文件的 SHA-256。Java 文本采用 LF，流词网页按构建原始字节核验。
4. 设置 `DLT_TEST_DATABASE_URL`，运行 `python scripts/check_postgres.py --all`。依次执行 Python、Node 和 Java 检查，其中 Python 测试在临时目录验证发布包。
5. 使用 `python scripts/build_server_release.py` 生成固定名称的两个归档。预览服务从运行目录的 JAR 副本启动，给 Maven 留出可替换的 `target` 目录。

当前实现与迁移状态见 [PostgreSQL 切换记录](postgres-cutover.md)，部署见 [PACKAGING.md](../PACKAGING.md)。
