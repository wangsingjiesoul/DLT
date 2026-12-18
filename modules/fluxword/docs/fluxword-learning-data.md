# FluxWord 学习数据与账号同步

## 数据库升级

部署前按顺序执行 `008_fluxword_learning_details.sql` 与 `009_seed_fluxword_details.sql`。008 添加字段和 `fluxword_user_preferences`；009 只补充公共词典缺失的音标、例句及来源，不修改账号、个人释义或复习历史。两者幂等。

当前配置的 PostgreSQL 已执行两份 SQL。远程应用还需要部署本轮前后端，数据库更新与应用部署不是同一个动作。

2026-12-04 增加 `010_fluxword_example_translations.sql` 与 `011_seed_fluxword_translations.sql`，当前数据库也已执行。010 为公共词条增加 `example_translation`、`example_translation_source`，为个人进度增加 `personal_example_translation`。011 用带作者署名的中英直连句对补译文；只替换能与导入快照严格对应的自动例句，保留后续人工修改和个人数据。

## 账号偏好协议

`GET /api/account/preferences` 返回 dailyGoal、accent、rate、locale、avatarIndex、customAvatar、activeBookId、spellingShortcut、version。首次读取 version 为 0。

`PUT /api/account/preferences` 提交完整设置和读取时的 version。服务端按账号加锁并递增版本；旧版本返回 409。客户端重新读取，合并尚未确认的本机字段，再提交。请求期间的新修改不会被先前响应误确认；账号切换使用代次检查，防止迟到响应串账号。

014 新增 `spelling_shortcut`，API 字段 `spellingShortcut`：默认 `Alt+S`，可选 `F2`、`Shift+Enter`，空字符串关闭快捷键。旧客户端缺少字段时保留账号原值，不覆盖为默认值；仍使用同一版本检查及账号隔离机制。这个补充拼写仅练习当前卡片，不上传第二份评分、不重复增加词数。

头像只接受经过前端裁切的 PNG/JPEG/WebP data URL，限制 200,000 字符；不接受远程图片 URL。浏览器缓存按 API 地址和用户 ID 隔离。失败时页面明确显示等待同步，不把本机保存当作云端成功。

## 词书与内容

`GET /api/books` 返回 word_count、learned_count 和 subscribed。词书成员来自现有关系表；学习记录仍按 user_id、word_id 共享。学习同步响应增加 book_ids、phonetic、example、example_source、phonetic_source。

同一个词属于两本书时只计一份记忆状态，但分别纳入两本书的已熟悉统计。当前词书设置跨设备恢复；手动切换重建当前轮，自动同步设置不会清掉已经填写的拼写答案。

个人导入的音标和例句保存在个人进度附加字段，公共词典内容优先。旧客户端不提交这些字段时，服务端保留个人补充内容。新增个人条目不会污染公共释义。

## 真实覆盖与再补充

当前公共词条 7,731 个：ECDICT 提供 7,633 个音标，共有 6,474 个英文例句，其中 5,340 个附中文译文。首批 5,614 个来自英文 CC0 导出，新增中英句对使用 Tatoeba 默认 CC BY 2.0 FR 导出和直接翻译链接，英文和中文各保留原作者、句号及许可链接。中文沿用原文，可能含繁体。空缺保留为空，不用假例句填充。

例句选取完整短句（旧 CC0 选择 5–18 词，双语选择 4–18 词），用完整单词匹配，保留原句和编号，优先保留当前英文句子的直接译文，其次挑选较短句对。没有做词义消歧或逐句人工审核，不能保证对应某个中文义项；这部分仍需内容审核。音标保留来源原始记法，不宣称已统一为 IPA。

```bash
python modules/fluxword/scripts/enrich_fluxword.py          # 下载缓存、生成可审阅 SQL 和覆盖报告
python modules/fluxword/scripts/enrich_fluxword.py --apply  # 补充缺失字段，不改个人学习历史
python modules/fluxword/scripts/enrich_fluxword_translations.py --apply  # 生成/执行 010、011 的译文补充
```

源文件缓存只用于导入审计，不是业务数据库；部署包无需携带大份原始语料。脚本固定 ECDICT 提交，Tatoeba 快照以 SHA256 固定；更新快照需先审核并更换缓存，正常服务启动不会自动下载或替换公共词库。许可见 `THIRD-PARTY-LICENSES.md`。

用户学习进度及账号设置则在操作后自动同步，回到页面、联网和每分钟检查时重试；离线记录保留在本机缓存。

## 按需取词

加入词书只调用订阅接口，不下载整本、不批量创建进度。卡片和拼写在每轮开始刷新汇总，调用 `POST /api/learning/round`，传入 `bookId`、`scope` 和每日目标的剩余词数 `limit`，只返回最多该数量。例如目标 10 词，今天已复习 1 词，本轮最多取 9 词；达标后主动继续加练，才按完整目标数量准备额外一轮。到期已学词优先，之后补尚未开始的词；下一轮再次读取。接口只读，实际评分才创建或更新进度。

