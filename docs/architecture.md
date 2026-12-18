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

## 按业务组织目录

从 `modules/<功能>/` 开始定位代码。功能内的后端、网页、维护工具、测试、设计记录分别放在 `backend/`、`web/`、`scripts/`、`tests/`、`docs/`。只创建实际需要的目录。

| 模块 | 主要入口 |
| --- | --- |
| [home](../modules/home/) | `web/index.html` 与 `web/app.js` 聚合四项摘要 |
| [dlt](../modules/dlt/) | `backend/api.py` 和 `backend/cli.py` 处理查询与命令，`scheduler.py` 调度，`database.py` 管理大乐透数据 |
| [gold](../modules/gold/) | `backend/api.py` 和 `backend/cli.py` 处理行情接口与采集入口，`quotes.py`、`history.py`、`ingestion.py` 分别负责报价、日线查询与采集 |
| [fluxword](../modules/fluxword/) | `backend/src/` 保存流词 Java 源码和测试，`web/` 存放独立流词项目的前端构建结果 |
| [fluxexam](../modules/fluxexam/) | `backend/src/` 下的 `com.fluxword.exam` 实现答题与计划，`scripts/` 负责试卷同步、导入和本机预览 |

## 共享入口

- `main.py` 解析 CLI 参数并组装服务。`server/config.py` 负责环境配置，`server/doctor.py` 汇总部署体检。
- `server/site.py` 登记网页路由、资源和兼容跳转。`server/web.py` 分发请求，静态资源限定在模块的 `web/` 或 `server/web/` 目录内。
- `server/database.py` 管理 Python 连接池。`server/notifications.py` 提供共用的 PushPlus 传输。
- `server/learning/pom.xml` 编译流词、知岸的 Java 源码与测试。两个模块复用流词登录和账号主键，表名前缀分别为 `fluxword_` 与 `fluxexam_`。两个模块随同一个 Java 服务发布和升级。
- 根目录 `scripts/` 放置整站发布、数据库备份和验证工具。`tests/` 保留跨模块检查及共享测试数据。`deploy/sql/` 集中保存全站有序迁移。

## 开发与发布检查

1. 新页面和静态资源登记到 `server/site.py`。模块源码、维护工具与测试登记到 `scripts/release_manifest.py`。流词构建资源由学习服务来源清单校验。
2. 在 `deploy/sql/` 新增独立编号的 SQL，按用途登记到发布清单。数据种子使用 `编号_seed_名称.sql`，测试建表时自动排除。
3. 修改 Java 文件、共用 POM 或流词网页时，更新 `server/learning/source-manifest.json` 中以项目根目录为基准的 SHA-256。同步流词时只更新流词目录下的文件，共用 POM 的依赖变动需要单独审查。
4. 配置 `DLT_TEST_DATABASE_URL` 后运行 `python scripts/check_postgres.py --all`。脚本执行 Python、Node 与 Java 检查。单独编译 Java 用 `mvn -f server/learning/pom.xml -DskipTests package`。预览服务从运行目录的 JAR 副本启动，给 Maven 留出可替换的 `target` 目录。
5. 运行 `python scripts/build_server_release.py` 生成固定文件名的两个归档。升级步骤见 [PACKAGING.md](../PACKAGING.md)。
