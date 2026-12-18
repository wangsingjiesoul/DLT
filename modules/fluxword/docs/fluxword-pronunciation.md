# FluxWord 发音

2026-12-03：卡片复习支持单词朗读；词条已有英文例句时显示例句朗读。拼写练习在查看答案或完成作答后显示单词朗读，作答前不泄露发音提示。

使用浏览器 `speechSynthesis` 和 `SpeechSynthesisUtterance`，由点击触发，不自动播放。美式和英式优先匹配设备可用的对应音色；缺少对应口音时使用已有英语声音，页面提示音色受设备限制。默认语速为 0.9，可在设置中调整为 0.7、0.9、1.0 或 1.2；默认口音与语速跟随账号同步到 PostgreSQL；断网先保存在账号隔离的本机缓存。音色异步到达时刷新可用列表；只有非英语声音时提示安装英语语音包；浏览器不支持时禁用播放并提示。

同一段再次点击停止，播放另一段前取消前一段。切换单词、离开页面、隐藏窗口或切换账号时停止，移除音色监听；旧播放迟到的回调不改变新播放状态。失败后允许点击重试。

设备朗读不创建音频文件，不写入数据库，不需要 OSS 或 TTS 密钥。可用声音可能由设备本地或浏览器远程语音服务提供，不保证离线可用；所有设备的音色不保证一致。已补充 5,614 个 Tatoeba CC0 例句和 7,633 个 ECDICT 音标，覆盖当前 7,731 个公共词条的一部分。例句保留来源链接，按真实覆盖显示；缺失词条不伪造。例句是词的使用示例，并未对每个中文义项逐一配对。拼写练习在显示答案后也可朗读例句。数据与迁移见 `fluxword-learning-data.md`。

已接入可选 AI 语音，可在后端配置兼容 TTS API 后使用，默认关闭。普通聊天接口和模型不等于 TTS；需要明确支持音频输出的服务、模型、音色、鉴权及计费。由后端保存密钥和调用服务，音频缓存在服务器持久目录，数据库保存摘要和额度；提供超时、容量和每日次数限制，详见 `fluxword-reliability.md`。本次未启用或调用收费语音服务。

源码在 `D:/Study/Project/flux-word/src/speech.ts`、`src/components/Pronunciation.vue`。原发布页的 `library.js` 选书功能已迁回 `BookPicker.vue`，词库初始化保持空词库，不恢复旧示例词。统一站点继续使用现有 PostgreSQL Java 后端；网页升级不要从旧独立项目覆盖后端。

```powershell
# 在 FluxWord 源码项目中
npm test
npm run build
# 在 DLT 项目中
python modules/fluxword/scripts/sync_fluxword.py --source D:/Study/Project/flux-word --frontend-only
python -m unittest modules.fluxword.tests.test_sync_fluxword tests.test_site tests.test_release_package
python scripts/build_server_release.py
```

`modules/fluxword/tests/browser_fluxword_speech.cjs` 用 Playwright 加载实际发布网页，模拟账号、学习 API 与语音引擎，检查播放/停止、口音、例句、切词、错误、拼写答案可见性、选书、窄屏与不支持的浏览器。不接生产数据库、不请求真实 TTS；截图在 `runtime/speech-qa/`。需要安装 Playwright，或通过 `PLAYWRIGHT_MODULE` 指定其绝对模块路径。语音调用和状态已自动验证，实际扬声器音质仍取决于用户设备。

2026-12-04：口音和语速统一在设置页修改，提供 hello 试听。所有单词与例句播放共用此偏好；卡片不再显示发音选择框。复习作答前只提供单词朗读，作答后才出现例句朗读。

2026-12-04 就近播放：`Pronunciation` 每个实例只负责一个文本，单词旁和英文例句旁各放一个 SVG 图标按钮；设置页试听保留文字标签。`BrowserSpeech` 按同一个浏览器引擎协调活动实例，开始另一段会停止上一段并清理上一按钮状态，旧回调和闲置组件卸载不影响正在播放的实例。

2026-12-04 Windows 原生包验收：`modules/fluxword/tests/native_fluxword_smoke.cjs` 使用隔离账号和应用配置启动实际打包的 Windows 应用，API 使用测试数据，系统语音不模拟。本机检测到 3 个中文音色、没有英语音色；单词和例句播放均验证了“请先安装英语语音包后重试”的提示。Windows 可在“设置 → 时间和语言 → 语音”中添加英语语音，再重启应用。此次未验证英文实际出声、扬声器听感或手机实机。

2026-12-04 朗读状态修复：同口音优先设备本地声音，恢复暂停的引擎；12 秒没有开始回调时取消并显示“语音引擎没有响应”，开始后按文本长度估计结束时限，上限 180 秒。自然结束、失败、停止、切词和卸载均清理超时；旧回调不影响新播放。自动验证覆盖不发送开始、开始后不结束及重试，不以界面播放动画作为实际出声的证明。
