# 大乐透术数混合重排 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在最新开奖获取后固定起卦时刻，以五种术数特征对现有统计/AI候选池进行 10% 权重的可复算混合重排，并完整展示和留档。

**Architecture:** 新增独立 `dlt/divination.py` 负责历法上下文、五个评分引擎和候选术数分；新增按基准期号持久化的起卦时刻账本。`dlt/predictor.py` 保留统计原分，计算 90/10 混合分后再进入统计选择或 AI 短名单，预测 JSON 同时保留原分、术数分和解释。

**Tech Stack:** Python 3.11、`lunar-python==1.4.9`、标准库 JSON/ZoneInfo、unittest、原生 HTML/CSS/JavaScript。

---

### Task 1: 固定依赖与历法/术数核心

**Files:**
- Create: `requirements.txt`
- Create: `dlt/divination.py`
- Create: `tests/test_divination.py`
- Modify: `Dockerfile`

1. 写失败测试：固定 `2026-10-28T22:40:00+08:00` 和一组合法开奖号，断言农历/干支上下文、五个模块名称、摘要字段、前后区全部分值存在且位于 0～1。
2. 运行 `python -m unittest tests.test_divination -v`，确认因模块不存在而失败。
3. 固定安装 `lunar-python==1.4.9`，实现严格的 ISO 时间解析、上海时区校验、五个确定性引擎及统一聚合；不接收未来实际开奖号作为输入。
4. 重跑专项测试，验证同输入完全一致、改变获取时辰会改变至少一个术数结果、非法时间和非法开奖号明确失败。

### Task 2: 起卦时刻账本与业务流程

**Files:**
- Create: `dlt/divination_time.py`
- Create: `tests/test_divination_time.py`
- Modify: `dlt/automation.py`
- Modify: `main.py`
- Modify: `tests/test_automation.py`
- Modify: `tests/test_main.py`

1. 写失败测试：同一期首次记录后普通更新不得覆盖；人工补录保存时记录；旧数据首次生成补记；北京时间带 `+08:00`；损坏账本闭锁。
2. 实现原子读写的 `runtime/divination_times.json`，只保留必要字段，并把自动新增开奖、人工补录和预测函数装配连接到该账本。
3. 验证自动更新后延迟生成、服务重启和手动重试都读取相同起卦时刻，不因为网页刷新产生新记录。

### Task 3: 候选池 90/10 混合重排与 AI 约束

**Files:**
- Modify: `dlt/predictor.py`
- Modify: `tests/test_predictor.py`
- Modify: `tests/test_ai.py`

1. 写失败测试：候选保留统计原分，术数分和混合分有限；混合公式严格为 `0.9 * statistical + 0.1 * divination`；固定时刻预测可复现；AI 请求只含解释性术数摘要和合法候选 ID。
2. 升级模型/重排版本，在生成候选后统一计算术数分与混合分；`raw_score` 继续作为选择目标但明确等于混合分，另存原始统计分，避免页面误称。
3. 让 ranked/spread、统计选择、联合选择和 AI 短名单使用混合顺序；候选排名、方法说明和每注分解保持一致。
4. 验证 AI 失败回退仍使用同一混合池，AI 不能返回池外号码或相同前区。

### Task 4: 页面、通知与文档

**Files:**
- Modify: `web/index.html`
- Modify: `web/app.js`
- Modify: `web/styles.css`
- Modify: `dlt/notifier.py`
- Modify: `tests/test_frontend.js`
- Modify: `tests/test_notifier.py`
- Modify: `README.md`
- Modify: `docs/architecture.md`
- Modify: `docs/beginner-guide.md`

1. 写失败测试：页面方法区渲染起卦时间、五模块摘要、统计/术数权重；通知包含紧凑术数说明；缺失旧字段时页面仍安全降级。
2. 实现展示，不新增触发预测的前端请求；保持公网 Web 只读。
3. 文档说明依赖安装、起卦时机、五模块、缓存行为、10% 权重和娱乐性边界。

### Task 5: 全量验证与差异审计

1. 运行 `python -m unittest discover -s tests -v`，预期全部通过且不访问真实 AI/通知服务。
2. 运行 `node --test tests/test_frontend.js`，预期全部通过。
3. 运行 `git diff --check`，检查无空白错误。
4. 审查 `git status --short` 和相关文件差异，仅报告本功能修改，不覆盖或提交用户已有未提交内容。

## 实际执行结果

- 新增 `lunar-python==1.4.9` 锁定依赖、五模块术数引擎和按期号固定的起卦时刻账本。自动更新、人工补录、单独 CLI 更新与旧数据首次生成均有明确时刻来源。
- 生产模型升级为 `three-ticket-top-prize-v4`，所有候选先保留归一化统计分，再计算术数分，以 90/10 混合分排序。统计选择、联合搜索、AI短名单及AI黑盒同池审计均已适配。
- 网页和通知展示起卦时刻、五模块摘要以及每注统计/术数/混合分；旧缓存缺失字段时安全降级，不新增任何前端生成请求。
- 更新包升级为 `dlt-server-update-20261107-divination`，显式包含 Dockerfile、requirements、新模块、预测器、测试与升级文档，不包含密钥、开奖数据或 runtime。
- 固定输入实际抽查得到五模块完整 JSON、90/10 权重和三注不同前区；模型 profile 带 `divination-hybrid-v1:w90-10`。
- 最终通过 212 项 Python 测试、8 项 Node 前端测试、`docker compose config --quiet` 与 `git diff --check`。没有调用真实 AI、抓取开奖、发送通知、部署服务器或改写用户已有数据。
