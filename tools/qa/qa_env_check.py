#!/usr/bin/env python3
"""Cinnabar 环境与启动前检查。

检查项：
  1. Java 运行时是否满足实际需求（依据 bin/Cinnabar/net/globalquake/ai 下
     class 文件的主版本号推算，而非 run.sh 中过时的 >=17 校验）；
  2. javac / Python / numpy 是否可用；
  3. polygons / cities / faults / fonts / sounds / travel_table / ai 等关键
     数据资产是否齐全、大小是否异常；
  4. libs/*.jar、AI 编译产物、启动入口与 data/ 可写性等启动前置条件。

用法：
    python3 tools/qa/qa_env_check.py [--repo 仓库路径]

退出码：0 = 无失败项；1 = 存在失败项。
"""
from __future__ import annotations

import argparse
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_common import (  # noqa: E402
    ROOT,
    Report,
    human_size,
    parse_java_major,
    read_class_major,
)

MIN_PYTHON = (3, 9)
MIN_NUMPY = (1, 24)
FALLBACK_JAVA_MAJOR = 22  # ai-java 产物按 Java 22 (class major 66) 编译

# 每个分组：(相对路径, 最小合理字节数)。阈值取实际体积的约 1/4~1/2，
# 只用于发现"文件被截断/替换为空壳"，不做内容校验（内容由 qa_assets_check.py 负责）。
ASSET_GROUPS: dict[str, list[tuple[str, int]]] = {
    "polygons（国界多边形）": [
        ("bin/Cinnabar/polygons/countriesMD.json", 500_000),
        ("bin/Cinnabar/polygons/countriesHD.json", 1_000_000),
        ("bin/Cinnabar/polygons/countriesUHD.json", 5_000_000),
    ],
    "polygons_converted（区域边界）": [
        ("bin/Cinnabar/polygons_converted/hawaii-countries.geojson", 10_000),
        ("bin/Cinnabar/polygons_converted/AK-02-alaska-counties.geojson", 10_000),
        ("bin/Cinnabar/polygons_converted/italy_provinces.geojson", 100_000),
        ("bin/Cinnabar/polygons_converted/jp-prefectures.geojson", 100_000),
        ("bin/Cinnabar/polygons_converted/new-zealand-districts.geojson", 100_000),
        ("bin/Cinnabar/polygons_converted/us-albers.geojson", 100_000),
    ],
    "cities（城市与首都）": [
        ("bin/Cinnabar/cities/geonames_cities.csv", 5_000_000),
        ("bin/Cinnabar/cities/country-capital-lat-long-population.csv", 5_000),
    ],
    "faults（活动断层）": [
        ("bin/Cinnabar/faults/gem_active_faults_harmonized.geojson", 1_000_000),
    ],
    "fonts（界面字体）": [
        ("bin/Cinnabar/fonts/DejaVuSans.ttf", 1_000_000),
        ("bin/Cinnabar/fonts/DejaVuSans-Bold.ttf", 1_000_000),
    ],
    "sounds（提示音）": [
        ("bin/Cinnabar/sounds/countdown.wav", 10_000),
        ("bin/Cinnabar/sounds/eew_warning.wav", 10_000),
        ("bin/Cinnabar/sounds/felt.wav", 10_000),
        ("bin/Cinnabar/sounds/felt_strong.wav", 10_000),
        ("bin/Cinnabar/sounds/found.wav", 10_000),
        ("bin/Cinnabar/sounds/intensify.wav", 10_000),
        ("bin/Cinnabar/sounds/level_0.wav", 10_000),
        ("bin/Cinnabar/sounds/level_1.wav", 10_000),
        ("bin/Cinnabar/sounds/level_2.wav", 10_000),
        ("bin/Cinnabar/sounds/level_3.wav", 10_000),
        ("bin/Cinnabar/sounds/level_4.wav", 10_000),
    ],
    "travel_table（走时表）": [
        ("bin/Cinnabar/travel_table/travel_table.dat", 1_000_000),
    ],
    "ai（模型权重与自检样本）": [
        ("bin/Cinnabar/ai/epicenter_model.json", 100_000),
        ("bin/Cinnabar/ai/selfcheck_samples.json", 100_000),
    ],
    "界面资源（logo/scales）": [
        ("bin/Cinnabar/logo/logo.png", 10_000),
        ("bin/Cinnabar/logo/text-logo.png", 1_000),
        ("bin/Cinnabar/icon-512.png", 10_000),
        ("bin/Cinnabar/scales/pgaScale3.png", 100),
    ],
}

