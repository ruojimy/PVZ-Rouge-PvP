# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP83 r3**（`1.6.0.83-typed.20261221-r3`）。Android versionCode 为 **1221102**。英文版为 PvP64。

## 下载

[PvP83 r3 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.83-pvp83-r3) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r3/PvZ-PvP-Native-20261221-pvp83-r3.zip) | 完整解压后运行「启动PvP.cmd」 |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r3/PvZ-PvP-Native-1.6.0.83-typed.20261221-r3-1221102-pvp83r3-20261221-a.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r3/develop-PvZ-PvP-Native-20261221-pvp83-r3.zip) | 源码、生成器、冻结生产阶段和配套验证 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r3/PvZ-PvP83-AI-r3.zip) | 合入 2026-12-21 新训练胜率模式选卡/禁卡模型与局内策略（附 `.sha256` 校验与热替换说明） |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r3/zh-SHA256SUMS.txt) | 核对上述四个包 |

## PvP83 r3 更新

- **新训练 AI 模型合入**：在 7+7 胜率模式原生轮选与禁卡规则下完成协同训练与双边盲测门控（僵尸头 `r2b` 对基线 `warm-coev-best` 264 对盲测 `194:136`、净胜 `+58`，`p=3.58e-8`；对原线上 `r30` 植物 `218:105 (+113)`、僵尸 `252:232 (+20)`，超时率同步下降）。
- **AI 包热替换解耦架构升级**：C++ 推理宿主支持 `pvz-ranked-fast-draft-2` 与 `pvz-seat-policy-v2` 动态隐元宽度/多层 `layers`、`shortlist_mode`（含 `"all_legal"` 全合法集打分）与确定性温度开关、`enabled_heads` 局内子头开关与无痛回退 `r22`、宽松规则兼容校验，以及 PC/Android 独立 AI 包 `.sha256` 完整性校验与不兼容自动回退内置默认包。
- **数值、贴图与缺陷修复**：矿工僵尸调整为 `40` 脑光 / `28` 秒冷却；投篮车僵尸基础 `200` 脑光、携带坤坤秘籍 `300` 脑光、叠加大运再 `+50`（单大运 `250`、坤坤+大运 `350`）；钩索僵尸更换为普通弯铁钩像素贴图（手持末端对齐手掌、左右镜像与吸附居中一致）；修复投篮车僵尸未带坤坤也能锁 1 血的 Bug；修复双召集旗帜与不跟随单位（2v2 团队共享坤坤、斩首行动雪人、普通雪人蓝旗、飞贼僵尸）的 4 处联动问题。
- 完整改动（含 PvP83 r2/r1）与验证范围见[版本说明](dev/更新说明-PvP83.md)和[验证摘要](docs/pvp83-r3-validation.json)。

PvP83 r3 在当前生产二进制上完成了 15 组共 607 个定向场景（含新增 `pvp83r3` AI 热替换宿主验证、`pvp83r2` 与 `pvp83` 等全部回归组）、Windows 成包与本机启动冒烟，以及 Android 同签名覆盖升级条件与逐资源校验（承接 PvP83 r1 204/204 模块全量回归基线）；未完成 Android 真机手动试玩及产品验收。

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

`dev/` 对应 PvP83 r3 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP83.json](dev/MANIFEST-PvP83.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
