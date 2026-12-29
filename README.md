# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP84 r3**（`1.6.0.84-typed.20261229-r3`）。Android versionCode 为 **1229101**。英文版为 PvP64。

## 下载

[PvP84 r3 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.84-pvp84-r3) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r3/PvZ-PvP-Native-20261229-pvp84-r3.zip) | 完整解压后运行“启动PvP.cmd” |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r3/PvZ-PvP-Native-1.6.0.84-typed.20261229-r3-1229101-pvp84r3-20261229-a.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r3/develop-PvZ-PvP-Native-20261229-pvp84-r3.zip) | 源码、生成器、冻结生产阶段与验证记录 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r3/PvZ-PvP84-AI-r3.zip) | 与内置版本一致，沿用 PvP84 r1 的策略权重 |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.84-pvp84-r3/zh-SHA256SUMS.txt) | 核对上述四个包 |

## 本次更新

联机双方请一起更新到 r3。Windows 版完整解压后运行「启动PvP.cmd」。Android 版为 ARM64，可在同签名旧版上覆盖安装。

## 植物

- 胆小菇、海蘑菇各 15 阳光，毁灭菇 125 阳光。忧郁蘑菇 12 生命。
- 黄金蓓蕾冷却 36 秒，开局冷却 18 秒。冰瓜投手、寒冰菇可直接种在雪上。
- 水兵额外消耗 25 阳光。雷霆将大喷菇替换为 75 阳光、12 生命的雷蘑菇。蘑菇夜间仍多消耗 25 阳光。
- 啃咬雷蘑菇会眩晕 0.75 秒。海盗鹦鹉和乌鸦啃咬大蒜或携带体香的植物戴夫时同样眩晕 0.75 秒。

## 僵尸

- 梯子僵尸 100 脑光，传送带僵尸 125 脑光、冷却 32 秒。
- 稻草人和垃圾桶僵尸各 40 脑光。垃圾桶僵尸冷却 28 秒，气球僵尸冷却 32 秒。
- 撤销机枪僵尸的 8 点基础防御，携带散弹攻击时仍获得 16 点防御。
- 毁灭菇僵尸和小丑僵尸在冰冻或减速时不会自爆。小丑僵尸在此期间也无法手动引爆。

## 僵尸秘籍

- 威压使植物间隔延长 15%。体育生提高移速 25%，斩首行动使雪人僵尸移速提高 50%。
- 蹦蹦使两种蹦蹦僵尸获得 10 点防御。阿姆斯特朗使报纸僵尸冷却缩短 25%。
- 僵王出品使防具生命提高 30%，穿戴时获得 6 点防御，最后一件防具破损后失效。吸金磁赠送的铁桶和二手防具也受益。
- 二手防具保留 75% 防具生命。僵王出品只计算一次。
- 汇流取消加速。任一召集旗 6 格内的己方僵尸防御增加 3 点，死亡自动收集 15 脑光。双旗重叠只计算一次。
- 豌豆秘籍下，僵尸戴夫射出的普通、红火和蓝火豌豆均可触发腐化。

## 界面

主菜单的「检查更新」页新增可翻页的版本与平衡调整说明，离线也可阅读。

## 验证范围

本次为小版本更新，Windows 定向验证共 14 组、640 个场景，全部通过。覆盖卡牌费用与冷却、雪地种植、秘籍叠加、防具转移、冰冻自爆与更新页交互。未重跑全量回归。已核对 Android 版本、包名、签名连续性、原生库及资源，未在安卓真机上验收。

[版本说明](dev/更新说明-PvP84.md) · [验证摘要](docs/pvp84-r3-validation.json)

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

从 Git 克隆后如需运行全量回归，请将[物理测试参考数据](docs/pvp84-r1-physics-reference.zip)解压到仓库根目录，得到 `dev/references/bytecode/test_pvp_native_physics.json`。完整开发者包已包含解压后的文件。

`dev/` 对应 PvP84 r3 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP84.json](dev/MANIFEST-PvP84.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
