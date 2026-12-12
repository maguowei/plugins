# agy

Antigravity CLI（`agy`）本地效率与统计 skill 集合，后续 `agy` 相关的辅助工具 skill 也放在这里。

| Skill | 作用 |
| --- | --- |
| `agy:agy-usage` | 只读统计本机 `agy` 历史 token 用量与缓存命中率，支持按日期、指定日期范围、按月、全量总览与按模型拆分；无参数默认展示最近 7 天每日明细与历史总量 |

## 安装

```bash
/plugin install agy@maguowei-plugins
```

## 使用

支持直接用自然语言触发（如「看看最近一周 agy 用量和缓存命中率」「统计 12 月 agy 用量」），也可显式调用：

```bash
/agy:agy-usage                      # 默认：最近 7 天每日明细 + 历史总量
/agy:agy-usage --date 2026-12-12    # 单日统计
/agy:agy-usage --from 2026-12-01 --to 2026-12-12  # 日期范围
/agy:agy-usage --monthly            # 按月汇总
/agy:agy-usage --month 2026-12      # 指定月份明细与合计
/agy:agy-usage --total --by-model   # 历史总量 + 按模型拆分
```

## 数据口径

- 只读扫描 `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl`（默认按系统本地时区划分日期，默认包含子代理会话）。
- `总输入 = input_tokens + cache_read_tokens`（兼容未来 `cache_creation_tokens`），`总用量 = 总输入 + output_tokens`，`缓存命中率 = cache_read_tokens / 总输入`。
