# FluxWord 构词资料

2026-12-04 首批已向配置的 PostgreSQL 执行 012、013：7,731 个公共词中，1,445 个有构词提示。共 30 个前缀、45 个后缀、9 个词根、1,039 个独立词基；每个成分均保存中文含义及出处。28 个词的分析含词源助记，其余为来源筛选的派生关系。

## 数据与边界

MorphyNet 作者 Khuyagbaatar Batsuren、Gábor Bella、Fausto Giunchiglia 的派生关系来自固定提交 `f6cecb96a8bda785542f1c620462f0f4ca45ba86`，文件 SHA256 `5920edacc1888b14464fc5cd96beea0a721221d56d1dc0e49de22f4c7c537c50`，许可 CC BY-SA 3.0。原始项目说明和快照在导入缓存，运行不读取缓存。

中文词缀含义、少量古典词根含义与词源助记由 FluxWord 本次编写整理，以 CC BY-SA 3.0 提供，不宣称这些中文注解由 MorphyNet 提供。现有独立词基的中文释义沿用 KyleBing 词库 BSD-3-Clause 内容并单独署名。含多义成分不按字面拼接生成整词翻译。

只接受来源中已有的完整派生关系、已整理中文含义的词缀、现有中文释义的词基，以及直接拼接、末尾 y→i、去 e、双写辅音等能够严格还原原词的变化。竞争词基、异常拼写、常见歧义同形词保守过滤；高风险 -er/-y/-en/re- 使用编辑白名单。不按任意字母匹配猜词根。flower、summer、understand、business 等不展示误导性的透明拆解。仍可能存在语义不完全透明或罕见义项，全部初始标记 `source_based`，不是逐条语言学人工审定。

## 表结构与修订

- `fluxword_morphemes`：key、form、kind（prefix/suffix/root/base）、meaning_zh、source_name、source_url、license、review_status。
- `fluxword_word_morphology`：word_id、有序 parts（成分 key 和词中 surface）、steps（词基/词缀/结果/拼写变化）、note_zh、analysis_type、来源、固定版本和 review_status。
- `fluxword_morphology_details` 视图：实时关联成分含义，按原顺序返回。资料或任一成分设 hidden 即整体停止展示，避免残缺拆解。主键支持当前批次查询。

人工修订后将 `review_status` 设为 `reviewed`；暂停展示设为 `hidden`。重复导入均保留这两种状态，公共修改无需触碰学习进度。例如：

```sql
UPDATE fluxword_morphemes SET meaning_zh='状态、性质',review_status='reviewed'
WHERE key='suffix:ness';
```

`happiness` 保存词基 happy、词中表面形式 happi、后缀 -ness 及 y→i；词根与可独立使用的词基不同。词源助记单独标注，并不声称英语借词是在现代英语中直接拼接产生。

## API 与界面

学习轮次和同步响应附 `morphology` 对象或 null。后端一次读取本批单词的参考数据，没有每词请求或额外整本预加载。客户端上传不能更改公共构词解析。资料下架返回 null，清除在线缓存中的旧解析；离线仍使用上次有效缓存，恢复请求后更新。

学习卡片折叠展示构词提示、各成分中文含义、派生步骤、变化、来源和许可。换词重置折叠；键盘可展开。拼写题在揭晓/结算前连构词组件都不渲染，防止提示泄露答案。界面标签支持中英切换，中文学习释义保留。

2026-12-04 顶部单词增加构词分色：前缀蓝色、词根赭色、词基绿色、后缀金色，与下方构词公式及说明卡共用颜色。音标下显示对应类型图例，标题仍是一个连续单词。分段只用有序的 `surface`，且完整拼接必须等于原词；例如 `ruler` 显示 `rul` + `er`，`happiness` 显示 `happi` + `ness`，不会把词基原形错误拼入标题。大小写沿用原词，资料缺失或不匹配时显示普通单词。

选择题出现单词时即可看到分色及类型；悬停提示中的中文含义仅在作答后出现。拼写题揭晓前继续隐藏整词和分色，揭晓后显示。

```bash
python modules/fluxword/scripts/enrich_fluxword_morphology.py          # 生成 SQL，不写业务库
python modules/fluxword/scripts/enrich_fluxword_morphology.py --apply  # 执行 012、013
```

脚本不自动定时执行，也不调用 AI；扩充来源后需审核再重跑。导入报告为 `data/imports/FLUXWORD-MORPHOLOGY-REPORT.json`。部署须按 012、013 顺序执行，数据库已经更新不代表远程应用已部署。
