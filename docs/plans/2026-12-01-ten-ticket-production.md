# Ten-ticket Production Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 新生成的正式方案改为 10 注全追加、30 元，沿用首页风格并保留旧三注账本。

**Architecture:** 概率计算继续枚举真实事件并集，生产校验独立接受十注，历史三注校验接口冻结。生成器默认十注并将数量写入缓存标识；混合模式三策略按 4/3/3 选取，证据门控输出十注。账本按实际注数计费、按相同注数生成随机基线，并分组复盘。

**Tech Stack:** Python 3.11、unittest、原生 HTML/CSS/JavaScript、Node test、Docker Compose。

---

### Task 1: 覆盖与生产生成器

- 修改 dlt/coverage.py，新增通用注数及互异前区校验，保留 validate_three_ticket_portfolio 的历史语义。
- 修改 dlt/evidence_gated.py、dlt/predictor.py、dlt/ai.py，默认十注、AI 按策略配额选择合法 ID；联合三策略搜索作为种子后补足十注。
- 给生成器和缓存标识增加显式 ticket_count；历史三注回测入口显式传入 3。
- 验证十注合法、可复现、无重复前区、30 元、一/二等奖事件数分别为 10/200/210；验证旧三注概率不变、严格 AI 拒绝不完整响应。

### Task 2: 账本兼容与同预算复盘

- 修改 dlt/journal.py，接受旧三注和新十注，按实际成本汇总，随机基线按记录注数生成。
- 保留历史记录和首版统计规则，按注数分组；十注复盘不将旧三注样本视为十注有效样本。
- 验证混合账本、逐注核对、旧记录去重、不可变约束及基线注数。

### Task 3: 页面、推送和文档

- 修改 web/index.html、web/app.js、web/journal.js、web/styles.css，展示十注、30 元和准确概率，桌面双列号码卡、手机单列，修正与当前策略不符的说明。
- 验证十注通知文本、选中第十注、历史分页、账本显示、手机无溢出及管理入口隐藏。
- 更新当前部署说明，保留历史研究文档，明确注数增大带来的成本和覆盖变化。

### Task 4: 交付

- 运行完整 Python 与 Node 测试、差异格式检查；离线预览不读取真实 .env、不通知、不调用外部 AI。
- 白名单生成新的 ZIP/TAR.GZ 完整源码包，校验清单与内容一致，不含 .env、runtime；初始 data 仅供首次部署，服务器更新解压时排除 data。
- 提供服务器重建和旧缓存更新说明；不重置尝试次数、不自动部署或触发付费调用。
