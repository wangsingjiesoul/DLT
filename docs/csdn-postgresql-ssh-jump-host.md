# Navicat 通过 SSH 跳板连接 PostgreSQL：双服务器配置与排障实录

我有两台云服务器：一台运行应用，另一台部署 PostgreSQL。为了在本地管理数据库，我希望用 Navicat 的内置 SSH 功能，先连接应用服务器，再由它访问数据库服务器。

看起来只要填写两组地址和账号，实际却陆续遇到了端口超时、SSH 公钥认证失败、旧客户端查询系统字段报错、数据库名填错，以及连接成功后无法建表的问题。

这篇文章按实际排障过程整理。最终使用的是 **Navicat Premium 18 内置 SSH 隧道**，客户端由 Premium 15 升级而来。文中同时说明每条命令在哪台机器执行，方便遇到类似环境的人对照。

> 本文的公网 IP、数据库账号、库名和私钥路径均为教学示例，需要替换为自己的配置。截图来自实际排障过程，敏感信息已用实色遮盖或裁去；部分截图将同一原图中的相关区域拼接展示，并在图内注明。

## 一、先说明背景：本地、跳板机和数据库服务器

这次连接涉及三台机器，但只有两台云服务器。

| 角色 | 本文示例 | 用途 |
| --- | --- | --- |
| 本地电脑 | Windows + Navicat Premium 18 | 操作数据库客户端，保存 SSH 私钥 |
| 服务器 A | `198.51.100.10:22` | 应用服务器，同时作为 SSH 跳板机；没有安装 PostgreSQL |
| 服务器 B | `203.0.113.20:5432` | 数据库服务器，通过 Docker 部署 PostgreSQL 18 |
| B 上的 PostgreSQL 容器 | `pg-main`，容器 IP 为 `172.18.0.2` | 实际提供数据库服务 |
| 数据库名 | `app_db` | 要连接的业务数据库 |
| 数据库账号 | `app_user` | 登录 PostgreSQL 的角色 |
| A 的 SSH 账号 | `deploy` | 登录服务器 A 的 Linux 账号 |
| 本地 SSH 私钥 | `D:\keys\jump.pem` | 用于服务器 A 的 SSH 认证 |

表中的两个公网地址属于文档示例地址，不能直接连接；容器名和容器 IP 也要按实际环境确认。

连接路径如下：

```text
本地 Windows / Navicat Premium 18
        │
        │ SSH，端口 22，使用本地私钥
        ▼
服务器 A：198.51.100.10
        │
        │ 由 A 发起到 B 的数据库连接
        ▼
服务器 B：203.0.113.20:5432
        │
        │ Docker 端口映射 / DNAT
        ▼
PostgreSQL 容器：172.18.0.2:5432
        │
        ▼
数据库 app_db，数据库账号 app_user
```

这里最容易混淆的是两套账号：

- SSH 页的账号属于服务器 A，用来登录 Linux。
- 常规页的账号属于服务器 B 上的 PostgreSQL，用来登录数据库。

服务器 A 不需要安装 PostgreSQL，也不需要为这条连接开放入站 `5432`。它需要提供 SSH 登录和相应转发能力，并且能够访问 B 的 `5432`。

在本次访问路径中，B 看到的数据库连接来源是 A 的出口地址。因此，B 上涉及来源地址的防火墙和数据库认证规则，应对应 A 实际使用的出口地址。如果 A 经过 NAT，或者两台服务器走内网，就要以实际链路为准。

## 二、最终成功的 Navicat 配置

先把最终配置列出来，后面再解释为什么这些字段容易填错，以及连接失败时应该查哪里。

### 2.1 “常规”页填写服务器 B 的数据库信息

新建 PostgreSQL 连接，在“常规”页填写：

| 字段 | 示例值 | 含义 |
| --- | --- | --- |
| 连接名称 | `PG-B-via-A` | 本地显示名称，可以自定义 |
| 主机 | `203.0.113.20` | 数据库服务器 B 的地址 |
| 端口 | `5432` | B 对外提供的数据库端口 |
| 初始数据库 | `app_db` | PostgreSQL 中实际存在的数据库名 |
| 用户名 | `app_user` | 数据库角色 |
| 密码 | 自己的数据库密码 | PostgreSQL 登录密码 |

这是最终连接成功后的常规页，实际地址和账号已遮盖：

![Navicat 常规页：填写数据库服务器 B 的信息，测试连接成功](assets/csdn-postgresql-ssh/06-navicat-general.png)

