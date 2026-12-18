# PostgreSQL 完整切换与旧存储清理 Implementation Plan

**Goal:** DLT、FluxWord、黄金业务全部使用用户已建立的 PostgreSQL，验证后删除工作区旧业务 JSON、SQLite、H2 文件与废弃运行入口，并交付固定名称发布包。

**Architecture:** 统一 PostgreSQL 配置；DLT 使用参数化仓储、会话级任务锁、短事务名额领取及不可变预测账本；FluxWord 使用已有共享词典/用户进度模型，通过保持兼容的同步接口接入。文件仅用于密钥、日志、导出和独立恢复归档，服务无文件数据库回退。

**Tech Stack:** Python 3.11 / psycopg、Spring Boot 3 / PostgreSQL JDBC、原生网页、PostgreSQL 18。

## 执行顺序

1. 盘点并备份 `data/`、`runtime/` 与发现的 H2 数据，核对已有 PostgreSQL 导入记录；保留凭据与 JWT/管理令牌。
2. 新建 `dlt/database.py`，实现开奖、结构化次数/通知状态、通用运行状态和 PostgreSQL 任务锁；改造 `data.py`、`runtime.py`、`automation.py`、`updater.py`、`admin.py` 和 `main.py`，禁止生产文件回退。
3. 改造 `dlt/journal.py`，直接使用三个不可变 PostgreSQL 表，保留原 body/checksum、版本、时间和事前标记；黄金小时领取迁入独立 PostgreSQL 表。
4. 改造 FluxWord PostgreSQL 驱动、实体与学习同步服务，使用 `fluxword_users`、共享词典、用户进度和学习事件；增加词书列表/分页查询/订阅接口。确认旧数据源存在与否；有记录必须先迁移原密码哈希及复习数据。
5. 添加必要的增量 SQL 与迁移验证脚本，在隔离数据库环境验证并发锁、次数持久化、账本不可变、用户隔离、幂等同步和无文件数据库生成。
6. 统一应用配置、启动检查和 Compose；移除旧策略运行入口、无引用旧实现、H2/MySQL 驱动及示例词库初始化器；保留当前 AI 先验生成所需公共算法和真实历史。
7. 核对数据库与备份后，删除已迁移的工作区旧业务数据文件；恢复归档在发布目录外。清理发布清单和过期说明，更新 `PACKAGING.md`、迁移状态与操作说明。
8. 运行相关 Python、Node、Java 检查，真实数据库只读 API 与学习接口烟测；不调用付费 AI、不发送通知。使用 `python scripts/build_server_release.py` 覆盖 `dist/dlt-server.zip`、`dist/dlt-server.tar.gz`，验证无旧数据文件或密钥，记录完成及未部署状态。

## 验收

- 服务在旧数据文件不存在时从 PostgreSQL 提供开奖、留档、词书及学习同步。
- DB 不可用时明确报错，不新建 JSON/SQLite/H2 或静默使用旧数据。
- 三次调用上限、十分钟冷却、并发互斥、通知成功标记、原始账本 SHA256 和个人数据不丢失。
- 交付说明列出实际迁移、删除、测试和发布结果；远程环境不可访问时明确列出边界，不宣称已部署。