KEY_JARS = {
    "gson": "gson-",
    "opencsv": "opencsv-",
    "commons-math3": "commons-math3-",
    "geojson-jackson": "geojson-jackson-",
    "jackson-databind": "jackson-databind-",
    "tinylog": "tinylog-",
}


# --------------------------------------------------------------------------- Java
def check_java(rep: Report, root: Path) -> None:
    rep.section("Java 运行时")
    launcher = root / "bin/Cinnabar/net/globalquake/ai/AILauncher.class"
    class_major = read_class_major(launcher)
    required = FALLBACK_JAVA_MAJOR
    if class_major is None:
        rep.fail(
            "AI 启动类 AILauncher.class",
            f"缺失或不是合法 class 文件：{launcher.relative_to(root)}",
        )
    else:
        required = class_major - 44
        rep.ok(
            "AI 启动类 AILauncher.class",
            f"class major {class_major}（编译目标 Java {required}）",
        )

    java = shutil.which("java")
    if not java:
        rep.fail(
            "java 运行时",
            "PATH 中未找到 java。\n"
            f"实际需要 Java {required}+（由 AILauncher.class major 推算）；\n"
            "已知隐患：run.sh 只校验 >=17，安装 Java 17–21 会被放行，"
            "但启动 AILauncher 时会抛 UnsupportedClassVersionError。",
        )
    else:
        try:
            proc = subprocess.run(
                [java, "-version"], capture_output=True, text=True, timeout=30
            )
            text = (proc.stdout or "") + (proc.stderr or "")
            major = parse_java_major(text)
        except (OSError, subprocess.SubprocessError) as exc:
            major, text = None, f"执行 java -version 失败：{exc}"
        if major is None:
            rep.fail("java 运行时", f"无法解析版本号：{java}\n{text.strip()}")
        elif major >= required:
            rep.ok("java 运行时", f"Java {major}（{java}），满足 Java {required}+")
        else:
            rep.fail(
                "java 运行时",
                f"当前 Java {major}，需要 Java {required}+（AILauncher.class major {class_major}）。\n"
                "run.sh 的 >=17 校验会放行该版本，但启动即失败（UnsupportedClassVersionError）。",
            )

    javac = shutil.which("javac")
    if not javac:
        rep.warn(
            "javac 编译器",
            "未找到 javac：可运行已编译产物，但无法重新编译 ai-java/src。",
        )
    else:
        try:
            proc = subprocess.run(
                [javac, "-version"], capture_output=True, text=True, timeout=30
            )
            major = parse_java_major((proc.stdout or "") + (proc.stderr or ""))
        except (OSError, subprocess.SubprocessError) as exc:
            major = None
        if major is None:
            rep.warn("javac 编译器", f"无法解析版本号：{javac}")
        elif major >= required:
            rep.ok("javac 编译器", f"javac {major}（{javac}）")
        else:
            rep.fail(
                "javac 编译器",
                f"javac {major} 低于要求的 {required}，重新编译 AI 源码会失败。",
            )


# --------------------------------------------------------------------------- Python
def check_python(rep: Report) -> None:
    rep.section("Python 与依赖")
    ver = sys.version_info
    version_text = platform.python_version()
    if (ver.major, ver.minor) >= MIN_PYTHON:
        rep.ok("Python 解释器", f"{version_text}（{sys.executable}）")
    else:
        rep.fail(
            "Python 解释器",
            f"当前 {version_text}，ai/ 训练链需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+。",
        )

    try:
        import numpy  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 - 缺依赖时给出统一说明
        rep.fail(
            "numpy 依赖",
            f"当前解释器无法 import numpy：{exc}\n"
            "影响：ai/ 训练与 Python 自检无法运行（已打包客户端启动不受影响）。\n"
            "修复：python3 -m pip install -r ai/requirements.txt\n"
            "若系统 Python 受 PEP 668 管理（externally-managed），改用虚拟环境：\n"
            "  python3 -m venv .venv && .venv/bin/pip install -r ai/requirements.txt\n"
            "之后用 .venv/bin/python tools/qa/qa_ai_selfcheck.py 运行自检。",
        )
        return
    parts = []
    for piece in numpy.__version__.split(".")[:2]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    numpy_ver = tuple(parts) if parts else (0, 0)
    if numpy_ver >= MIN_NUMPY:
        rep.ok("numpy 依赖", f"numpy {numpy.__version__}")
    else:
        rep.fail(
            "numpy 依赖",
            f"numpy {numpy.__version__} 低于 ai/requirements.txt 要求的 "
            f">={MIN_NUMPY[0]}.{MIN_NUMPY[1]}。",
        )