今日目标在首页、复习页和统计页统一判断：完成量不超过目标，剩余量不小于零，达标显示完成；额外复习单独显示。实际学习记录和“今日已复习”总数保持真实值，例如实际 11 词、目标 10 词时显示目标 10 / 10、额外复习 1 词，统计总数仍为 11。调整目标后重新计算，轮内不改动已准备的队列。本次修复不新增表或迁移。

新客户端使用 `/learning/sync?compact=true`，只确认本批上传的词；空批返回空数组。旧客户端保留原完整响应以兼容。启动不再把已确认的缓存全部标为待上传。未同步的本机未来复习词会排除出到期请求，断网回退本机缓存并明确提示重试。

`GET /api/learning/words` 在“我的单词”分页读取，每页 50 词，搜索在服务端执行并有 250ms 输入防抖；`GET /api/learning/summary` 返回账号汇总，词书接口返回整本的 `learned_count`、`due_count`，不会拿本机已缓存的 10/30 个词冒充整本统计。CSV 可选列增加 `example_translation`，英文例句变更时旧译文不会被错误沿用。

## 独立源码与 Windows 客户端

独立项目 `D:/Study/Project/flux-word/backend` 已同步同一 PostgreSQL 后端，移除旧 Word 实体、H2/MySQL 配置和启动 CSV 导入器。本机忽略配置也已改为当前 PostgreSQL 连接；原私有配置保存在项目外的恢复目录，不进入部署包。运行数据及 JWT 密钥保留。

`npm run release:server` 现在转入统一站点打包，不再生成旧 `fluxword-server.zip`。同步工具拒绝非 PostgreSQL 后端，防止旧配置再次回流。Windows 桌面客户端只加载打包后的同一套网页，通过 API 访问数据库，不启动本地文件数据库。

## 构词提示

012、013 已在当前数据库执行。首批 1,445 词有来源整理的构词提示；前缀、后缀、词根和词基均记录中文含义，来源与许可分别保留。返回本轮数据时批量附加，拼写揭晓前隐藏；详情及维护方法见 `fluxword-morphology.md`。

## 选择题复习（2026-12-04）

复习轮次增加可选 `mode: "choice"`，拼写和旧客户端保持原协议。服务端仅从已发布公共词书词典读取一组候选释义，为每词附加最多四项 `choice_options`。过滤重复和明显重叠义项，不读取其他账号私人内容；干扰项不创建学习记录、不额外加载整本词书。候选和本轮词一起缓存在当前账号下，离线缺少足够候选时提供查看释义。

选择题看英文选中文，正确按原计划 rating=3，答错或主动查看按 rating=1；点击下一词才保存并同步。作答锁定后显示完整释义、双语例句与构词提示，保存失败保留题目和选项以便重试。无须新增表或迁移，继续使用现有 PostgreSQL 学习记录和账号偏好表。

## 词书详情按需读取（2026-12-04）

新增认证接口 `GET /api/books/{bookId}/words/{wordId}`。先检查词书已发布，再校验单词属于此词书；找不到、下架、跨词书查询均返回 404，未认证返回 401。响应包含词书优先释义、音标、例句及中文翻译、来源和现有构词资料，不包含账号私人笔记或学习记录。

直接复用现有 PostgreSQL 词典、词书关联及构词视图，无需新增表或数据库迁移。预览保留分页协议，点击后才请求单词详情；接口不创建订阅、个人词库或复习进度，已下架的构词资料返回 null。

## 分类作答历史与统一详情（2026-12-04）

015 新增 fluxword_user_practice_events，按 user_id、event_id 唯一。kind 为 meaning 或 spelling，保存是否独立答对、输入和首个错误字符位置。批量 POST /learning/practice-events 幂等写入；GET /learning/difficulties 根据每词每类的最新事件返回未解决项。旧事件重放不会覆盖新作答，独立答对只解除对应类型。历史不会反向伪造旧版错误类型，不额外增加每日复习计数。

POST /learning/round 增加 scope=mistakes，必须同时指定 mode=choice 或 spelling；只从当前账号可见词库按对应错误类型准备目标数量的练习，不受普通下一次复习日期限制。个人缓存按账号保存未确认事件；服务端只接受本人已订阅词或本人已有进度词。

GET /learning/word?word=... 提供本人订阅/个人词条的统一详情，复用公共资料和本人私人释义；其他账号的个人单词不可访问。词书详情同时返回 previous_word、next_word 摘要，使用词书顺序索引定位，避免整本加载。

016 从现有许可快照补充短完整例句及完整短语匹配的直接中英句对，保留作者、来源及许可。仅填空缺翻译，并对原英文与来源做并发保护，不覆盖后续人工编辑；保留无法可靠匹配的资料空缺。执行情况见 data/imports/FLUXWORD-ADDITIONAL-DETAILS-REPORT.json。

017 扩展 spelling_shortcut 至 varchar(64)，增加 spelling_close_shortcut、previous_word_shortcut、next_word_shortcut。默认关闭 Escape，翻词 ArrowLeft/ArrowRight，空字符串为停用。数据库、接口及前端用相同格式和保留键验证；打开与关闭允许相同。接口缺字段时保留原值，迁移不重置偏好版本。当前配置数据库已执行并重放，原账号、进度、订阅、作答事件及已有偏好未变，记录见 FLUXWORD-CUSTOM-SHORTCUTS-VALIDATION.json。
