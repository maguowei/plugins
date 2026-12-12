---
name: agy-usage
description: 只读统计本机 Antigravity CLI（agy）的历史 token 用量与缓存命中率，支持按日期、指定日期范围、按月、总量与按模型拆分；无参数默认展示最近 7 天每日明细与历史总量。用户要查询 agy 用量、token 消耗、缓存命中率、按天/按月/按日期区间统计 agy 使用情况时使用。
---

# 统计 agy 用量

只读运行同级目录下的 `scripts/agy_usage.py`，从 `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl` 聚合本地 `agy` token 用量与缓存命中率，直接向用户输出统计结果。不修改任何文件。

## 执行方式

将用户请求映射为对应参数并运行一次命令（`<skill-dir>` 为本文件所在目录）：

```bash
python3 <skill-dir>/scripts/agy_usage.py [参数]
```

常用参数映射：

| 用户意图 | 参数 |
| --- | --- |
| 默认 / 未指定范围 | 无参数（输出最近 7 天每日明细 + 历史总量） |
| 某一天（今天 / 昨天 / 指定日期） | `--date today` / `--date yesterday` / `--date YYYY-MM-DD` |
| 最近 N 天 | `--days N` |
| 全部有记录的每日明细 | `--daily` |
| 指定日期范围 | `--from YYYY-MM-DD --to YYYY-MM-DD`（可单边指定） |
| 按月汇总全部月份 | `--monthly` |
| 查看某个月（含该月每日明细与月合计） | `--month YYYY-MM` |
| 仅看历史总量 | `--total` |
| 按模型拆分 | 追加 `--by-model` |
| 排除子代理会话 | 追加 `--exclude-subagents` |
| 精确整数 / JSON 输出 | 追加 `--raw` / `--format json` |
| 指定时区 / 数据目录 | `--tz Asia/Shanghai` / `--data-dir <path>` |

## 口径说明

- `agy` 的 `input_tokens` 不含缓存读取：`总输入 = input_tokens + cache_read_tokens`（兼容 `cache_creation_tokens`），`总用量 = 总输入 + output_tokens`，`缓存命中率 = cache_read_tokens / 总输入`。
- 时间默认按系统本地时区换算，默认包含子代理会话；脚本输出已包含口径摘要与表格，直接呈现给用户即可，有需要时附一句重点观察（如近期缓存命中率变化或高消耗模型）。
- 若用户同时询问当前 5h / weekly 剩余配额，可额外运行只读命令 `agy usage` 补充。