**这里的主机要填写从服务器 A 能访问到的数据库服务器 B 地址。** 我的环境通过 B 的公网地址访问，因此填 B 的公网 IP；如果 A 能通过内网访问 B，也可以填写对应内网地址。

本例中，PostgreSQL 位于另一台服务器 B。填写 `127.0.0.1` 会指向 SSH 服务器 A 自己的回环地址，无法表达这条跨服务器连接。Navicat 的 SSH 文档也说明，数据库主机地址应从 SSH 服务器一侧理解。见参考资料 1。

### 2.2 “SSH”页填写服务器 A 的登录信息

切换到“SSH”页，勾选“使用 SSH 隧道”：

| 字段 | 示例值 | 含义 |
| --- | --- | --- |
| 主机 | `198.51.100.10` | 跳板服务器 A |
| 端口 | `22` | A 的 SSH 端口 |
| 用户名 | `deploy` | A 的 Linux 登录账号 |
| 验证方法 | 公钥 | 通过密钥认证 |
| 私钥 | `D:\keys\jump.pem` | 本地电脑上的私钥文件 |
| 通行短语 | 按私钥实际情况填写 | 私钥设置了口令时才需要填写 |

这是最终成功的内置 SSH 配置截图：

![Navicat 内置 SSH 页：启用 SSH 隧道，连接服务器 A，测试连接成功](assets/csdn-postgresql-ssh/07-navicat-ssh.png)

界面里的“公钥”表示认证方式；“私钥”输入框选择本地私钥文件。通行短语是这份私钥的解锁口令，和数据库密码属于不同配置。

完成两个页面后点击“测试连接”。本次升级到 Navicat Premium 18 后，通过这套内置 SSH 配置已经连接成功。

进入目标数据库的 SQL 编辑器，还可以执行下面的只读查询，核对当前连接：

**执行位置：Navicat 中 `app_db` 数据库的 SQL 编辑器。**

```sql
SELECT current_database() AS database_name,
       current_user AS database_user,
       version() AS server_version;
```

## 三、第一个问题：SSH 能登录，数据库端口却一直超时

最初遇到的错误类似这样：

```text
could not connect to server: Connection timed out
Is the server running on host "203.0.113.20"
and accepting TCP/IP connections on port 5432?
```

![最初出现的数据库连接超时，真实地址已遮盖](assets/csdn-postgresql-ssh/01-connection-timeout.png)

当时本地能够通过 SSH 登录服务器 A，但从 A 连接 B 的 `5432` 仍然超时。这说明需要继续检查 **A → B → PostgreSQL 容器** 这一段。

SSH 登录成功，只验证了本地到 A 的连接和认证，并没有验证 A 到 B 的数据库链路。

### 3.1 先从 A 测试 B 的端口

可以先在本地用系统自带的 OpenSSH 登录 A。

**执行位置：本地 Windows PowerShell。**

```powershell
ssh -i 'D:\keys\jump.pem' deploy@198.51.100.10
```

登录后，在 A 上测试目标端口。下面使用 Bash 的 `/dev/tcp`，外层用 `timeout` 限制等待时间。

**执行位置：服务器 A 的 Linux 终端。**

```bash
timeout 5 bash -c 'exec 3<>/dev/tcp/203.0.113.20/5432'
echo $?
```

第二行要紧接第一行执行。返回 `0` 表示 TCP 连接建立成功，`124` 表示触发了超时；其他非零值需要结合终端错误继续判断。这个测试只检查端口，尚未验证数据库账号和密码。

本次修复前，从 A 测试 B 的端口约 5 秒后超时。

### 3.2 在 B 上确认端口监听和 Docker 映射

**执行位置：服务器 B 的 Linux 终端。**

```bash
sudo ss -lntp 'sport = :5432'
sudo docker ps --format '{{.Names}}\t{{.Ports}}'
```

实际看到 `docker-proxy` 监听 `5432`，Docker 也发布了类似下面的映射：

```text
0.0.0.0:5432 -> 5432/tcp
```

![服务器 B 上的 5432 监听情况，主机标识已隐藏](assets/csdn-postgresql-ssh/03-docker-listener.png)

这证明宿主机上有对应监听和端口映射，但外部连接仍然可能被中间的过滤规则拦住。

### 3.3 核实云防火墙，避免一直查错位置

我最初也怀疑是阿里云防火墙没有放行。后来核对了数据库服务器 B 对应的轻量应用服务器实例，发现当时已经存在启用的 TCP 全端口允许规则，覆盖了 `5432`。

