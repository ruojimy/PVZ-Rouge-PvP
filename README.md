# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP81 r1**（`1.6.0.81-typed.20261202-r1`）。Android versionCode 为 **1202094**。英文版为 PvP64。

## 下载

[PvP81 r1 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.81-pvp81-r1) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.81-pvp81-r1/PvZ-PvP-Native-20261202-pvp81-r1.zip) | 完整解压后运行「启动PvP.cmd」 |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.81-pvp81-r1/PvZ-PvP-Native-1.6.0.81-typed.20261202-r1-1202094-pvp81-20261202-a.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.81-pvp81-r1/develop-PvZ-PvP-Native-20261202-pvp81-r1.zip) | 源码、生成器、冻结生产阶段和配套验证 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.81-pvp81-r1/PvZ-PvP80-AI-v1.zip) | 独立更新选卡和席位策略，包含使用说明（与 PvP81 内置策略一致） |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.81-pvp81-r1/zh-SHA256SUMS.txt) | 核对上述四个包 |

## PvP81 更新

- 海盗船长冷却 32 秒；光疗路灯花 100 阳光、可空中种植，7×7 范围每秒 2 点伤害并穿过二类防具。
- 2v2 共享天降阳光整颗记给拾取席位；合作抽奖 AI 固定携带随机模仿者；AI 名称每个新房间独立抽取。
- 单人、合作我是僵尸所有地图从第五行开始生成植物；空中植物的藤蔓、南瓜预览读取实际套种状态。
- 修复 Windows 房主在中文用户目录下超时选卡时的系统错误 1113；开发者压缩包改以 develop 开头。
- 完整改动与验证范围见[版本说明](dev/更新说明-PvP81.md)和[验证摘要](docs/pvp81-r1-validation.json)。

r1 已进行 52 个定向场景、Windows 成包冒烟、四进程联机选卡及 Android 签名连续性核验；本版未重跑全量回归，未完成 Android 真机及产品验收。

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

`dev/` 对应 PvP81 r1 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP81.json](dev/MANIFEST-PvP81.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
