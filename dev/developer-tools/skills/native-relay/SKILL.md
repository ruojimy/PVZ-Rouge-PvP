---
name: native-relay
description: "运行独立relay并验证原生客户端，调用指定的原生游戏或独立工具并保存验证证据。"
---

# 运行独立relay并验证原生客户端

使用范围与验收状态以migration-matrix.json和VALIDATION.md为准。

中继和健康检查只用标准库。relay-test 临时监听 127.0.0.1 随机端口并实际使用原生 RelayHostTransport/RelayClientTransport 双向传输，随后停止服务。前台服务使用 `python -I -X utf8 tools/relay/relay_server.py --config tools/relay/config.example.json`。健康检查使用 `python -I -X utf8 tools/relay/health.py 127.0.0.1 --port 24562`。示例配置仅监听本机。公网部署需要单独配置和实测。

来源版本：PvP71 developer ZIP。原始路径与SHA见 [迁移对照表](../../migration-matrix.json)，配套接口见 [协议](../../sdk/protocol.md)。

中继通过 `relay_traffic` 日志记录逐房和逐局出站字节、连接时长及分开的玩家和观战用量。未知玩法保留 `unknown`。逐房已经包含逐局流量，使用其中一种口径汇总。统计范围是中继转发的游戏帧，云平台账单还可能涵盖协议开销、重传及其他出站流量。

```sh
journalctl -u pvz-relay --since today -o cat --no-pager -g 'relay_traffic ' | python3 tools/relay/traffic_report.py --scope room
```

查询逐局汇总时把 `--scope` 改为 `match`。

在任意工作目录，显式指定游戏与输出目录：

```powershell
python -I -X utf8 "<扩展>/tools/pvz_tools.py" --game "<游戏目录>" --work "<证据目录>" relay-test
```

工具不会自动发现开发源码、复制玩家存档或安装全局技能。错误时读取summary.json和paths.json；不得把格式检查成功视为游戏已接受。