# --------------------------------------------------------------------------- 资产
def check_assets(rep: Report, root: Path) -> None:
    rep.section("关键数据资产")
    for group, entries in ASSET_GROUPS.items():
        missing: list[str] = []
        too_small: list[str] = []
        sizes: list[str] = []
        for rel, min_size in entries:
            path = root / rel
            if not path.is_file():
                missing.append(rel)
                continue
            size = path.stat().st_size
            if size < min_size:
                too_small.append(f"{rel}（{human_size(size)} < 期望 {human_size(min_size)}）")
            else:
                sizes.append(f"{path.name} {human_size(size)}")
        if missing or too_small:
            lines = []
            if missing:
                lines.append("缺失：" + "、".join(missing))
            if too_small:
                lines.append("疑似损坏/过小：" + "；".join(too_small))
            rep.fail(group, "\n".join(lines))
        else:
            rep.ok(f"{group}（{len(entries)}/{len(entries)} 齐全）", "，".join(sizes[:4]))


# --------------------------------------------------------------------------- libs
def check_libs(rep: Report, root: Path) -> None:
    rep.section("依赖与编译产物")
    lib_dir = root / "libs"
    jars = sorted(lib_dir.glob("*.jar")) if lib_dir.is_dir() else []
    if not jars:
        rep.fail("libs/*.jar", f"未找到任何 jar：{lib_dir.relative_to(root)}")
    else:
        broken = [p.name for p in jars if not zipfile.is_zipfile(p)]
        missing = [
            name
            for name, prefix in KEY_JARS.items()
            if not any(p.name.startswith(prefix) for p in jars)
        ]
        if broken:
            rep.fail("libs/*.jar", "损坏/非 zip：" + "、".join(broken))
        elif missing:
            rep.fail("libs/*.jar", "缺少关键依赖：" + "、".join(missing))
        else:
            rep.ok(
                "libs/*.jar",
                f"{len(jars)} 个 jar 均可读；关键依赖 gson/opencsv/commons-math3/"
                "geojson-jackson/jackson-databind/tinylog 齐全",
            )

    src_dir = root / "ai-java/src/net/globalquake/ai"
    cls_dir = root / "bin/Cinnabar/net/globalquake/ai"
    sources = sorted(src_dir.glob("*.java")) if src_dir.is_dir() else []
    if not sources:
        rep.fail("AI Java 源码", f"未找到源码：{src_dir.relative_to(root)}")
    else:
        missing_cls = [
            f"{s.stem}.class" for s in sources if not (cls_dir / f"{s.stem}.class").is_file()
        ]
        majors = {
            p.name: read_class_major(p) for p in sorted(cls_dir.glob("*.class"))
        } if cls_dir.is_dir() else {}
        invalid = [name for name, major in majors.items() if major is None]
        distinct = sorted({m for m in majors.values() if m is not None})
        if missing_cls:
            rep.fail(
                "AI 编译产物",
                f"{len(sources)} 个源文件缺少对应 class：" + "、".join(missing_cls)
                + "\n重新编译：javac -cp 'libs/*' -d bin/Cinnabar "
                "ai-java/src/net/globalquake/ai/*.java",
            )
        elif invalid:
            rep.fail("AI 编译产物", "非法 class 文件：" + "、".join(invalid))
        elif len(distinct) > 1:
            rep.warn(
                "AI 编译产物",
                f"各 class 主版本号不一致：{distinct}，请确认是否混用不同 JDK 产物。",
            )
        else:
            major = distinct[0] if distinct else -1
            rep.ok(
                "AI 编译产物",
                f"{len(sources)} 个源文件均有 class（另含 {len(majors) - len(sources)} 个内部类），"
                f"class major {major}（Java {major - 44}）",
            )

    main_cls = root / "bin/Cinnabar/net/globalquake/client/main/Main.class"
    if main_cls.is_file():
        major = read_class_major(main_cls)
        rep.ok("原程序主类 Main.class", f"class major {major}（Java {major - 44}）")
    else:
        rep.fail("原程序主类 Main.class", f"缺失：{main_cls.relative_to(root)}")


