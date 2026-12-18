# PostgreSQL 连接与建表排障记录

记录日期：2026-12-03。根据本次服务器命令输出、SSH 日志、客户端报错与连接成功截图整理。用户确认最终由 Navicat Premium 15 升级到 Navicat Premium 18，并使用内置 SSH；后续常规页和 SSH 页截图均显示连接成功，表截图已显示 `gold_daily_prices` 及其字段。DBeaver 是排查期间尝试过的客户端。

## 连接环境

正式使用的连接路径：

```text
本机 Navicat Premium 18
  → SSH 跳板机 39.105.214.250:22
  → 数据库服务器 47.110.62.228:5432
  → PostgreSQL 容器 172.18.0.2:5432
```

| 项目 | 本次配置 |
| --- | --- |
| 最终客户端 | Navicat Premium 18；用户确认由 Premium 15 升级 |
| 数据库服务器 | `47.110.62.228` |
| 数据库端口 | `5432` |
| 数据库名 / 数据库账号 | 均为 `susoul` |
| PostgreSQL 部署 | Docker；截图中的镜像为 `postgres:18.6-alpine` |
| 容器名称 | `1Panel-postgresql-Z7ko` |
| 当前容器地址 | `172.18.0.2` |
| SSH 跳板机 | `39.105.214.250:22` |
| SSH 账号 | `root` |
| 本机私钥文件 | `D:\ali\_susoul.pem` |

数据库密码使用现有密码。SSH 登录使用私钥；如果私钥设有密码，再填写对应通行短语。

## 问题与解决结果

| 现象 | 查明的原因 | 解决方式与验证结果 |
| --- | --- | --- |
| 跳板机连接 `47.110.62.228:5432`，约 5 秒后超时 | 数据库服务器的 `DOCKER-USER` 链先经过 `ufw-user-forward`，其中未放行跳板机；后续规则丢弃发往容器网段的新连接 | 添加指定来源、容器地址和端口的 UFW 转发规则；之后从跳板机连接成功，耗时约 0.03 秒，并收到 PostgreSQL 协议响应 |
| `tcpdump: command not found` | 服务器未安装抓包工具 | 本次改用已有的 `iptables` 查看过滤规则和 NAT 映射，没有依赖安装抓包工具完成定位 |
| Navicat 报 `No supported authentication methods available (server sent: publickey)` | 本机运行 Navicat 15.0；服务器日志明确拒绝客户端使用的 `ssh-rsa` 签名 | Windows OpenSSH 使用同一私钥可登录；曾通过本地 SSH 隧道使 Navicat 测试连接成功。最终升级到 Navicat Premium 18，用户说明及后续截图已确认内置 SSH 连接成功 |
| Navicat 打开数据库时报 `column "datlastsysoid" does not exist` | 旧客户端查询了 PostgreSQL 15 起移除的系统字段，与服务器版本不兼容 | 最终处理方式是由 Navicat Premium 15 升级到 Navicat Premium 18；DBeaver 仅作为排查期间的替代客户端 |
| DBeaver 报 `database "47.110.62.228_susoul" does not exist` | 将连接名称填进了“数据库”字段 | 数据库改为 `susoul`；连接名称可自定义为 `47.110.62.228_susoul` |
| 建表报 `permission denied for schema public` | `susoul` 账号缺少在 `public` 模式创建对象的权限 | 在目标库使用容器初始化管理员账号授予 `USAGE, CREATE`；用户终端已返回 `GRANT` |
| 服务器终端报 `bash: ROLLBACK: command not found` | 将 SQL 输入到 Linux Shell | 切回数据库客户端原来的 SQL 编辑器和连接，执行 `ROLLBACK;`，结束失败事务后重试建表 |

## 网络超时的关键证据与修复

本次已核实：

- 阿里云轻量应用服务器控制台截图显示：数据库服务器的 TCP `1/65535`、来源 `0.0.0.0/0` 已启用，覆盖 `5432`。本次实际修复没有添加云防火墙规则。
- Docker 已发布 `0.0.0.0:5432`，NAT 将该端口映射到 `172.18.0.2:5432`。
- 普通入站链虽已有来源 `39.105.214.250`、目标端口 `5432` 的允许规则，但 Docker 转发链仍会拦截这条连接。
- 修复转发规则后，跳板机到数据库的 TCP 连接与 PostgreSQL 响应均已验证成功。

在 **数据库服务器 `47.110.62.228` 的 Linux 终端**执行的修复命令：

```bash
sudo ufw route allow proto tcp from 39.105.214.250 to 172.18.0.2 port 5432
```

这条规则对应当前容器地址。重建容器后如果地址变化，需要同步调整。

当时用于查看规则的命令：

```bash
sudo iptables -nvL
sudo iptables -t nat -nvL
```

本次还确认过 `pg_hba.conf` 修改与网络超时的关系：认证规则通常通过重载生效；TCP 握手超时发生在数据库认证之前，单纯重载认证规则未解决本次超时。用户此前已对 PostgreSQL 容器发送过 HUP 信号，之后连接仍超时，最终通过 UFW 转发规则修复。

## Navicat Premium 18 的连接配置