![排查时云防火墙已有允许规则，实例名称和公网地址已裁去](assets/csdn-postgresql-ssh/02-cloud-firewall.png)

这张图记录的是当时已有的配置。对这条数据库连接，所需的云侧规则可以限定为：

| 配置项 | 按本文示例填写 |
| --- | --- |
| 方向 | B 的入站 |
| 协议 | TCP |
| 目标端口 | `5432` |
| 来源 | A 的实际出口地址，例如 `198.51.100.10/32` |

本次修复没有新增云防火墙规则。核实云侧已有放行后，继续检查 B 的操作系统防火墙和 Docker 转发链。

### 3.4 真正拦住连接的是 Docker 与 UFW 的转发规则

接着在服务器 B 上检查过滤规则和 NAT 映射，定位容器转发路径中的拦截。

**执行位置：服务器 B 的 Linux 终端。**

```bash
sudo iptables -nvL
sudo iptables -t nat -nvL
```

为了看清转发路径，还可以单独查看相关链及规则顺序：

**执行位置：服务器 B 的 Linux 终端。**

```bash
sudo iptables -nvL DOCKER-USER --line-numbers
sudo iptables -nvL ufw-user-forward --line-numbers
```

本次规则中可以看到四件关键事情：

1. 宿主机 `5432` 经过 NAT 转到了 `172.18.0.2:5432`。
2. 这条连接的转发路径经过 `DOCKER-USER` 和 `ufw-user-forward`。
3. **`ufw-user-forward` 的白名单中没有跳板服务器 A 的出口 IP（本文脱敏为 `198.51.100.10`），缺少允许 A 访问 PostgreSQL 容器 `5432` 的转发规则。**
4. 后续规则会丢弃发往 `172.16.0.0/12` 网段的新连接，而目标容器 `172.18.0.2` 位于这个网段内。因此，这条未获放行的连接随后被丢弃，客户端表现为超时。

当时普通入站链 `ufw-user-input` 中已经有来源 A、目标端口 `5432` 的允许项。缺失的放行规则位于 `ufw-user-forward`，这也解释了为什么“已经允许 A 访问 5432”，连接仍然超时。

Docker 官方文档说明，在其 iptables 转发路径中，进入 `DOCKER-USER` 的包已经经过 DNAT。判断和配置过滤规则时，需要考虑容器地址。见参考资料 2。

先确认 PostgreSQL 容器当前使用的地址：

**执行位置：服务器 B 的 Linux 终端。**

```bash
sudo docker inspect pg-main --format '{{range .NetworkSettings.Networks}}{{println .IPAddress}}{{end}}'
```

本文示例中，目标容器地址是 `172.18.0.2`。本次实际解决超时的是对应的 UFW 转发放行命令：

**执行位置：服务器 B 的 Linux 终端。需要替换来源地址和容器地址。**

```bash
sudo ufw route allow proto tcp from 198.51.100.10 to 172.18.0.2 port 5432
```

`route allow` 针对的是经过主机转发的流量。UFW 手册也区分了发往主机本身的规则和路由转发规则。见参考资料 3。

添加后，重新从 A 测试 B：此前约 5 秒超时的连接，约 0.03 秒便建立成功，并收到了 PostgreSQL 协议响应。排查至此确认，阻塞点位于 B 的转发过滤规则。

这条命令适用于本次查到的 UFW/Docker 规则结构。容器重建后如果 IP 改变，转发规则也需要同步调整；其他环境应先查看自己的网络和规则链。

### 3.5 `pg_hba.conf` 允许连接，不等于网络端口已经放行

排查时还修改过 PostgreSQL 的来源认证规则。例如，对于本文示例，可以有这样一条规则：

```text
host    app_db    app_user    198.51.100.10/32    scram-sha-256
```

这是 **B 上 PostgreSQL 的 `pg_hba.conf` 配置内容**。它描述指定来源连接指定数据库和角色时采用的认证方式，和云防火墙、UFW 的端口放行属于不同层。

修改 `pg_hba.conf` 后通常通过重载生效，具体认证还会受规则顺序和密码配置影响。参考资料 4 解释了其匹配与重载机制。

本次曾重载 PostgreSQL，但 A 到 B 仍然超时。最终修复的是 UFW 转发规则，并非通过重启数据库恢复连接。

## 四、第二个问题：同一把私钥，系统 SSH 能用，Navicat 15 却失败

端口问题解决后，旧版 Navicat 还出现过下面的错误：

