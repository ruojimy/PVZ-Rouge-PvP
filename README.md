# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP82 r5**（`1.6.0.82-typed.20261213-r5`）。Android versionCode 为 **1213099**。英文版为 PvP64。

## 下载

[PvP82 r5 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.82-pvp82-r5) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.82-pvp82-r5/PvZ-PvP-Native-20261213-pvp82-r5.zip) | 完整解压后运行「启动PvP.cmd」 |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.82-pvp82-r5/PvZ-PvP-Native-1.6.0.82-typed.20261213-r5-1213099-pvp82r5-20261213-a.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.82-pvp82-r5/develop-PvZ-PvP-Native-20261213-pvp82-r5.zip) | 源码、生成器、冻结生产阶段和配套验证 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.82-pvp82-r5/PvZ-PvP82-AI-r5.zip) | 独立更新选卡、禁卡和胜率模式局内策略，包含使用说明（与 PvP82 r5 内置策略一致） |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.82-pvp82-r5/zh-SHA256SUMS.txt) | 核对上述四个包 |

## PvP82 更新

- 解除封印重做：放置不限距离；联机方向键或点击小地图移动视角，取消键归位；视野内己方僵尸与墓碑免伤 15%；僵尸戴夫初始生命 -16。
- 植物僵尸秘籍只转化被僵尸方击倒、且有专属植物僵尸的卡（火爆辣椒、毁灭菇、倭瓜自毁仍转化）；修复寒冰辣椒召唤辣椒僵尸。
- 密植时南瓜头、藤蔓与抓人草根部优先承受啃咬和远程攻击；忧郁菇对僵尸戴夫每次 1 伤害；遗骸、散弹攻击、萝卜伞秘籍增强。
- r3 数值：雪人僵尸、死神僵尸冷却 40 秒；玉米加农炮 300、向日葵 60 阳光；伴舞僵尸 60、撑杆跳僵尸与海豚僵尸 25 脑光。
- r3 秘籍：蓝火树桩生命 72；正午间隔 -25%（场上无植物时共 -50%）；龙蒺藜可吞三种巨人；地雷生命 +100%；斩首行动雪人冷却 -25%、移速 +25%；黄油定住僵尸时间 +50%；魅惑秘籍下被魅惑僵尸受踩踏与立棍砸击减半。
- 拾取音效只播放自己的并降低音量；换曲淡出淡入；小地图按地图比例；本地演练与测试模式不自动存回放。
- 图鉴默认精简版；合作抽奖、合作我是僵尸打开选卡自动取消准备；单人闯关与合作难度重启后保留；删除材质包后背景立即恢复。
- r4 AI：选卡与禁卡换用新训练的选卡头，胜率模式配对测试对旧版只赢局 植物 37:14、僵尸 72:10；胜率模式 1v1 植物局内策略开局更重经济、中期多建防线，配对测试 114:66。规则不变。
- r5 AI：胜率模式 1v1 僵尸局内策略调整，按游戏内实际选卡方式的配对测试 3424 对中只赢局 593:314，超时局几乎减半；局内策略偏移改为 AI 包数据，以后换 AI 包即可更新。规则不变。
- 完整改动与验证范围见[版本说明](dev/更新说明-PvP82.md)和[验证摘要](docs/pvp82-r5-validation.json)。

r5 在成包后进行了 12 组共 589 个定向场景、Windows 成包冒烟及 Android 同签名覆盖升级条件核验；未完成 Android 真机及产品验收。

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

`dev/` 对应 PvP82 r5 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP82.json](dev/MANIFEST-PvP82.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