以下为最终使用的内置 SSH 配置；用户确认客户端已升级到 Navicat Premium 18，后续常规页与 SSH 页的截图均显示测试连接成功。排查期间 `127.0.0.1:15432` 的截图属于临时外部隧道，不是最终配置。

### “常规”页：数据库连接

| 字段 | 输入内容 |
| --- | --- |
| 主机 | `47.110.62.228` |
| 端口 | `5432` |
| 初始数据库 | `susoul` |
| 用户名 | `susoul` |
| 密码 | 现有数据库密码 |

### “SSH”页：跳板机登录

在“SSH”页启用“使用 SSH 通道”。

| 字段 | 输入内容 |
| --- | --- |
| SSH 主机 | `39.105.214.250` |
| SSH 端口 | `22` |
| SSH 用户名 | `root` |
| 验证方式 | 公钥 / Public Key |
| 私钥文件 | `D:\ali\_susoul.pem` |
| 通行短语 | 私钥设有密码时填写，否则留空 |

填写后测试连接并保存。该方式由 Navicat 管理隧道。

排查期间也尝试过 DBeaver；其“主要”页的数据库字段同样填写 `susoul`，SSH 使用同一跳板机和私钥。它在本文中保留为历史排查记录。

### 本次使用过的临时本地隧道

为排查 Navicat 的 SSH 认证问题，本次曾将数据库映射到本机 `127.0.0.1:15432`，并验证 Navicat“测试连接”成功。

需要复现时，可在本机 PowerShell 运行下面命令，并保持该窗口运行：

```powershell
ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -i 'D:\ali\_susoul.pem' -L 127.0.0.1:15432:47.110.62.228:5432 root@39.105.214.250
```

此时客户端使用主机 `127.0.0.1`、端口 `15432`，数据库和账号均为 `susoul`，由外部 SSH 命令提供隧道。客户端内置 SSH 配置关闭，避免两套连接方式混用。

该路径已验证的结果是本地端口可收到 PostgreSQL 响应，且 Navicat 测试连接成功。Navicat 15 的系统字段兼容问题单独通过客户端升级处理，用户已确认升级到 Navicat Premium 18。

## 建表权限的修复

遇到的报错：

```text
ERROR: permission denied for schema public
```

在 **数据库服务器 `47.110.62.228` 的 Linux 终端**执行以下命令：

```bash
sudo docker exec 1Panel-postgresql-Z7ko sh -c 'psql -U "${POSTGRES_USER:-postgres}" -d susoul -v ON_ERROR_STOP=1 -c "GRANT USAGE, CREATE ON SCHEMA public TO susoul;"'
```

命令使用容器初始化的数据库管理员账号，在 `susoul` 数据库中授予指定模式权限。本次用户执行后已看到：

```text
GRANT
```

## 建表失败后的事务恢复与重试

以下步骤在 **数据库客户端原来运行建表脚本的 SQL 编辑器和连接**中执行：

1. 单独选中并执行下面的 SQL，结束刚才失败的事务：

   ```sql
   ROLLBACK;
   ```

2. 再使用项目的纯 SQL 文件运行完整建表脚本：[`deploy/sql/001_gold_daily_prices.sql`](../deploy/sql/001_gold_daily_prices.sql)。执行整个脚本，包含开头的 `BEGIN;` 和末尾的 `COMMIT;`。
3. 执行成功后刷新 `susoul → public → 表`，确认出现 `gold_daily_prices`。

脚本适用于首次安装，包含建表、字段注释、更新时间函数和触发器，最后由 `COMMIT;` 提交。同名对象已存在时会报错，应先核对已有结构。

可在 SQL 编辑器中用以下只读 SQL 核对目标数据库、账号与表是否存在：

```sql
SELECT current_database() AS database_name,
       current_user AS database_user,
       to_regclass('public.gold_daily_prices') AS table_name;
```

预期库名为 `susoul`、账号为 `susoul`，表存在时 `table_name` 非 NULL。

## 本次确认到的进度

- 已验证：Windows OpenSSH 使用指定私钥登录跳板机成功。
- 已验证：UFW 转发规则修复后，跳板机到数据库端口连通。
- 已验证：Navicat 经临时本地 SSH 隧道测试数据库连接成功。
- 已确认（用户说明及截图）：最终客户端由 Navicat Premium 15 升级到 Navicat Premium 18，使用内置 SSH，测试连接成功。
- 已收到 DBeaver 返回的 PostgreSQL 数据库名错误及后续建表权限错误，排查已进入数据库层。
- 已确认：管理员授权命令返回 `GRANT`。
- 已确认（后续截图）：`public.gold_daily_prices` 表存在，字段可以查看，查询结果尚无记录。
- 尚未单独核验：实际数据库中完整约束、更新时间函数与触发器是否均与建表脚本一致。
- 后续工作：历史金价采集和 PostgreSQL 入库程序尚未接入。建表本身不会自动导入历史行情。

表结构与采集口径见 [`gold-history-postgres.md`](../modules/gold/docs/gold-history-postgres.md)。

可公开发布的脱敏教程见 [Navicat 通过 SSH 跳板连接 PostgreSQL](csdn-postgresql-ssh-jump-host.md)，其中配图均已另存为脱敏版本。
