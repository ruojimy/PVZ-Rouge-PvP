# PVZ-Rouge · 对战模式（PvP）

中文版最新正式版为 **PvP83 r4**（`1.6.0.83-typed.20261223-r4`）。Android versionCode 为 **1223100**。英文版为 PvP64。

## 下载

[PvP83 r4 正式发布页](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/v1.6.0.83-pvp83-r4) · [历史版本](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/)

| 附件 | 用途 |
| --- | --- |
| [Windows 玩家包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r4/PvZ-PvP-Native-20261223-pvp83-r4.zip) | 完整解压后运行「启动PvP.cmd」 |
| [Android ARM64](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r4/PvZ-PvP-Native-1.6.0.83-typed.20261223-r4-1223100-pvp83r4-20261223-d.apk) | 同签名旧版可覆盖安装 |
| [完整开发者包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r4/develop-PvZ-PvP-Native-20261223-pvp83-r4.zip) | 源码、生成器、冻结生产阶段和配套验证 |
| [独立 AI 策略包](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r4/PvZ-PvP83-AI-r4.zip) | 僵尸选卡、禁卡升级至第二轮 B3，保留原植物选卡与局内策略（附 `.sha256` 校验与热替换说明） |
| [SHA-256 清单](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/download/v1.6.0.83-pvp83-r4/zh-SHA256SUMS.txt) | 核对上述四个包 |

## PvP83 r4 更新

- 金盏花冷却改为16秒。磁力菇白天15阳光，夜晚40阳光。
- 「磁力」不再锁定前体。磁力菇、吸金磁和魅惑后的吸金磁僵尸可以全图吸铁。成功吸附后，技能冷却减半。植物还会让种植者对应卡牌的剩余冷却减半。未带秘籍时，魅惑吸金磁僵尸和吸金磁都按横纵距离之和9格吸铁。
- 仙人掌能直接种在沙上。寒冰射手、冰冻生菜和寒冰辣椒能直接种在雪上。模仿者遵循复制目标的地形规则。
- 单人和双人闯关均按可用前体判断多前体秘籍的商店和奖励资格，修正「我是僵尸」守方缺少对应植物时仍可抽到相关秘籍的问题。
- 精简金盏花、生产者、墓碑和秘籍的图鉴，把生产保护、墓碑照料和秘籍占槽规则集中到教程第一课。
- 改进联机客户端补帧。收包不均时，普通速度下的插值窗口上限从50毫秒提高至120毫秒，慢动作上限提高至160毫秒。客机遇到连续短包时保留少量插值时间，减少画面停顿。血量、资源和操作确认即时更新。
- 房主发送回放时优先使用本局存档下的回放目录暂存。Windows 系统临时目录不可写时，仍可正常发送。
- 胜率模式更新僵尸选卡与禁卡模型，采用第二轮B3。保留原植物选卡及局内策略。独立AI包与游戏内置版本一致。

联机玩家请一起更新至 r4。

Windows 和 Android 共用生产战斗规则。Windows 已通过 16 组共 618 项定向回归及打包启动检查，安卓已核验签名连续性、版本号及包内资源。本次未重跑全量回归，未做安卓真机验收。

详见[版本说明](dev/更新说明-PvP83.md)和[验证摘要](docs/pvp83-r4-validation.json)。

## 神经网络 AI 研究

独立的[神经网络AI板块](ai-nn/README.md)：提供Windows即用研究包、模型/checkpoint、216组语料、训练工具、完整源码及验证报告。[研究下载](https://github.com/ruojimy/PVZ-Rouge-PvP/releases/tag/ai-nn-20261114-r1)。该研究包为 11-14 冻结版本；正式游戏默认 AI 及行为以当前发行说明为准。

## 历史待办

[旧待办清单](待办清单.md) 是 74.3 r2 时的快照，未逐项更新；不要把其条目状态视为当前验收结果。

## 源码与升级

`dev/` 对应 PvP83 r4 开发者包，研究数据等 Git 忽略项随相应下载发布。发行清单和逐文件 SHA-256 见 [MANIFEST-PvP83.json](dev/MANIFEST-PvP83.json) 和 [SHA256SUMS.txt](dev/SHA256SUMS.txt)。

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
