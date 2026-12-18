# DLT 项目约定

## 目录结构与 README 同步

- 新增、删除、移动或重命名主要目录、业务模块、公共服务或启动入口时，在同一次提交中更新根目录 `README.md` 的「项目目录结构」。职责变化时同步修改对应的中文说明。
- 模块目录或网页路由变化时，同步更新「按功能找代码」表格及相关链接。提交前运行 `python -m unittest tests.test_release_package.ReleasePackageTests.test_readme_structure` 核对。

## FluxWord 数据库命名

- FluxWord 模块的数据库表统一使用小写 `fluxword_` 前缀，便于在共用数据库中识别所属模块。
- 词库、词书、用户、学习进度、学习事件及关联表均遵循该约定；具体表名见 `docs/word-library-plan.md`。
- 现有无前缀表通过显式数据库迁移逐步调整，同时更新实体映射及查询，保留账号、个人词条和学习记录，避免仅改映射而生成空表。

## 发布包

- 用户要求部署包始终使用同一名称：`dist/dlt-server.zip` 与 `dist/dlt-server.tar.gz`。
- 使用 `python scripts/build_server_release.py` 打包。重复打包覆盖固定文件，不增加日期、功能或版本后缀，不新建日期发布目录。
- 版本日期及功能记录放在包内 `RELEASE-INFO.json` 和 `dist/LATEST-RELEASE.json`。
- `dist` 仅保留当前一套发布产物；确认新包完整可用后清理旧部署包和打包验证目录。
- 保留项目源码、真实 `.env`、数据与运行记录、`outputs` 中仍在使用的研究结果及额度账本。
- 交付说明与下载链接统一使用上述固定路径，部署步骤见 `PACKAGING.md`。