```text
Disconnected:
No supported authentication methods available
(server sent: publickey)
```

这个错误需要检查 SSH 认证，和数据库密码属于不同环节。

### 4.1 先用系统 OpenSSH 验证账号和私钥

**执行位置：本地 Windows PowerShell。**

```powershell
ssh -i 'D:\keys\jump.pem' deploy@198.51.100.10
```

本次同一份私钥可以通过 Windows OpenSSH 登录 A。由此确认，私钥和服务器账号能够完成认证，需要进一步查看 Navicat 发起连接时服务器为什么拒绝。

### 4.2 查看 A 的 SSH 服务日志

**执行位置：服务器 A 的 Linux 终端。**

```bash
sudo journalctl -u ssh -u sshd --since '20 minutes ago' --no-pager -n 100
```

日志里出现了明确的原因：

```text
userauth_pubkey: signature algorithm ssh-rsa
not in PubkeyAcceptedAlgorithms [preauth]
```

当时本机使用的是 Navicat Premium 15。结合这次日志，可以判断旧客户端发起认证时使用的 `ssh-rsa` 签名被服务器拒绝。

这里要分清 **RSA 密钥** 和 **`ssh-rsa` 的 SHA-1 签名算法**。RSA 密钥本身仍可通过较新的 SHA-2 签名使用。OpenSSH 8.8 的发布说明明确记录了默认禁用 RSA/SHA-1 签名的变化。见参考资料 5。

本次没有通过放宽服务器的旧算法限制处理，最终将 Navicat Premium 15 升级为 Premium 18，再使用前面展示的内置 SSH 配置连接成功。

排查期间也曾用 Windows OpenSSH 建立临时本地隧道，单独验证数据库登录。它帮助确认了链路和账号可用；日常使用的最终方式是 Navicat 18 内置 SSH，不需要额外保持一个 PowerShell 隧道窗口。

## 五、第三个问题：测试连接成功，展开数据库却报 `datlastsysoid` 不存在

旧版 Navicat 还有一个报错：

```text
ERROR: column "datlastsysoid" does not exist
LINE 1: SELECT DISTINCT datlastsysoid FROM pg_database
```

这个现象比较容易误导人：客户端已经显示测试连接成功，打开数据库对象时却又报错。

原因在于连接和读取元数据是两个步骤。客户端完成数据库登录后，还会查询系统目录，取得数据库、模式和表等信息。

`datlastsysoid` 曾经属于 PostgreSQL 的 `pg_database` 系统目录，PostgreSQL 15 起移除了这个字段。旧客户端继续执行对应查询，就会出现上述错误。PostgreSQL 官方邮件归档中的 pgAdmin 适配提交也明确说明了这项变化。见参考资料 6。

本次服务器运行 PostgreSQL 18，客户端最初为 Navicat 15。升级到 Navicat 18 后，已经能够展开数据库并查看业务表。

这个问题通过更新客户端处理。系统字段是 PostgreSQL 的内部结构，不应为了兼容旧客户端自行补列或修改系统目录。

## 六、第四个问题：把连接名称当成数据库名

排查期间，我也尝试过 DBeaver。有一次出现：

```text
FATAL: database "203.0.113.20_app_db" does not exist
```

这次是把客户端中的连接显示名称填进了真正的数据库字段。

两个概念分别是：

| 项目 | 示例 | 要求 |
| --- | --- | --- |
| 连接名称 | `203.0.113.20_app_db` 或 `PG-B-via-A` | 本地标识，可以自定义 |
| 数据库名 | `app_db` | PostgreSQL 中实际存在的数据库 |

将数据库字段改为实际库名即可。这段属于换客户端验证时的排查记录；最终使用的客户端仍然是 Navicat Premium 18。

当服务器已经返回 `database ... does not exist`，说明请求已经到达 PostgreSQL。接下来应该核对库名，而不是继续围绕 SSH 私钥排查。

## 七、第五个问题：已经能登录，但创建表提示 `public` 权限不足

数据库能够登录后，我准备创建保存国内金价日线的表，遇到了：

```text
ERROR: permission denied for schema public
LINE 1: CREATE TABLE public.gold_daily_prices (
```

![建表时报 public 模式权限不足，仅保留错误结果区域](assets/csdn-postgresql-ssh/04-schema-permission.png)

至此连接已经进入 SQL 执行阶段，剩下要处理的是数据库权限。

### 7.1 数据库连接权限和模式建表权限分别检查

能够登录某个数据库，并不自动意味着可以在该库的 `public` 模式中创建对象。

