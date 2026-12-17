# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP83**（`1.6.0.83-typed.20261218-r1`）。Android versionCode 为 **1218100**。英文版为 PvP64。

## 下载

[PvP83 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.83-pvp83-r1) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r1/PvZ-PvP-Native-20261218-pvp83-r1.zip) | 完整解压后运行「启动PvP.cmd」 |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r1/PvZ-PvP-Native-1.6.0.83-typed.20261218-r1-1218100-pvp83-20261218-a.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r1/develop-PvZ-PvP-Native-20261218-pvp83-r1.zip) | 源码、生成器、冻结生产阶段和配套验证 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r1/PvZ-PvP83-AI-r1.zip) | 适配 PvP83 244 张卡池的选卡、禁卡与胜率模式局内策略，包含使用说明 |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r1/zh-SHA256SUMS.txt) | 核对上述四个包 |

## PvP83 更新

- **新增僵尸秘籍「腐化」**（不锁前体，棕色草坪图标）：僵尸豌豆及其红火、蓝火过火态命中草坪与石块可将其破坏（包括地图自然结构与卡牌放置的，基岩除外；被魅惑的植物方豌豆与旋转菠萝反弹的豌豆不触发）。
- **新增植物秘籍「透视」**（锁定前体「玉米加农炮」，红色发射按键图标）：玉米加农炮炮弹途径方块、水面与敌方单位时不再提前触发爆炸，仅在玩家指定的发射落点处爆炸。
- **植物数值调整**：忧郁蘑菇 150 阳光 / 28 秒冷却；芦笋战机 225 阳光；石块 24 秒冷却；草坪 40 秒冷却。
- **僵尸数值调整**：水上脑光墓碑 8 秒冷却；水上双生脑光墓碑 16 秒冷却；水上成长脑光墓碑 8 秒冷却；气球僵尸 0 脑光；矿工僵尸 60 脑光；雪人僵尸 48 秒冷却（斩首行动 36 秒）；铁桶僵尸 32 秒冷却；鸭子铁桶僵尸 16 秒冷却；垃圾桶僵尸 20 秒冷却；铁桶钢门僵尸 36 秒冷却。
- **联机与数据同步**：选房与禁选阶段默认开启大厅快照去重（`PVP_LOBBY_SNAPSHOT_DEDUP=1`）；图鉴精简/详细文本、烘焙卡面图标、合作僵尸秘籍池（加入腐化）及 AI 选卡策略包（244 张卡）同步更新。
- 完整改动与验证范围见[版本说明](dev/更新说明-PvP83.md)和[验证摘要](docs/pvp83-r1-validation.json)。

PvP83 在当前生产二进制上完成了完整全量回归（204/204 模块，2351 PASS，15 项既有 CPython 专用测试豁免，0 项未豁免失败，5 项生产门禁全部通过）、13 组共 593 个定向场景、Windows 成包与本机启动冒烟，以及 Android 同签名覆盖升级条件与逐资源校验；未完成 Android 真机手动试玩及产品验收。

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

`dev/` 对应 PvP83 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP83.json](dev/MANIFEST-PvP83.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
