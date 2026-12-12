#!/usr/bin/env python3
"""Read-only token usage and cache hit rate statistics for Antigravity CLI (agy)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass
class TurnRecord:
    conv_id: str
    local_dt: datetime
    model: str
    uncached_input: int
    cache_read: int
    cache_write: int
    output: int
    is_subagent: bool

    @property
    def total_input(self) -> int:
        return self.uncached_input + self.cache_read + self.cache_write

    @property
    def total_tokens(self) -> int:
        return self.total_input + self.output


@dataclass
class Bucket:
    convs: set[str] = field(default_factory=set)
    subagent_convs: set[str] = field(default_factory=set)
    turns: int = 0
    subagent_turns: int = 0
    uncached_input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    subagent_total_tokens: int = 0

    def add(self, rec: TurnRecord) -> None:
        self.convs.add(rec.conv_id)
        self.turns += 1
        self.uncached_input += rec.uncached_input
        self.cache_read += rec.cache_read
        self.cache_write += rec.cache_write
        self.output += rec.output
        if rec.is_subagent:
            self.subagent_convs.add(rec.conv_id)
            self.subagent_turns += 1
            self.subagent_total_tokens += rec.total_tokens

    @property
    def total_input(self) -> int:
        return self.uncached_input + self.cache_read + self.cache_write

    @property
    def total_tokens(self) -> int:
        return self.total_input + self.output

    @property
    def cache_hit_rate(self) -> float | None:
        if self.total_input <= 0:
            return None
        return self.cache_read / self.total_input

    def to_dict(self) -> dict[str, Any]:
        return {
            "sessions": len(self.convs),
            "subagent_sessions": len(self.subagent_convs),
            "turns": self.turns,
            "subagent_turns": self.subagent_turns,
            "uncached_input": self.uncached_input,
            "cache_read": self.cache_read,
            "cache_write": self.cache_write,
            "total_input": self.total_input,
            "output": self.output,
            "total_tokens": self.total_tokens,
            "cache_hit_rate": round(self.cache_hit_rate, 6) if self.cache_hit_rate is not None else None,
        }


def parse_tz(tz_spec: str | None) -> tuple[tzinfo, str]:
    if not tz_spec:
        local = datetime.now().astimezone()
        tz = local.tzinfo or timezone.utc
        return tz, local.strftime("%Z (UTC%z)").strip()

    spec = tz_spec.strip()
    if spec.upper() == "UTC":
        return timezone.utc, "UTC"

    m = re.fullmatch(r"(?:UTC)?([+-])(\d{1,2})(?::?(\d{2}))?", spec, re.IGNORECASE)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hours = int(m.group(2))
        minutes = int(m.group(3) or "0")
        if hours > 23 or minutes > 59:
            raise ValueError(f"invalid timezone offset: {tz_spec}")
        tz = timezone(timedelta(hours=sign * hours, minutes=sign * minutes))
        return tz, f"UTC{m.group(1)}{hours:02d}:{minutes:02d}"

    try:
        tz = ZoneInfo(spec)
        return tz, spec
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"unknown timezone: {tz_spec}") from exc


def parse_date_arg(raw: str, today: date) -> date:
    low = raw.strip().lower()
    if low == "today":
        return today
    if low == "yesterday":
        return today - timedelta(days=1)
    try:
        return date.fromisoformat(low)
    except ValueError as exc:
        raise ValueError(f"invalid date (expected YYYY-MM-DD, today, or yesterday): {raw}") from exc


def parse_month_arg(raw: str) -> tuple[date, date]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", raw.strip())
    if not m:
        raise ValueError(f"invalid month (expected YYYY-MM): {raw}")
    year, month = int(m.group(1)), int(m.group(2))
    if not (1 <= month <= 12):
        raise ValueError(f"invalid month: {raw}")
    start = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, next_month - timedelta(days=1)


def parse_timestamp(raw: str, target_tz: tzinfo) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(target_tz)


def load_subagent_ids(data_dir: Path) -> set[str]:
    db_path = data_dir / "conversation_summaries.db"
    if not db_path.is_file():
        return set()
    uri = f"file:{db_path.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    except sqlite3.Error:
        return set()
    try:
        rows = conn.execute(
            "SELECT conversation_id FROM conversation_summaries "
            "WHERE parent_conversation_id != '' OR nesting_depth > 0"
        ).fetchall()
        return {str(r[0]) for r in rows if r and r[0]}
    except sqlite3.Error:
        return set()
    finally:
        conn.close()


def load_records(
    data_dir: Path,
    target_tz: tzinfo,
    exclude_subagents: bool,
) -> tuple[list[TurnRecord], int]:
    brain_dir = data_dir / "brain"
    if not brain_dir.is_dir():
        return [], 0

    subagent_ids = load_subagent_ids(data_dir)
    records: list[TurnRecord] = []
    malformed_lines = 0

    for tpath in sorted(brain_dir.glob("*/.system_generated/logs/transcript.jsonl")):
        conv_id = tpath.parents[2].name
        is_sub = conv_id in subagent_ids
        if exclude_subagents and is_sub:
            continue
        try:
            fh = tpath.open("r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    malformed_lines += 1
                    continue
                if not isinstance(obj, dict):
                    continue
                if not any(k in obj for k in ("input_tokens", "cache_read_tokens", "output_tokens")):
                    continue
                local_dt = parse_timestamp(str(obj.get("created_at") or ""), target_tz)
                if local_dt is None:
                    continue
                records.append(
                    TurnRecord(
                        conv_id=conv_id,
                        local_dt=local_dt,
                        model=str(obj.get("model") or "unknown"),
                        uncached_input=int(obj.get("input_tokens") or 0),
                        cache_read=int(obj.get("cache_read_tokens") or 0),
                        cache_write=int(
                            obj.get("cache_creation_tokens") or obj.get("cache_write_tokens") or 0
                        ),
                        output=int(obj.get("output_tokens") or 0),
                        is_subagent=is_sub,
                    )
                )

    return records, malformed_lines


def fmt_num(n: int, raw: bool) -> str:
    if raw:
        return f"{n:,}"
    abs_n = abs(n)
    if abs_n >= 999_950_000:
        return f"{n / 1_000_000_000:.2f}B"
    if abs_n >= 999_950:
        return f"{n / 1_000_000:.1f}M"
    if abs_n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_pct(rate: float | None) -> str:
    if rate is None:
        return "—"
    return f"{rate * 100:.1f}%"


def render_table(
    first_col: str,
    rows: list[tuple[str, Bucket]],
    total_bucket: Bucket | None,
    raw: bool,
    total_label: str = "**合计**",
) -> str:
    has_cache_write = any(b.cache_write > 0 for _, b in rows) or (
        total_bucket is not None and total_bucket.cache_write > 0
    )

    if has_cache_write:
        headers = [first_col, "会话", "轮次", "未缓存输入", "缓存写入", "缓存读取", "输出", "总量", "缓存命中率"]
        align = ["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:", "---:"]
    else:
        headers = [first_col, "会话", "轮次", "未缓存输入", "缓存读取", "输出", "总量", "缓存命中率"]
        align = ["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:"]

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(align) + " |",
    ]

    def row_cells(label: str, b: Bucket, bold: bool = False) -> str:
        vals = [
            f"{len(b.convs):,}",
            f"{b.turns:,}",
            fmt_num(b.uncached_input, raw),
        ]
        if has_cache_write:
            vals.append(fmt_num(b.cache_write, raw))
        vals.extend(
            [
                fmt_num(b.cache_read, raw),
                fmt_num(b.output, raw),
                fmt_num(b.total_tokens, raw),
                fmt_pct(b.cache_hit_rate),
            ]
        )
        if bold:
            vals = [f"**{v}**" for v in vals]
        return "| " + " | ".join([label, *vals]) + " |"

    for label, b in rows:
        lines.append(row_cells(label, b))
    if total_bucket is not None:
        lines.append(row_cells(total_label, total_bucket, bold=True))
    return "\n".join(lines)


def aggregate_by_key(records: list[TurnRecord], key_fn: Any) -> tuple[dict[str, Bucket], Bucket]:
    grouped: dict[str, Bucket] = defaultdict(Bucket)
    total = Bucket()
    for rec in records:
        grouped[key_fn(rec)].add(rec)
        total.add(rec)
    return grouped, total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only token usage and cache hit rate statistics for Antigravity CLI (agy)."
    )
    parser.add_argument("--daily", action="store_true", help="Show daily breakdown")
    parser.add_argument("--days", type=int, default=None, help="Last N days (inclusive of today)")
    parser.add_argument("--date", dest="single_date", default=None, help="Single date (YYYY-MM-DD, today, yesterday)")
    parser.add_argument("--from", dest="date_from", default=None, help="Start date inclusive (YYYY-MM-DD)")
    parser.add_argument("--to", dest="date_to", default=None, help="End date inclusive (YYYY-MM-DD)")
    parser.add_argument("--monthly", action="store_true", help="Show monthly breakdown")
    parser.add_argument("--month", default=None, help="Specific month (YYYY-MM)")
    parser.add_argument("--total", action="store_true", help="Show all-time total summary")
    parser.add_argument("--by-model", action="store_true", help="Include per-model breakdown")
    parser.add_argument("--exclude-subagents", action="store_true", help="Exclude subagent conversations")
    parser.add_argument("--raw", action="store_true", help="Show exact integer counts instead of K/M/B")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format")
    parser.add_argument("--tz", default=None, help="Timezone (e.g. Asia/Shanghai, UTC, +08:00)")
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("ANTIGRAVITY_CLI_DATA_DIR") or "~/.gemini/antigravity-cli",
        help="Antigravity CLI data directory",
    )
    args = parser.parse_args(argv)

    try:
        target_tz, tz_label = parse_tz(args.tz)
        today = datetime.now(target_tz).date()

        start_date: date | None = None
        end_date: date | None = None

        if args.single_date:
            d = parse_date_arg(args.single_date, today)
            start_date, end_date = d, d
        elif args.month:
            start_date, end_date = parse_month_arg(args.month)
        else:
            if args.date_from:
                start_date = parse_date_arg(args.date_from, today)
            if args.date_to:
                end_date = parse_date_arg(args.date_to, today)
            if args.days is not None:
                if args.days <= 0:
                    raise ValueError("--days must be a positive integer")
                end_date = end_date or today
                start_date = end_date - timedelta(days=args.days - 1)

        if start_date and end_date and start_date > end_date:
            raise ValueError(f"start date {start_date} is after end date {end_date}")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    data_dir = Path(args.data_dir).expanduser()
    all_records, malformed = load_records(data_dir, target_tz, args.exclude_subagents)
    if malformed:
        print(f"warning: skipped {malformed} malformed JSON lines", file=sys.stderr)

    # Determine view mode.
    has_explicit_filter = any(
        [args.single_date, args.month, args.date_from, args.date_to, args.days is not None]
    )
    is_default_view = not (args.daily or args.monthly or args.total or has_explicit_filter)

    if is_default_view:
        # Default: last 7 days daily breakdown + all-time total.
        mode = "default"
        start_date = today - timedelta(days=6)
        end_date = today
    elif args.monthly:
        mode = "monthly"
    elif args.total and not has_explicit_filter and not args.daily:
        mode = "total"
    else:
        mode = "daily"

    filtered = [
        r
        for r in all_records
        if (start_date is None or r.local_dt.date() >= start_date)
        and (end_date is None or r.local_dt.date() <= end_date)
    ]

    all_total = Bucket()
    for r in all_records:
        all_total.add(r)

    if not all_records:
        if args.format == "json":
            print(json.dumps({"data_dir": str(data_dir), "timezone": tz_label, "records": 0}, ensure_ascii=False, indent=2))
        else:
            print(f"在 `{data_dir}` 下未找到带 token 统计的 agy 对话记录。")
        return 0

    all_dates = [r.local_dt.date() for r in all_records]
    all_span = f"{min(all_dates)} ~ {max(all_dates)}"

    if mode == "monthly":
        grouped, range_total = aggregate_by_key(filtered, lambda r: r.local_dt.strftime("%Y-%m"))
        ordered_rows = [(k, grouped[k]) for k in sorted(grouped)]
        first_col = "月份"
    elif mode in ("default", "daily"):
        grouped, range_total = aggregate_by_key(filtered, lambda r: r.local_dt.strftime("%Y-%m-%d"))
        ordered_rows = [(k, grouped[k]) for k in sorted(grouped)]
        first_col = "日期"
    else:
        grouped, range_total = {}, all_total
        ordered_rows = []
        first_col = ""

    model_rows: list[tuple[str, Bucket]] = []
    if args.by_model:
        target_for_model = all_records if mode == "total" else filtered
        m_grouped, _ = aggregate_by_key(target_for_model, lambda r: r.model)
        model_rows = sorted(m_grouped.items(), key=lambda kv: kv[1].total_tokens, reverse=True)

    if args.format == "json":
        payload: dict[str, Any] = {
            "mode": mode,
            "data_dir": str(data_dir),
            "timezone": tz_label,
            "include_subagents": not args.exclude_subagents,
            "range": {
                "from": start_date.isoformat() if start_date else None,
                "to": end_date.isoformat() if end_date else None,
            },
            "all_time_span": all_span,
            "all_time_total": all_total.to_dict(),
        }
        if mode != "total":
            payload["rows"] = [{"key": k, **b.to_dict()} for k, b in ordered_rows]
            payload["range_total"] = range_total.to_dict()
        if args.by_model:
            payload["by_model"] = [{"model": m, **b.to_dict()} for m, b in model_rows]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    # Markdown output
    sub_note = "不含子代理" if args.exclude_subagents else "含子代理"
    out_parts: list[str] = [f"# agy 用量统计（时区：`{tz_label}` ｜ {sub_note}）"]

    if mode == "default":
        out_parts.append("")
        out_parts.append(f"## 最近 7 天（{start_date} ~ {end_date}）")
        out_parts.append("")
        if ordered_rows:
            out_parts.append(render_table(first_col, ordered_rows, range_total, args.raw, "**7 天合计**"))
        else:
            out_parts.append("最近 7 天无用量记录。")
        out_parts.append("")
        out_parts.append(f"## 历史总量（{all_span}）")
        out_parts.append("")
        out_parts.append(render_table("范围", [("全部历史", all_total)], None, args.raw))
        if not args.exclude_subagents and all_total.subagent_turns > 0:
            sub_share = (all_total.subagent_total_tokens / all_total.total_tokens * 100) if all_total.total_tokens else 0.0
            out_parts.append("")
            out_parts.append(
                f"> 其中子代理会话 {len(all_total.subagent_convs)} 个 / {all_total.subagent_turns:,} 轮，"
                f"占历史总量 {sub_share:.1f}%。"
            )
    elif mode == "total":
        out_parts.append("")
        out_parts.append(f"## 历史总量（{all_span}）")
        out_parts.append("")
        out_parts.append(render_table("范围", [("全部历史", all_total)], None, args.raw))
        if not args.exclude_subagents and all_total.subagent_turns > 0:
            sub_share = (all_total.subagent_total_tokens / all_total.total_tokens * 100) if all_total.total_tokens else 0.0
            out_parts.append("")
            out_parts.append(
                f"> 其中子代理会话 {len(all_total.subagent_convs)} 个 / {all_total.subagent_turns:,} 轮，"
                f"占历史总量 {sub_share:.1f}%。"
            )
    else:
        if args.single_date:
            title = f"单日明细（{start_date}）"
        elif args.month:
            title = f"月度明细（{args.month}）"
        elif mode == "monthly":
            span = f"{start_date or min(all_dates)} ~ {end_date or max(all_dates)}"
            title = f"按月汇总（{span}）"
        elif start_date or end_date:
            title = f"日期范围（{start_date or min(all_dates)} ~ {end_date or max(all_dates)}）"
        else:
            title = f"全部每日明细（{all_span}）"
        out_parts.append("")
        out_parts.append(f"## {title}")
        out_parts.append("")
        if ordered_rows:
            show_total = range_total if len(ordered_rows) > 1 else None
            out_parts.append(render_table(first_col, ordered_rows, show_total, args.raw))
        else:
            out_parts.append("指定范围内无用量记录。")

    if args.by_model and model_rows:
        out_parts.append("")
        out_parts.append("## 按模型拆分")
        out_parts.append("")
        out_parts.append(render_table("模型", model_rows, None, args.raw))

    print("\n".join(out_parts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
