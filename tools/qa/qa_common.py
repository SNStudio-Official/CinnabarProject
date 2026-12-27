"""Cinnabar QA 工具公共模块。

只依赖 Python 标准库：统一结果模型（通过/失败/警告/未验证）、仓库定位、
文件哈希与 Java 版本号/class 版本解析，供 tools/qa 下各脚本复用。
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

# tools/qa/qa_common.py -> 仓库根目录
ROOT = Path(__file__).resolve().parents[2]

LABELS = {"PASS": "通过", "FAIL": "失败", "WARN": "警告", "SKIP": "未验证"}


class Report:
    """收集按小节组织的检查结果，结束时输出汇总并给出进程退出码。

    退出码：0 = 无失败项（允许警告/未验证）；1 = 存在失败项。
    需要区分"未验证"的脚本（如 AI 自检）可自行把 SKIP 映射为退出码 2。
    """

    def __init__(self, title: str) -> None:
        self.title = title
        self._section = ""
        self.rows: list[tuple[str, str, str, str]] = []

    # ------------------------------------------------------------------ 输出
    def section(self, title: str) -> None:
        self._section = title
        print(f"\n== {title} ==")

    def add(self, name: str, status: str, detail: str = "") -> None:
        if status not in LABELS:
            raise ValueError(f"未知状态: {status}")
        self.rows.append((self._section, name, status, detail))
        print(f"[{LABELS[status]}] {name}")
        for line in str(detail).splitlines():
            if line.strip():
                print(f"       {line}")

    def ok(self, name: str, detail: str = "") -> None:
        self.add(name, "PASS", detail)

    def fail(self, name: str, detail: str = "") -> None:
        self.add(name, "FAIL", detail)

    def warn(self, name: str, detail: str = "") -> None:
        self.add(name, "WARN", detail)

    def skip(self, name: str, detail: str = "") -> None:
        self.add(name, "SKIP", detail)

    # ------------------------------------------------------------------ 汇总
    def counts(self) -> dict[str, int]:
        result = {key: 0 for key in LABELS}
        for _, _, status, _ in self.rows:
            result[status] += 1
        return result

    def finish(self) -> int:
        c = self.counts()
        print(
            f"\n{self.title} 汇总：通过 {c['PASS']}，失败 {c['FAIL']}，"
            f"警告 {c['WARN']}，未验证 {c['SKIP']}"
        )
        if c["FAIL"]:
            print("结论：存在失败项，发布前必须修复。")
            return 1
        if c["SKIP"]:
            print("结论：无失败项；有未验证项，需在具备对应环境的机器上补测。")
        elif c["WARN"]:
            print("结论：无失败项；警告项需人工确认（见上）。")
        else:
            print("结论：全部检查通过。")
        return 0


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f}{unit}" if unit != "B" else f"{int(value)}B"
        value /= 1024
    return f"{value:.1f}GB"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_java_major(text: str) -> int | None:
    """从 `java -version` / `javac -version` 输出中解析主版本号。"""
    match = re.search(r'version\s+"([^"]+)"', text) or re.search(
        r"(?:openjdk|javac)\s+(\d[\w.\-+]*)", text
    )
    if not match:
        return None
    version = match.group(1)
    parts = version.split(".")
    if parts[0] == "1" and len(parts) > 1 and parts[1].isdigit():
        return int(parts[1])
    major = re.match(r"\d+", parts[0])
    return int(major.group()) if major else None


def read_class_major(path: Path) -> int | None:
    """读取 Java class 文件的主版本号（例如 66 = Java 22），失败返回 None。"""
    try:
        head = path.read_bytes()[:8]
    except OSError:
        return None
    if len(head) < 8 or head[:4] != b"\xca\xfe\xba\xbe":
        return None
    return int.from_bytes(head[6:8], "big")