# --------------------------------------------------------------------------- 启动脚本
def check_launcher(rep: Report, root: Path) -> None:
    rep.section("启动入口与运行期目录")
    run_sh = root / "run.sh"
    if not run_sh.is_file():
        rep.fail("run.sh", "缺失")
    else:
        text = run_sh.read_text(encoding="utf-8", errors="replace")
        if "net.globalquake.ai.AILauncher" not in text:
            rep.fail(
                "run.sh 启动入口",
                "未通过 net.globalquake.ai.AILauncher 启动，AI 子系统不会加载。",
            )
        else:
            rep.ok("run.sh 启动入口", "已通过 AILauncher 包装启动原主类")
        if re.search(r"major_version\s*<\s*17", text):
            rep.warn(
                "run.sh Java 版本门槛（已知隐患）",
                "run.sh 只校验 Java >=17，而 AI 类为 class major 66（需 Java 22+）。\n"
                "影响：仅有 Java 17–21 的机器会通过校验，随后启动失败。\n"
                "建议（由开发侧修改）：阈值改为 22，或按 AILauncher.class 主版本号计算。",
            )
        if not (run_sh.stat().st_mode & 0o111):
            rep.fail("run.sh 可执行权限", "缺少 +x，无法用 ./run.sh 启动。")
        else:
            rep.ok("run.sh 可执行权限", "已具备执行权限")

    data = root / "data"
    if not data.exists():
        rep.warn(
            "data/ 运行期目录",
            "不存在：首次启动会自动创建，请确保仓库根目录可写。",
        )
    else:
        try:
            with tempfile.NamedTemporaryFile(dir=data, prefix=".qa-", delete=True):
                pass
            rep.ok("data/ 可写", "可创建临时文件（运行期状态与日志写入正常）")
        except OSError as exc:
            rep.fail("data/ 可写", f"不可写：{exc}")


# --------------------------------------------------------------------------- 仓库卫生
def check_repo_hygiene(rep: Report, root: Path) -> None:
    rep.section("仓库卫生（信息性）")
    git = shutil.which("git")
    if not git:
        rep.skip("Git 状态", "未找到 git，跳过运行期文件入库检查。")
        return
    try:
        proc = subprocess.run(
            [git, "-C", str(root), "ls-files", "data"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        tracked = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError) as exc:
        rep.skip("Git 状态", f"git 调用失败：{exc}")
        return
    if tracked:
        rep.warn(
            "data/ 已被 Git 跟踪",
            f"{len(tracked)} 个运行期文件入库（日志/设置/EULA 状态），与"
            "\"data/ 为运行期状态、不应提交\"的边界不符。\n"
            "建议（需仓库管理员执行）：git rm -r --cached data && echo 'data/' >> .gitignore",
        )
    else:
        rep.ok("data/ 未被 Git 跟踪", "运行期状态未入库")

    try:
        proc = subprocess.run(
            [git, "-C", str(root), "ls-files", "*.bak"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        baks = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        baks = []
    if baks:
        rep.warn(
            "备份文件入库",
            "发现 .bak 备份被跟踪：" + "、".join(baks[:5])
            + "\n占用仓库体积，建议确认后移除。",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Cinnabar 环境与启动前检查")
    parser.add_argument(
        "--repo", default=str(ROOT), help="仓库根目录（默认按脚本位置推断）"
    )
    args = parser.parse_args()
    root = Path(args.repo).resolve()
    if not (root / "bin/Cinnabar").is_dir():
        print(f"错误：{root} 不像 Cinnabar 仓库根目录（缺少 bin/Cinnabar）。")
        return 2

    rep = Report("Cinnabar 环境与启动前检查")
    print(f"仓库：{root}")
    check_java(rep, root)
    check_python(rep)
    check_assets(rep, root)
    check_libs(rep, root)
    check_launcher(rep, root)
    check_repo_hygiene(rep, root)
    return rep.finish()


if __name__ == "__main__":
    raise SystemExit(main())