这里需要的模式权限主要有两个：

- `USAGE`：允许使用该模式，并在满足对象权限的前提下访问其中对象。
- `CREATE`：允许在该模式创建对象。

PostgreSQL 15 及以后新建数据库的默认权限不再向 `PUBLIC` 角色授予 `public` 模式的 `CREATE` 权限。由旧版本升级或调整过权限的数据库，状态可能不同，需要以实际授权为准。见参考资料 7。

### 7.2 在正确的数据库中，由管理员授予模式权限

如果已经用数据库管理员登录 Navicat，先确认当前打开的是 `app_db`，再执行：

**执行位置：连接到 `app_db` 的管理员 SQL 编辑器。**

```sql
GRANT USAGE, CREATE ON SCHEMA public TO app_user;
```

这次实际通过 B 的终端进入 PostgreSQL 容器完成授权。对应的教学示例命令如下：

**执行位置：服务器 B 的 Linux 终端。容器名、库名和角色名都需要替换。**

```bash
sudo docker exec pg-main sh -c 'psql -U "${POSTGRES_USER:-postgres}" -d app_db -v ON_ERROR_STOP=1 -c "GRANT USAGE, CREATE ON SCHEMA public TO app_user;"'
```

这条命令使用容器初始化的数据库管理员账号；如果没有设置 `POSTGRES_USER`，则使用 `postgres`。本次执行后返回：

```text
GRANT
```

其中 `-d app_db` 指定了授权发生的数据库。不同数据库有各自的模式，不能在另一个库里授予 `public` 权限后，就认为目标库也已经生效。

这个修复授予了当前建表所需的模式权限，没有把业务账号提升为超级用户。已有表的读写权限属于另一个问题，仍需按对象权限配置。

### 7.3 结束失败事务后重新建表

如果建表脚本在 `BEGIN;` 开启的事务中执行失败，授权完成后，先在 **Navicat 原来的数据库连接和 SQL 编辑器**中执行：

```sql
ROLLBACK;
```

**`ROLLBACK;` 是 SQL，应在上述数据库会话中执行，不要直接输入服务器的 Linux 终端。** 事务回滚语义见参考资料 8。

随后在 SQL 编辑器中重新执行完整的首次建表脚本，包含开头的 `BEGIN;` 和结尾的 `COMMIT;`。如果表已经创建成功，应先检查现有结构。

## 八、最终结果：内置 SSH 连接成功，表已经可以查看

处理完这些问题后，Navicat Premium 18 的内置 SSH 测试连接成功，能够展开目标数据库，并查看 `public.gold_daily_prices` 的字段。

![最终可以查看 gold_daily_prices 表，库名和其他连接信息已隐藏](assets/csdn-postgresql-ssh/05-table-created.png)

可以用只读 SQL 再核对一次：

**执行位置：Navicat 目标数据库的 SQL 编辑器。**

```sql
SELECT current_database() AS database_name,
       current_user AS database_user,
       to_regclass('public.gold_daily_prices') AS table_name;
```

`table_name` 非空，表示当前连接能解析到这张表。截图确认了表存在、字段可读；当时的查询结果还没有数据。历史行情的采集和导入，需要后续程序另行完成。

## 九、遇到相同报错时，先确定失败在哪一层

这次的问题并非都由同一个原因引起。我把常见现象整理成了下面这张定位表：

| 现象 | 优先检查的环节 | 本次对应处理 |
| --- | --- | --- |
| A 连接 B 的 `5432` 超时 | A 到 B 的网络、云防火墙、B 的过滤和转发规则 | 修复 B 的 UFW 容器转发规则 |
| `server sent: publickey` | A 的 SSH 账号、密钥、客户端签名算法和服务器日志 | 日志确认旧签名被拒绝，升级客户端 |
| `datlastsysoid` 不存在 | 客户端与 PostgreSQL 系统目录的兼容性 | Navicat Premium 15 升级到 18 |
| `database ... does not exist` | 客户端填写的实际数据库名 | 将连接显示名称改为真实库名 |
| `permission denied for schema public` | 当前数据库中角色的模式权限 | 管理员授予 `USAGE, CREATE` |
| 失败事务中无法继续执行 | 原 SQL 会话的事务状态 | 在原连接执行 `ROLLBACK;` |

我现在会按“本地到 A 的 SSH、A 到 B 的端口、B 到容器的转发、数据库登录、客户端兼容、SQL 权限”这个顺序逐段验证。每得到一条明确的响应，就可以把排查范围缩小一层。
