# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP84 r1**（`1.6.0.84-typed.20261228-r1`）。Android versionCode 为 **1228100**。英文版为 PvP64。

## 下载

[PvP84 r1 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.84-pvp84-r1) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r1/PvZ-PvP-Native-20261228-pvp84-r1.zip) | 完整解压后运行“启动PvP.cmd” |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r1/PvZ-PvP-Native-1.6.0.84-typed.20261228-r1-1228100-pvp84r1-20261228-b.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r1/develop-PvZ-PvP-Native-20261228-pvp84-r1.zip) | 源码、生成器、冻结生产阶段与验证记录 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r1/PvZ-PvP84-AI-r1.zip) | 与内置版本一致，沿用 PvP83 r4 的策略权重 |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r1/zh-SHA256SUMS.txt) | 核对上述四个包 |

## 本次更新

联机双方请一起更新到 PvP84。安装前保留存档和回放。Windows 版完整解压后运行“启动PvP.cmd”，Android 版使用 ARM64 安装包。

## 战斗与操作

- 修复吸金磁僵尸发放铁桶的计时问题，恢复正常行动后按剩余时间继续计时。
- 点击新墓碑时，出兵目标和预览优先使用当前指向的墓碑。可在设置中关闭“记住出兵墓碑”。
- 放置预览可在单位模型和手持卡牌之间切换。手持模式在指针或触摸位置显示卡牌名片，适配窗口缩放和战场视距。教程补充了对应操作。
- 戴夫因生命值降至阈值而升空气球时，可以按取消键解除飞行。

## 数值与秘籍

- 阳光藤蔓 25 阳光，石块 15 阳光。睡莲、原始土豆地雷、火炬树桩各 12 血。缠绕海草冷却 12 秒。
- 「小喷」去掉额外 25 阳光消耗，夜晚仍加 25 阳光。小喷菇停火 2 秒后开始膨胀，从最小体型再用 8 秒回满。中途开火消耗已恢复的连射时间，击杀后保留余量。
- 「雷霆」的雷蘑菇为 12 血。
- 潜水僵尸 15 脑光，冷却 8 秒。海豚僵尸冷却 8 秒。黑路障僵尸 100 脑光，黑铁桶僵尸和毁灭菇僵尸各 150 脑光。黑撑杆僵尸冷却 36 秒。

## 界面与触屏

- 首页分为对战模式和闯关模式。开房、加入、本地演练等入口在对战模式内，返回可重新选择模式。
- 资源不足时卡牌保持暗色。BP 选卡后卡牌移向卡槽，倒计时下移到翻页按钮一行。
- 测试模式用卡牌图标选卡。补齐准备界面植物名片左侧边框，修复闯关移除末张卡后重复点击空槽引起的异常。
- 界面尺度、战场视距、音效和音乐音量支持拖动滑块与小步微调。调整安卓触屏按钮、左右手布局和放置操作。

本版继续使用 PvP83 r4 的 AI 策略。应用内更新的签名信任配置尚未启用，请从 GitHub 发布页下载完整安装包。

## 验证范围

Windows 全量回归覆盖 204 个模块、2366 项用例。2351 项通过，3 项断言失败，12 项报错。其中 15 项命中原有豁免，未豁免异常为 0，跳过和缺失均为 0。五项附加检查通过，发布包专项 18 组共 639 项通过。Android 已核验版本号、包名、签名连续性及资源，未在安卓真机上验收。

[版本说明](dev/更新说明-PvP84.md) · [验证摘要](docs/pvp84-r1-validation.json)

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

从 Git 克隆后如需运行全量回归，请将[物理测试参考数据](docs/pvp84-r1-physics-reference.zip)解压到仓库根目录，得到 `dev/references/bytecode/test_pvp_native_physics.json`。完整开发者包已包含解压后的文件。

`dev/` 对应 PvP84 r1 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP84.json](dev/MANIFEST-PvP84.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

生产内核位于 `dev/build/typed72-integrated-v44/source/src/sim/typed/`，组合层源位于 `dev/build/typed72-match-v1/`。Windows 默认使用 `%APPDATA%/PVZ-PvP-Native/pvp_userdata`。

## 英文版及其依赖

英文 PvP64 和其 Overlay 所需的 [PvP64 中文基础包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.0-pvp64)继续保留。

### English edition — [PvP64 EN](../../releases/tag/v1.6.0.0-pvp64-en)

| Asset | Use |
| --- | --- |
| `PVZ-Rouge-v1.6.0.0-PvP64-EN-Release-Package.zip` | Complete player package; run `launch_pvp_en.cmd` |
| `PVZ-Rouge-v1.6.0.0-PvP64-EN-Developer-Package.zip` | Complete English developer package |
| `PVZ-Rouge-v1.6.0.0-PvP64-EN-Android.apk` | Updates the English app in place; installs alongside Chinese |
| `PVZ-Rouge-v1.6.0.0-PvP64-EN-Overlay.zip` | Apply over this release's Chinese developer package to reconstruct the English developer package; requires the exact base ZIP |

English PvP64:

- 原版模式由游戏原引擎处理，对战使用独立规则。PC 存档位于 `%APPDATA%\PVZ-Rouge-PvP\pvp_userdata`。
- Windows 覆盖旧英文目录请运行 `更新旧英文版.cmd`；玩家数据、地图、回放与已有中继配置保留，覆盖前备份。
- Android 英文包名 `org.pvzrouge.pvzpvp.en`，可与中文版并存。

## 许可与归属

- 本项目自己编写的部分（C++ 源码、PvP 规则源码、反编译器、翻译与测试／构建工具、文档）以 [MIT 许可](LICENSE) 发布，转载或改作请保留版权声明；适用范围见 [NOTICE](NOTICE)。
- 原版肉鸽游戏的代码（含 `extract/original`、`extract/live` 中的反编译结果）与数据归原作者所有，不在 MIT 许可范围内；公开它们仅供研究与改版参考。原作者如有异议请提 Issue，会及时处理。
- 植物大战僵尸的名称、图片、音乐与音效归 PopCap Games / Electronic Arts。本项目为非商业粉丝作品。
- Terraria 相关名称、原版图像与音效属于其权利人；来源记录见 `dev/extract/assets/terraria/`，不属于本项目 MIT 许可范围。
- `third_party/` 中的 SDL2 系列、nlohmann/json、zlib 沿用各自的许可。

每个 Release 提供附件 SHA256，ZIP 内另有逐文件校验清单。分发包不含个人存档和签名私钥。
