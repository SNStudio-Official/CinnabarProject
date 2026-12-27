#!/usr/bin/env python3
"""Cinnabar 运行日志扫描（冒烟测试辅助）。

默认读取 data/logs/<分类>/ 下最新的日志（优先 latest.log，其次 mtime 最新的
非空日志），把 ERROR/WARN/异常行分成两类：
  - 允许项：离线环境下官方服务器不可达导致的 UnknownHostException /
    SocketTimeoutException / ConnectException / NoRouteToHostException；
  - 可疑项：其余异常（类版本、缺类、资源/字体加载、OOM、AI 初始化失败等），
    按出现次数排序并给出文件:行号样例。

用法：
    python3 tools/qa/qa_log_scan.py                # 扫描最新日志
    python3 tools/qa/qa_log_scan.py --all          # 扫描 data/logs 下全部日志
    python3 tools/qa/qa_log_scan.py --logs a.log b.log
    python3 tools/qa/qa_log_scan.py --allow "MyExpectedWarn.*"

退出码：0 = 仅有允许项；1 = 存在可疑异常；2 = 找不到日志。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_common import ROOT, Report, human_size  # noqa: E402

HIGH_RISK = [
    ("UnsupportedClassVersionError", "Java 版本低于 class 要求"),
    ("NoClassDefFoundError", "类/依赖缺失"),
    ("ClassNotFoundException", "类/依赖缺失"),
    ("FontFormatException", "字体文件损坏"),
    ("FileNotFoundException", "资源文件缺失"),
    ("NoSuchFileException", "资源文件缺失"),
    ("ExceptionInInitializerError", "静态初始化失败"),
    ("OutOfMemoryError", "内存不足"),
    ("AI 引擎不可用", "AI 模型加载/初始化失败"),
]

ALLOWED = [
    (
        re.compile(r"UnknownHostException: (?:[a-z0-9-]+\.)*globalquake\.net"),
        "离线：官方域名解析失败",
    ),
    (
        re.compile(r"Connection to (?:primary|backup) server failed: java\.io\.EOFException"),
        "离线：服务器连接被断开",
    ),
    (re.compile(r"SocketTimeoutException"), "离线：连接超时"),
    (re.compile(r"ConnectException"), "离线：连接被拒绝"),
    (re.compile(r"NoRouteToHostException"), "离线：网络不可达"),
]
SUSPICIOUS = re.compile(r"\b(?:ERROR|WARN|FATAL)\b|Exception|\bError\b")
TIMESTAMP = re.compile(r"^\[[^\]]+\]\s*")


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def default_logs(root: Path) -> list[Path]:
    log_dir = root / "data/logs"
    if not log_dir.is_dir():
        return []
    files: list[Path] = []
    for sub in sorted(p for p in log_dir.iterdir() if p.is_dir()):
        latest = sub / "latest.log"
        if latest.is_file() and latest.stat().st_size > 0:
            files.append(latest)
            continue
        candidates = sorted(
            (p for p in sub.glob("*.log") if p.stat().st_size > 0),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            files.append(candidates[0])
    return files


def all_logs(root: Path) -> list[Path]:
    log_dir = root / "data/logs"
    if not log_dir.is_dir():
        return []
    return sorted(
        (p for p in log_dir.rglob("*.log") if p.stat().st_size > 0),
        key=lambda p: p.stat().st_mtime,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Cinnabar 运行日志扫描")
    parser.add_argument("--repo", default=str(ROOT), help="仓库根目录")
    parser.add_argument("--logs", nargs="*", help="显式指定日志文件")
    parser.add_argument("--all", action="store_true", help="扫描 data/logs 下全部日志")
    parser.add_argument(
        "--allow", action="append", default=[], help="追加允许的异常正则（可多次）"
    )
    parser.add_argument("--max-samples", type=int, default=10, help="可疑样例上限")
    args = parser.parse_args()

    root = Path(args.repo).resolve()
    if args.logs:
        paths = [Path(p) for p in args.logs]
    elif args.all:
        paths = all_logs(root)
    else:
        paths = default_logs(root)

    rep = Report("Cinnabar 运行日志扫描")
    print(f"仓库：{root}")
    rep.section("日志来源")
    if not paths:
        rep.skip(
            "日志文件",
            "未找到 data/logs/*/latest.log 或非空日志；请先启动客户端再扫描，"
            "或用 --logs 指定文件。",
        )
        rep.finish()
        return 2
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        rep.fail("日志文件", "不存在：" + "、".join(missing))
        return rep.finish()
    rep.ok(
        "日志文件",
        "\n".join(f"{p}（{human_size(p.stat().st_size)}）" for p in paths),
    )

    allowed = list(ALLOWED)
    for pattern in args.allow:
        allowed.append((re.compile(pattern), f"自定义允许：{pattern}"))

    total_lines = 0
    allowed_hits: dict[str, int] = {}
    suspicious: list[tuple[str, int, str]] = []
    signatures: dict[str, int] = {}
    for path in paths:
        try:
            lines = _read_lines(path)
        except OSError as exc:
            rep.fail("读取日志", f"{path}：{exc}")
            continue
        total_lines += len(lines)
        for line_no, line in enumerate(lines, start=1):
            if not SUSPICIOUS.search(line):
                continue
            label = None
            for regex, text in allowed:
                if regex.search(line):
                    label = text
                    break
            if label is not None:
                allowed_hits[label] = allowed_hits.get(label, 0) + 1
                continue
            suspicious.append((str(path), line_no, line.strip()))
            signature = TIMESTAMP.sub("", line.strip())[:140]
            signatures[signature] = signatures.get(signature, 0) + 1

    rep.section("扫描结果")
    rep.ok("扫描行数", f"{total_lines:,} 行")
    if allowed_hits:
        rep.ok(
            "允许项（离线网络异常，不计失败）",
            "；".join(f"{text} {count} 条" for text, count in sorted(allowed_hits.items())),
        )

    high_risk = [
        f"{needle}（{note}）{sum(c for s, c in signatures.items() if needle in s)} 条"
        for needle, note in HIGH_RISK
        if any(needle in s for s in signatures)
    ]
    if high_risk:
        rep.fail("高危异常", "\n".join(high_risk))

    if suspicious:
        top = sorted(signatures.items(), key=lambda kv: kv[1], reverse=True)[:5]
        detail = ["按签名计数："]
        detail += [f"  {count}× {sig}" for sig, count in top]
        detail.append("样例：")
        detail += [
            f"  {path}:{line_no}: {text[:200]}"
            for path, line_no, text in suspicious[: args.max_samples]
        ]
        if len(suspicious) > args.max_samples:
            detail.append(f"  …（共 {len(suspicious)} 行可疑，仅显示前 {args.max_samples} 条）")
        rep.fail("可疑异常", "\n".join(detail))
    else:
        rep.ok(
            "可疑异常",
            "未发现离线网络异常以外的 ERROR/WARN/Exception；"
            "类版本、资源加载、字体与 AI 初始化均无异常记录。",
        )

    return rep.finish()


if __name__ == "__main__":
    raise SystemExit(main())
