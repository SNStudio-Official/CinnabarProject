#!/usr/bin/env python3
"""Cinnabar AI 自检（Python 侧）封装。

做两件事：
  1. 静态校验仓库中已提交的 bin/Cinnabar/ai/selfcheck_samples.json
     （样本数、x 维度、基准指标是否完整），即使没有 numpy 也能执行；
  2. 在临时目录复制一份 ai/ 后运行 ai/export_selfcheck.py（避免改动仓库内的
     生成资产），把重新复算出的 Python 基准与仓库基线逐项比对，输出偏差摘要。

缺少 numpy 时不会硬失败，而是给出"未验证"和可直接执行的降级说明。

用法：
    python3 tools/qa/qa_ai_selfcheck.py [--python 解释器] [--tolerance 0.5]

常用：
    .venv/bin/python tools/qa/qa_ai_selfcheck.py
    python3 tools/qa/qa_ai_selfcheck.py --python /path/to/venv/bin/python

退出码：0 = 自检通过；1 = 存在失败项；2 = 因环境缺依赖未能实测。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_common import ROOT, Report  # noqa: E402

BASELINE_KEYS = ("median_km", "mean_km", "p90_km", "median_depth_km", "mean_depth_km")
BASELINE_LABELS = {
    "median_km": "震中中位",
    "mean_km": "震中均值",
    "p90_km": "震中 P90",
    "median_depth_km": "深度中位",
    "mean_depth_km": "深度均值",
}


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def static_check(rep: Report, repo_samples: Path) -> dict | None:
    """校验已提交的自检样本集结构，并返回其 Python 基准。"""
    rep.section("静态校验（仓库内自检样本）")
    if not repo_samples.is_file():
        rep.fail(
            "bin/Cinnabar/ai/selfcheck_samples.json",
            "文件缺失：Java 端自检与 Python 基准都依赖它。",
        )
        return None
    try:
        payload = _load_json(repo_samples)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        rep.fail("自检样本 JSON", f"解析失败：{exc}")
        return None
    samples = payload.get("samples")
    baseline = payload.get("python_baseline")
    issues: list[str] = []
    if not isinstance(samples, list) or not isinstance(baseline, dict):
        issues.append("缺少 samples 或 python_baseline")
        samples, baseline = [], {}
    if len(samples) != 1500:
        issues.append(f"样本数 {len(samples)}，预期 1500")
    if baseline.get("n") != len(samples):
        issues.append(f"python_baseline.n={baseline.get('n')} 与样本数 {len(samples)} 不一致")
    wrong_dim = [i for i, s in enumerate(samples) if not isinstance(s.get("x"), list) or len(s["x"]) != 36]
    if wrong_dim:
        issues.append(f"{len(wrong_dim)} 条样本 x 不是 36 维（例：#{wrong_dim[0]}）")
    missing_keys = [k for k in BASELINE_KEYS if not isinstance(baseline.get(k), (int, float))]
    if missing_keys:
        issues.append("基准缺少指标：" + "、".join(missing_keys))

    if issues:
        rep.fail("自检样本结构", "\n".join(issues))
        return baseline or None

    rep.ok(
        "自检样本结构",
        f"{len(samples):,} 条样本、x 维度 36、seed={baseline.get('seed')}；"
        "基准指标完整（与 Java SelfCheck 读取字段一致）",
    )
    rep.ok(
        "Python 基准（仓库基线）",
        " | ".join(
            f"{BASELINE_LABELS[k]} {baseline[k]:.2f}km" for k in BASELINE_KEYS
        ),
    )
    return baseline


def numpy_version(interpreter: str) -> tuple[str | None, str]:
    """返回 (numpy 版本, 失败信息)。"""
    try:
        proc = subprocess.run(
            [interpreter, "-c", "import numpy;print(numpy.__version__)"],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"无法执行 {interpreter}：{exc}"
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return None, tail[-1] if tail else "import numpy 失败"
    return proc.stdout.strip(), ""


def run_export(rep: Report, root: Path, interpreter: str, tolerance: float,
               timeout: int, keep_temp: bool, repo_baseline: dict | None) -> int:
    rep.section("运行 ai/export_selfcheck.py 并比对基准")
    temp_root = Path(tempfile.mkdtemp(prefix="cinnabar-qa-ai-"))
    work = temp_root / "ai"
    try:
        shutil.copytree(
            root / "ai",
            work,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        rep.ok("临时工作副本", f"{work}（不修改仓库内 ai/*.json）")
        try:
            proc = subprocess.run(
                [interpreter, "export_selfcheck.py"],
                cwd=str(work),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            rep.fail("运行 export_selfcheck.py", f"超时（>{timeout}s）")
            return 1

        stdout_tail = [line for line in (proc.stdout or "").strip().splitlines() if line.strip()]
        if proc.returncode != 0:
            stderr_tail = (proc.stderr or "").strip().splitlines()[-15:]
            rep.fail(
                "运行 export_selfcheck.py",
                f"退出码 {proc.returncode}\n" + "\n".join(stderr_tail or stdout_tail[-15:]),
            )
            return 1
        rep.ok(
            "运行 export_selfcheck.py",
            stdout_tail[-1] if stdout_tail else "（脚本无输出，但退出码为 0）",
        )

        generated_path = work / "model_weights/selfcheck_samples.json"
        if not generated_path.is_file():
            rep.fail(
                "复算产物",
                f"未生成 {generated_path}（导出脚本可能改了输出路径）",
            )
            return 1
        try:
            generated = _load_json(generated_path)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            rep.fail("复算产物", f"无法解析生成的 JSON：{exc}")
            return 1
        new_base = generated.get("python_baseline")
        if not isinstance(new_base, dict):
            rep.fail("复算产物", "缺少 python_baseline")
            return 1

        n_new = len(generated.get("samples", []))
        if n_new != 1500:
            rep.fail("复算样本数", f"{n_new}，预期 1500")
            return 1
        first_x = generated["samples"][0].get("x") if n_new else None
        if not isinstance(first_x, list) or len(first_x) != 36:
            rep.fail(
                "复算样本维度",
                f"首条样本 x 维度为 {len(first_x) if isinstance(first_x, list) else '缺失'}，"
                "预期 36（特征工程或 MAX_STATIONS 可能被改动）",
            )
            return 1

        if repo_baseline is None:
            rep.warn("基准比对", "仓库基线不可用，仅输出本次复算结果。")
            rep.ok(
                "本次复算基准",
                " | ".join(f"{BASELINE_LABELS[k]} {new_base.get(k, float('nan')):.4f}km" for k in BASELINE_KEYS),
            )
            return 0

        deltas = {}
        lines = []
        for key in BASELINE_KEYS:
            if not isinstance(new_base.get(key), (int, float)):
                rep.fail("基准比对", f"复算结果缺少 {key}")
                return 1
            delta = float(new_base[key]) - float(repo_baseline[key])
            deltas[key] = delta
            lines.append(
                f"{BASELINE_LABELS[key]}: 复算 {new_base[key]:.6f}km / "
                f"基线 {repo_baseline[key]:.6f}km / 偏差 {delta:+.6f}km"
            )
        worst_key = max(deltas, key=lambda k: abs(deltas[k]))
        worst = abs(deltas[worst_key])
        lines.append(
            f"最大偏差 {worst:.6f}km（{BASELINE_LABELS[worst_key]}），容差 {tolerance}km"
        )
        if worst <= tolerance and new_base.get("n") == repo_baseline.get("n"):
            rep.ok("复算基准与仓库基线一致", "\n".join(lines))
        else:
            rep.fail(
                "复算基准偏离仓库基线",
                "\n".join(lines)
                + "\n可能原因：训练参数/特征工程/Numpy 版本变化，或权重与基准不同步。",
            )
            return 1
        return 0
    finally:
        if keep_temp:
            print(f"       （已保留临时目录：{temp_root}）")
        else:
            shutil.rmtree(temp_root, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Cinnabar AI 自检（Python 侧）")
    parser.add_argument("--repo", default=str(ROOT), help="仓库根目录")
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="运行 export_selfcheck.py 的解释器（默认当前解释器）",
    )
    parser.add_argument(
        "--tolerance", type=float, default=0.5, help="基准偏差容差（km），默认 0.5"
    )
    parser.add_argument("--timeout", type=int, default=600, help="导出超时秒数")
    parser.add_argument("--keep-temp", action="store_true", help="失败排查时保留临时目录")
    parser.add_argument(
        "--baseline",
        default=None,
        help="基准文件（默认 bin/Cinnabar/ai/selfcheck_samples.json；v0.1 可传 ai/model_weights/selfcheck_samples.json）",
    )
    args = parser.parse_args()

    root = Path(args.repo).resolve()
    if not (root / "ai/export_selfcheck.py").is_file():
        print(f"错误：{root} 下找不到 ai/export_selfcheck.py。")
        return 2

    rep = Report("Cinnabar AI 自检（Python 侧）")
    print(f"仓库：{root}")
    print(f"解释器：{args.python}")

    if shutil.which(args.python) is None and not Path(args.python).is_file():
        rep.fail("Python 解释器", f"不存在或不可执行：{args.python}")
        return rep.finish()

    baseline_path = root / "bin/Cinnabar/ai/selfcheck_samples.json"
    if args.baseline:
        baseline_path = Path(args.baseline)
        if not baseline_path.is_absolute():
            baseline_path = root / baseline_path
    repo_baseline = static_check(rep, baseline_path)

    rep.section("依赖检查")
    version, error = numpy_version(args.python)
    if version is None:
        rep.skip(
            "numpy 可用性",
            f"{args.python} 不可用 numpy：{error}\n"
            "降级说明（不实际复算，仅保留上面的静态校验）：\n"
            "  1) python3 -m pip install -r ai/requirements.txt\n"
            "  2) 若系统 Python 受 PEP 668 管理：\n"
            "     python3 -m venv .venv && .venv/bin/pip install -r ai/requirements.txt\n"
            "     .venv/bin/python tools/qa/qa_ai_selfcheck.py\n"
            "  3) 或指定已有环境：--python /path/to/venv/bin/python",
        )
    else:
        rep.ok("numpy 可用性", f"numpy {version}（{args.python}）")

    code = 0
    if version is not None:
        code = run_export(rep, root, args.python, args.tolerance, args.timeout,
                          args.keep_temp, repo_baseline)

    finish_code = rep.finish()
    if finish_code != 0:
        return finish_code
    if code != 0:
        return code
    # 静态校验通过但缺少 numpy：明确返回"未能实测"
    return 2 if rep.counts()["SKIP"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
