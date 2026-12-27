#!/usr/bin/env python3
"""Cinnabar v0.1 专项验收：评估口径 / 跨语言一致性 / UI 标注 / 启动脚本。

与通用脚本（qa_env_check / qa_assets_check / qa_ai_selfcheck / qa_log_scan）
互补，只做 v0.1 新增验收点：

  A. 评估口径：事件级切分是否存在（静态 + 可选动态探针），
     训练摘要是否包含事件级切分信息与格式正确的指标块；
  B. schema_version 一致性；金标准逐样本比对（独立 golden 文件或
     selfcheck_samples 内的逐样本期望值）；Java 维度/schema 校验静态检查；
     环境具备 Java 22 时，编译临时 harness 实跑 SelfCheck 并比对；
  C. UI 是否残留硬编码精度数字（结构/参数/样本数硬编码降为警告），
     是否绑定模型/自检动态数据，是否存在“演示态/未接入实时数据”标注
     （同时检查编译后的 class 是否包含该文案，防止源码改了没重编译）；
  D. run.sh 是否已把 Java 门槛改为 22（或按 class 版本动态判断）。

用法：
    python3 tools/qa/qa_v01_check.py [--repo PATH] [--python PYTHON]
                                    [--no-dynamic] [--no-java]

退出码：0 = 无失败项；1 = 存在失败项。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_common import ROOT, Report  # noqa: E402

UI_FILES = ("AIInfoWindow.java", "AIOverlay.java", "AILauncher.java")
BASELINE_NUMBERS = (
    "18.1", "26.65", "17.86", "49.83", "88.04", "225.10", "79.11", "51.8", "20.4",
)
METRIC_KEYS = ("median_km", "mean_km", "p90_km")
SPLIT_KEYS = ("train", "val", "valid", "validation", "test")
EXPECTED_OUT_KEYS = ("out", "expected", "expected_out", "golden_out", "y", "output")
GOLDEN_NAMES = ("golden_vectors.json", "golden.json", "gold_outputs.json")


# --------------------------------------------------------------------------- 通用
def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _java_sources(root: Path) -> dict[str, Path]:
    base = root / "ai-java/src/net/globalquake/ai"
    return {name: base / name for name in UI_FILES} | {
        "EpicenterAI.java": base / "EpicenterAI.java",
        "SelfCheck.java": base / "SelfCheck.java",
        "SelfCheckResult.java": base / "SelfCheckResult.java",
    }


def _string_literals(text: str) -> list[str]:
    return re.findall(r'"((?:[^"\\]|\\.)*)"', text)


def _percentile(values: list[float], pct: float) -> float:
    data = sorted(values)
    if len(data) == 1:
        return data[0]
    rank = pct / 100.0 * (len(data) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    if lo == hi:
        return data[lo]
    return data[lo] * (1 - (rank - lo)) + data[hi] * (rank - lo)


def _forward(weights: list, biases: list, x: list[float]) -> list[float]:
    h = x
    layers = len(weights)
    for layer in range(layers):
        matrix, bias = weights[layer], biases[layer]
        out = [0.0] * len(bias)
        for k, hk in enumerate(h):
            if hk == 0.0:
                continue
            row = matrix[k]
            for j in range(len(bias)):
                out[j] += hk * row[j]
        out = [out[j] + bias[j] for j in range(len(bias))]
        if layer < layers - 1:
            out = [max(v, 0.0) for v in out]
        h = out
    return h


# --------------------------------------------------------------------------- A 评估口径
EVENT_PATTERN = re.compile(
    r"event[_ ]?id|event_key|split_by_event|event[-_ ]level|事件级|"
    r"GroupShuffleSplit|group.*split|split.*event",
    re.IGNORECASE,
)


def _event_split_static_hits(root: Path) -> list[str]:
    hits: list[str] = []
    for path in sorted((root / "ai").glob("*.py")):
        for line_no, line in enumerate(_text(path).splitlines(), start=1):
            if EVENT_PATTERN.search(line):
                hits.append(f"{path.name}:{line_no}: {line.strip()[:110]}")
    return hits


def check_event_split_static(rep: Report, root: Path) -> bool:
    hits = _event_split_static_hits(root)
    if hits:
        rep.ok("事件级切分（代码静态）", "\n".join(hits[:8]) + ("\n…" if len(hits) > 8 else ""))
        return True
    rep.warn(
        "事件级切分（代码静态）",
        "ai/*.py 中未直接命中 event_id/事件级等关键字；若动态探针与训练摘要能证明"
        "事件级不重叠，仍可通过（由“事件级切分存在性”汇总判定）。",
    )
    return False


PROBE = r'''
import json
import config
import generator

SMALL = {"N_TRAIN": 40, "N_VAL": 20, "N_EVENTS": 24, "N_TRAIN_EVENTS": 16,
         "N_VAL_EVENTS": 8, "TRAIN_EVENTS": 16, "VAL_EVENTS": 8}
for mod in (config, generator):
    for key, value in SMALL.items():
        if hasattr(mod, key):
            setattr(mod, key, value)

def ident(obj):
    for name in ("event_id", "event_key", "source_event", "source_id",
                 "origin_id", "group_id", "event"):
        if hasattr(obj, name):
            return str(getattr(obj, name))
    if isinstance(obj, dict):
        for name in ("event_id", "event_key", "source_event", "source_id",
                     "origin_id", "group_id"):
            if name in obj:
                return str(obj[name])
    return None

def flatten(seq):
    ids = []
    count = 0
    if isinstance(seq, dict):
        iterable = list(seq.items())
    else:
        iterable = [(None, item) for item in seq]
    for key, item in iterable:
        eid = str(key) if key is not None else ident(item)
        children = None
        if hasattr(item, "samples"):
            children = list(item.samples)
        elif isinstance(item, (list, tuple)):
            children = item
        if children is None:
            children = [item]
        for sample in children:
            count += 1
            ids.append(eid if eid is not None else ident(sample))
    return ids, count

try:
    fn = generator.generate_train_val
except AttributeError:
    print(json.dumps({"ok": False, "stage": "api", "error": "generator 无 generate_train_val"}))
    raise SystemExit(0)
try:
    try:
        train, val = fn()
    except TypeError:
        train, val = fn(40, 20)
    train_ids, train_n = flatten(train)
    val_ids, val_n = flatten(val)
    known = [i for i in train_ids + val_ids if i is not None]
    result = {
        "ok": True,
        "train_samples": train_n,
        "val_samples": val_n,
        "train_ids": len(set(i for i in train_ids if i is not None)),
        "val_ids": len(set(i for i in val_ids if i is not None)),
        "identified": len(known),
        "overlap": len(set(i for i in train_ids if i is not None)
                       & set(i for i in val_ids if i is not None)),
    }
    print(json.dumps(result, ensure_ascii=False))
except BaseException as exc:
    print(json.dumps({"ok": False, "stage": "generate",
                      "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
'''


def check_event_split_dynamic(rep: Report, root: Path, python: str, timeout: int = 180) -> bool | None:
    temp = Path(tempfile.mkdtemp(prefix="cinnabar-v01-probe-"))
    try:
        work = temp / "ai"
        shutil.copytree(root / "ai", work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (work / "_qa_probe.py").write_text(PROBE, encoding="utf-8")
        try:
            proc = subprocess.run(
                [python, "_qa_probe.py"], cwd=str(work),
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            rep.warn("事件级切分（动态探针）", f"生成样本超时（>{timeout}s），跳过动态验证。")
            return None
        lines = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.strip()]
        if not lines:
            stderr = (proc.stderr or "").strip().splitlines()
            rep.warn(
                "事件级切分（动态探针）",
                "探针无输出（可能缺 numpy）：" + (stderr[-1] if stderr else "无错误输出"),
            )
            return None
        try:
            data = json.loads(lines[-1])
        except json.JSONDecodeError:
            rep.warn("事件级切分（动态探针）", "探针输出不是 JSON：" + lines[-1][:160])
            return None
        if not data.get("ok"):
            rep.warn(
                "事件级切分（动态探针）",
                f"无法按现有 API 动态验证（{data.get('stage')}）：{data.get('error')}",
            )
            return None
        if not data.get("identified"):
            rep.warn(
                "事件级切分（动态探针）",
                f"样本未暴露事件标识（train {data['train_samples']} / val {data['val_samples']}），"
                "跳过重叠检查；请由开发补充事件标识或人工核对。",
            )
            return None
        detail = (
            f"小样本探针：train {data['train_samples']} 条/{data['train_ids']} 事件，"
            f"val {data['val_samples']} 条/{data['val_ids']} 事件，重叠事件 {data['overlap']} 个"
        )
        if data["overlap"]:
            rep.fail("事件级切分（动态探针）", detail + "；同一事件同时出现在训练与验证集。")
            return False
        if data["train_ids"] and data["val_ids"]:
            rep.ok("事件级切分（动态探针）", detail)
            return True
        rep.warn("事件级切分（动态探针）", detail + "；某一侧事件数为 0，请人工确认。")
        return None
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def _event_evidence(obj: object, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            low = key.lower()
            path = f"{prefix}{key}"
            if "event" in low and isinstance(value, (int, float, str, bool)):
                found.append(f"{path}={value}")
            elif low in ("split", "split_unit", "split_by", "protocol", "evaluation") \
                    and isinstance(value, str) and "event" in value.lower():
                found.append(f"{path}={value}")
            if isinstance(value, (dict, list)):
                found.extend(_event_evidence(value, path + "."))
    return found[:10]


def _metric_blocks(obj: object) -> dict[str, dict]:
    blocks: dict[str, dict] = {}
    if not isinstance(obj, dict):
        return blocks
    nested = obj.get("metrics") if isinstance(obj.get("metrics"), dict) else obj
    for key, value in nested.items():
        if key.lower() in SPLIT_KEYS and isinstance(value, dict):
            if all(isinstance(value.get(k), (int, float)) for k in METRIC_KEYS):
                blocks[key] = value
    if not blocks and all(isinstance(obj.get(k), (int, float)) for k in METRIC_KEYS):
        blocks["top"] = obj
    return blocks


def check_metrics_output(rep: Report, root: Path, explicit: str | None) -> None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    candidates += sorted((root / "ai/results").glob("*.json"))
    candidates += [p for p in (root / "ai").glob("*.json")
                   if p.name not in ("config.py",)]
    seen: set[Path] = set()
    best: tuple[Path, list[str], dict[str, dict]] | None = None
    notes: list[str] = []
    for path in candidates:
        path = path.resolve()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            data = json.loads(_text(path))
        except json.JSONDecodeError as exc:
            notes.append(f"{path}: JSON 解析失败 {exc}")
            continue
        events = _event_evidence(data)
        blocks = _metric_blocks(data)
        notes.append(
            f"{path}: 事件级证据 {len(events)} 条，指标块 {sorted(blocks)}"
        )
        if best is None or (bool(events) and not best[1]):
            best = (path, events, blocks)

    if best is None:
        rep.fail("训练摘要指标输出", "未找到可解析的训练摘要 JSON（ai/results/*.json）。")
        return
    path, events, blocks = best
    if not events:
        rep.fail(
            "事件级指标信息",
            f"{path} 未包含事件级切分信息（如 n_train_events / n_val_events / split_unit=event）。\n"
            + "\n".join(notes[:5]),
        )
    else:
        rep.ok("事件级指标信息", f"{path}：\n" + "\n".join(events))

    if not blocks:
        rep.fail("指标格式", f"{path} 未找到 train/val 指标块（需 median_km/mean_km/p90_km）。")
        return
    issues: list[str] = []
    for name, block in blocks.items():
        if not (0 <= block["median_km"] <= block["p90_km"]):
            issues.append(f"{name}: 中位 {block['median_km']} > P90 {block['p90_km']}")
        if "median_depth_km" in block and not isinstance(block["median_depth_km"], (int, float)):
            issues.append(f"{name}: median_depth_km 非数值")
    if issues:
        rep.fail("指标格式", "\n".join(issues))
    else:
        rep.ok(
            "指标格式",
            f"{path}：指标块 {sorted(blocks)} 字段完整、数值排序合理",
        )


# --------------------------------------------------------------------------- B schema / 金标准
def _load_json(path: Path) -> object | None:
    try:
        return json.loads(_text(path))
    except json.JSONDecodeError:
        return None


def _find_golden(root: Path, explicit: str | None) -> list[Path]:
    paths: list[Path] = []
    if explicit:
        paths.append(Path(explicit))
    for name in GOLDEN_NAMES:
        paths += list(root.glob(f"ai/**/{name}"))
        paths += list(root.glob(f"bin/Cinnabar/**/{name}"))
    paths += list(root.glob("ai/**/*golden*.json"))
    unique: list[Path] = []
    for path in paths:
        if path.is_file() and path not in unique:
            unique.append(path)
    return unique


def _sample_expected(sample: dict) -> tuple[str, object] | None:
    for key in EXPECTED_OUT_KEYS:
        value = sample.get(key)
        if isinstance(value, list) and len(value) == 3:
            return "normalized", value
    if all(isinstance(sample.get(k), (int, float)) for k in ("lat", "lon", "depth")):
        return "decoded", [sample["lat"], sample["lon"], sample["depth"]]
    if isinstance(sample.get("err_km"), (int, float)):
        return "error", sample["err_km"]
    return None


def _decode(model: dict, sample: dict, out: list[float]) -> tuple[float, float, float]:
    scales = model["scales"]
    ref_lat, ref_lon = float(sample["ref_lat"]), float(sample["ref_lon"])
    ex = out[0] * scales["out_dist_scale_km"]
    ey = out[1] * scales["out_dist_scale_km"]
    depth = out[2] * scales["depth_scale_km"]
    cos_ref = math.cos(math.radians(ref_lat))
    lon = ref_lon + ex / (scales["km_per_deg_lon"] * cos_ref)
    lat = ref_lat + ey / scales["km_per_deg_lat"]
    return lon, lat, depth


def _error_km(model: dict, sample: dict, out: list[float]) -> float:
    lon, lat, _ = _decode(model, sample, out)
    eq_lat, eq_lon = float(sample["eq_lat"]), float(sample["eq_lon"])
    d_lat = lat - eq_lat
    d_lon = (lon - eq_lon) * math.cos(math.radians(eq_lat))
    scales = model["scales"]
    return math.hypot(d_lat * scales["km_per_deg_lat"], d_lon * scales["km_per_deg_lon"])


def check_schema_and_golden(rep: Report, root: Path, golden_arg: str | None,
                            tolerance: float) -> None:
    model_path = root / "bin/Cinnabar/ai/epicenter_model.json"
    samples_path = root / "bin/Cinnabar/ai/selfcheck_samples.json"
    model_payload = _load_json(model_path)
    samples_payload = _load_json(samples_path)
    if not isinstance(model_payload, dict) or not isinstance(samples_payload, dict):
        rep.fail("schema_version 一致性", "模型或自检样本 JSON 无法解析，无法继续。")
        return
    model = model_payload.get("model") or {}
    versions = {
        "model": model_payload.get("schema_version"),
        "selfcheck": samples_payload.get("schema_version"),
    }
    golden_files = _find_golden(root, golden_arg)
    for path in golden_files:
        payload = _load_json(path)
        if isinstance(payload, dict) and "schema_version" in payload:
            versions[path.name] = payload["schema_version"]
    distinct = {v for v in versions.values() if v is not None}
    if len(distinct) == 1 and all(v is not None for v in versions.values()):
        rep.ok("schema_version 一致性", "版本：" + "，".join(f"{k}={v}" for k, v in versions.items()))
    else:
        rep.fail("schema_version 一致性", "版本不一致或缺失：" + json.dumps(versions, ensure_ascii=False))

    weights, biases = model.get("weights"), model.get("biases")
    dims = [model.get("input_dim"), *(model.get("hidden_sizes") or []), model.get("output_dim")]
    if not isinstance(weights, list) or not isinstance(biases, list) or not all(isinstance(d, int) for d in dims):
        rep.fail("逐样本前向复算", "模型结构字段不完整，无法复算。")
        return

    # 逐样本前向：优先用独立金标准的期望输出，否则用 selfcheck 样本做聚合比对。
    golden_samples: list[tuple[str, dict, str, object]] = []
    for path in golden_files:
        payload = _load_json(path)
        if not isinstance(payload, dict):
            continue
        for sample in payload.get("samples", []) if isinstance(payload.get("samples"), list) else []:
            if not isinstance(sample, dict) or not isinstance(sample.get("x"), list):
                continue
            expected = _sample_expected(sample)
            if expected:
                golden_samples.append((str(path), sample, expected[0], expected[1]))
    if not golden_samples:
        for sample in samples_payload.get("samples", []):
            if isinstance(sample, dict):
                expected = _sample_expected(sample)
                if expected:
                    golden_samples.append((str(samples_path), sample, expected[0], expected[1]))

    if not golden_samples:
        rep.fail(
            "金标准逐样本比对",
            "未找到逐样本期望输出。可接受任一形式：\n"
            "  1) 独立文件 ai/golden_vectors.json（含 samples[].x 与 out/expected/y 或 lat/lon/depth）；\n"
            "  2) 在 bin/Cinnabar/ai/selfcheck_samples.json 的每条 sample 内增加 out/expected/y。\n"
            "当前 selfcheck 仅有 x 与真实震源，无法做逐样本比对。",
        )
    else:
        checked = 0
        bad_dim = 0
        max_norm = max_km = max_err = 0.0
        source = golden_samples[0][0]
        for _, sample, kind, expected in golden_samples:
            x = sample["x"]
            if len(x) != dims[0]:
                bad_dim += 1
                continue
            out = _forward(weights, biases, [float(v) for v in x])
            if kind == "normalized":
                diff = max(abs(out[i] - float(expected[i])) for i in range(3))
                max_norm = max(max_norm, diff)
            elif kind == "decoded":
                lon, lat, depth = _decode(model, sample, out)
                scales = model["scales"]
                diff = math.hypot(
                    (lat - float(expected[1])) * scales["km_per_deg_lat"],
                    (lon - float(expected[0])) * scales["km_per_deg_lon"]
                    * math.cos(math.radians(float(expected[1]))),
                )
                max_km = max(max_km, diff)
                max_km = max(max_km, abs(depth - float(expected[2])))
            else:
                max_err = max(max_err, abs(_error_km(model, sample, out) - float(expected)))
            checked += 1
        detail = (
            f"来源 {source}，逐样本 {checked} 条；最大归一化输出偏差 {max_norm:.2e}，"
            f"最大位置偏差 {max_km:.4f}km，最大误差偏差 {max_err:.4f}km"
        )
        threshold = 1e-5 if max_norm else max(tolerance / 10, 0.01)
        if bad_dim or max_norm > 1e-5 or max_km > max(tolerance / 10, 0.01) or max_err > max(tolerance / 10, 0.01):
            rep.fail("金标准逐样本比对", detail + f"\n维度不一致 {bad_dim} 条；阈值 {threshold}")
        else:
            rep.ok("金标准逐样本比对", detail)

    # selfcheck 聚合复算：不依赖 numpy，可与 qa_ai_selfcheck 相互印证。
    baseline = samples_payload.get("python_baseline") or {}
    errs, depth_errs = [], []
    for sample in samples_payload.get("samples", []):
        if not isinstance(sample, dict) or not isinstance(sample.get("x"), list):
            continue
        if len(sample["x"]) != dims[0]:
            continue
        out = _forward(weights, biases, [float(v) for v in sample["x"]])
        errs.append(_error_km(model, sample, out))
        _, _, depth = _decode(model, sample, out)
        depth_errs.append(abs(depth - float(sample["eq_depth"])))
    if errs and baseline:
        recomputed = {
            "median_km": statistics.median(errs),
            "mean_km": statistics.fmean(errs),
            "p90_km": _percentile(errs, 90),
            "median_depth_km": statistics.median(depth_errs),
        }
        deltas = {
            key: abs(recomputed[key] - float(baseline[key]))
            for key in recomputed if isinstance(baseline.get(key), (int, float))
        }
        worst = max(deltas.values()) if deltas else 0.0
        if worst <= tolerance:
            rep.ok(
                "selfcheck 聚合复算（纯 Python）",
                f"{len(errs)} 条，最大偏差 {worst:.4f}km（容差 {tolerance}km）",
            )
        else:
            rep.fail(
                "selfcheck 聚合复算（纯 Python）",
                f"{len(errs)} 条，最大偏差 {worst:.4f}km 超过容差 {tolerance}km；"
                "请检查权重、特征缩放与基准是否同步。",
            )


def check_java_checks(rep: Report, root: Path) -> None:
    sources = _java_sources(root)
    model_src = _text(sources["EpicenterAI.java"])
    self_src = _text(sources["SelfCheck.java"])

    schema_src = "schema_version" in model_src or "schema_version" in self_src
    schema_guard = bool(
        re.search(r"schema[_ ]?version", model_src + self_src, re.IGNORECASE)
        and re.search(r"SUPPORTED|IllegalStateException|IllegalArgumentException|!=|equals",
                      model_src + self_src)
    )
    if schema_src and schema_guard:
        rep.ok("Java schema_version 校验（静态）", "源码读取并校验 schema_version")
    else:
        rep.fail(
            "Java schema_version 校验（静态）",
            "ai-java 源码未读取/校验 schema_version；跨语言协议变更时无法提前报错。",
        )

    dim_guard = bool(
        re.search(r"x\.length\s*(?:!=|<)\s*(?:ai\.)?inputDim", model_src + self_src)
        or re.search(r"xArr\.size\(\)\s*!=\s*(?:ai\.)?inputDim", model_src + self_src)
        or re.search(r"inputDim\s*!=\s*x\.length", model_src + self_src)
    )
    silent = bool(re.search(r"k\s*<\s*x\.length\s*&&\s*k\s*<\s*xArr\.size\(\)", self_src))
    weight_guard = bool(
        re.search(r"(?:w\.length|weights\[0\]\.length|inDim)\s*!=\s*inputDim", model_src)
        or re.search(r"inDim\s*!=\s*inputDim", model_src)
    )
    if dim_guard and weight_guard and not silent:
        rep.ok("Java 维度校验（静态）", "样本 x 维度与首层权重维度均有校验")
    else:
        reasons = []
        if not dim_guard:
            reasons.append("缺少 x 维度与 inputDim 的显式校验")
        if not weight_guard:
            reasons.append("缺少首层权重输入维度与 inputDim 的校验")
        if silent:
            reasons.append("SelfCheck 仍以 k < x.length && k < xArr.size() 静默截断/补零")
        rep.fail("Java 维度校验（静态）", "；".join(reasons))

    cls = root / "bin/Cinnabar/net/globalquake/ai"
    epicenter_cls = cls / "EpicenterAI.class"
    if schema_src and epicenter_cls.is_file():
        if b"schema_version" in epicenter_cls.read_bytes():
            rep.ok("编译产物包含 schema 校验", "EpicenterAI.class 已重新编译")
        else:
            rep.fail(
                "编译产物包含 schema 校验",
                "源码已加入 schema_version，但 EpicenterAI.class 中不存在该常量；"
                "请用 Java 22 重新执行 javac -cp 'libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java",
            )


def check_java_selfcheck(rep: Report, root: Path) -> None:
    java, javac = shutil.which("java"), shutil.which("javac")
    if not java or not javac:
        rep.skip("Java 自检实跑", "未找到 java/javac，未实测；需在 Java 22+ 环境补测。")
        return
    try:
        proc = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=30)
        version = (proc.stdout or "") + (proc.stderr or "")
        major = int(re.search(r'version "(\d+)', version).group(1)) if re.search(r'version "(\d+)', version) else 0
    except (OSError, subprocess.SubprocessError, AttributeError):
        major = 0
    if major < 22:
        rep.fail("Java 自检实跑", f"当前 Java {major or '未知'}，需要 22+ 才能加载 AI 类。")
        return
    temp = Path(tempfile.mkdtemp(prefix="cinnabar-v01-java-"))
    try:
        harness = temp / "net/globalquake/ai/QASelfCheckMain.java"
        harness.parent.mkdir(parents=True)
        harness.write_text(
            "package net.globalquake.ai;\n"
            "public final class QASelfCheckMain {\n"
            "  public static void main(String[] args) {\n"
            "    SelfCheckResult r = SelfCheck.run();\n"
            "    System.out.println(\"QA\\t\" + r.n + \"\\t\" + r.ok + \"\\t\" + r.javaMedianKm\n"
            "      + \"\\t\" + r.javaMeanKm + \"\\t\" + r.javaP90Km + \"\\t\" + r.pyMedianKm);\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        classpath = f"{root / 'bin/Cinnabar'}:{root / 'libs'}/*"
        compile_proc = subprocess.run(
            [javac, "-cp", classpath, "-d", str(temp), str(harness)],
            capture_output=True, text=True, timeout=180,
        )
        if compile_proc.returncode != 0:
            rep.fail("Java 自检实跑", "harness 编译失败：\n" + (compile_proc.stderr or "").strip()[-800:])
            return
        run_proc = subprocess.run(
            [java, "-Djava.awt.headless=true", "-cp", f"{temp}:{classpath}",
             "net.globalquake.ai.QASelfCheckMain"],
            capture_output=True, text=True, timeout=300,
        )
        if run_proc.returncode != 0:
            rep.fail("Java 自检实跑", "运行失败：\n" + (run_proc.stderr or "").strip()[-800:])
            return
        line = next((ln for ln in run_proc.stdout.splitlines() if ln.startswith("QA\t")), None)
        if not line:
            rep.fail("Java 自检实跑", "未解析到 QA 输出：" + run_proc.stdout[-300:])
            return
        parts = line.split("\t")
        n, ok, jm, jmean, jp90, pym = int(parts[1]), parts[2] == "true", *map(float, parts[3:7])
        detail = f"样本 {n}；Java 中位 {jm:.2f}km / Python 基准 {pym:.2f}km；ok={ok}"
        if ok and abs(jm - pym) <= 3.0:
            rep.ok("Java 自检实跑", detail)
        else:
            rep.fail("Java 自检实跑", detail)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


# --------------------------------------------------------------------------- C UI
def check_ui(rep: Report, root: Path) -> None:
    sources = _java_sources(root)
    accuracy_hits: list[str] = []
    metadata_hits: list[str] = []
    literals_by_file: dict[str, list[str]] = {}
    for name in UI_FILES:
        text = _text(sources[name])
        literals = _string_literals(text)
        literals_by_file[name] = literals
        for literal in literals:
            if re.search(r"(?<![\w.])\d+(?:\.\d+)?\s*(?:km|公里)", literal) and "%" not in literal:
                accuracy_hits.append(f"{name}: {literal!r}")
            if re.search(r"\b36-96-96-3\b|13\s?155|1\s?500", literal):
                metadata_hits.append(f"{name}: {literal!r}")
            for number in BASELINE_NUMBERS:
                if re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", literal):
                    accuracy_hits.append(f"{name}: 含历史精度数字 {number}：{literal!r}")
    if accuracy_hits:
        rep.fail("UI 硬编码精度数字", "\n".join(accuracy_hits[:10]))
    else:
        rep.ok("UI 硬编码精度数字", "未发现字面量形式的 km 精度/历史基准数字")

    ui_text = "".join(_text(sources[name]) for name in UI_FILES)
    dynamic_refs = [
        token for token in ("architecture()", "nParams", "trainMedianKm", "valMedianKm",
                            "javaMedianKm", "pyMedianKm", "sc.n", "sc.ok", "trainedAt")
        if token in ui_text
    ]
    if dynamic_refs:
        rep.ok("UI 绑定动态数据", "使用：" + "、".join(dynamic_refs))
    else:
        rep.fail("UI 绑定动态数据", "未发现从 EpicenterAI/SelfCheck 读取精度或结构的字段。")

    if metadata_hits:
        rep.warn(
            "UI 硬编码结构/参数/样本数",
            "以下文案写死，权重或样本数变化后会失真：\n" + "\n".join(metadata_hits[:8]),
        )

    demo_source: list[str] = []
    java_dir = root / "ai-java/src/net/globalquake/ai"
    for path in sorted(java_dir.glob("*.java")):
        for line_no, line in enumerate(_text(path).splitlines(), start=1):
            if "演示" in line and re.search(r"未接入|非实时|模拟", line):
                demo_source.append(f"{path.name}:{line_no}: {line.strip()[:120]}")
    if demo_source:
        rep.ok("演示态标注（源码）", "\n".join(demo_source))
    else:
        rep.fail(
            "演示态标注（源码）",
            "AI 界面未发现同时含“演示”与“未接入/非实时/模拟”的可见文案；"
            "用户会把跨分布精度当成实时产品指标。",
        )

    cls = root / "bin/Cinnabar/net/globalquake/ai"
    if demo_source:
        compiled = b"".join(
            path.read_bytes() for path in sorted(cls.glob("*.class"))
        )
        if "演示".encode("utf-8") in compiled and (
            "未接入".encode("utf-8") in compiled or "非实时".encode("utf-8") in compiled
        ):
            rep.ok("演示态标注（编译产物）", "AI 界面 class 已包含演示态文案")
        else:
            rep.fail(
                "演示态标注（编译产物）",
                "源码已标注但 AI 界面 class 未更新；请用 Java 22 重新编译后再验收。",
            )


# --------------------------------------------------------------------------- D run.sh
def check_launcher(rep: Report, root: Path) -> None:
    path = root / "run.sh"
    text = _text(path)
    if not text:
        rep.fail("run.sh Java 门槛", "run.sh 缺失或不可读。")
        return
    if re.search(r"major_version\s*<\s*22", text) or re.search(r"(?:JAVA|JDK)_?(?:REQUIRED|MIN)\s*=\s*22", text) \
            or re.search(r"class\s+file|读.*class.*版本", text):
        rep.ok("run.sh Java 门槛", "已按 Java 22+ 校验（或按 class 版本动态判断）")
    else:
        rep.fail(
            "run.sh Java 门槛",
            "仍只校验 Java 17（run.sh:21）；AI 类为 major 66，17–21 会放行后启动失败。",
        )


# --------------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description="Cinnabar v0.1 专项验收")
    parser.add_argument("--repo", default=str(ROOT))
    parser.add_argument("--python", default=sys.executable, help="动态探针解释器（需 numpy）")
    parser.add_argument("--no-dynamic", action="store_true", help="跳过事件级切分动态探针")
    parser.add_argument("--no-java", action="store_true", help="跳过 Java 自检实跑")
    parser.add_argument("--metrics", default=None, help="显式指定训练摘要 JSON")
    parser.add_argument("--golden", default=None, help="显式指定金标准向量 JSON")
    parser.add_argument("--tolerance", type=float, default=0.5, help="聚合复算容差 km")
    args = parser.parse_args()

    root = Path(args.repo).resolve()
    if not (root / "ai").is_dir():
        print(f"错误：{root} 下找不到 ai/。")
        return 2

    rep = Report("Cinnabar v0.1 专项验收")
    print(f"仓库：{root}")
    print(f"解释器：{args.python}")

    rep.section("A. 评估口径：事件级切分与指标输出")
    static_ok = check_event_split_static(rep, root)
    dynamic_ok: bool | None = None
    if not args.no_dynamic:
        dynamic_ok = check_event_split_dynamic(rep, root, args.python)
    if static_ok or dynamic_ok:
        if not static_ok:
            rep.ok("事件级切分存在性", "代码关键字未命中，但动态探针已证明 train/val 事件集合不重叠")
    elif dynamic_ok is None:
        rep.warn(
            "事件级切分存在性",
            "静态关键字未命中，动态探针未执行或无法验证；需人工核对，或补 numpy 后重跑。",
        )
    check_metrics_output(rep, root, args.metrics)

    rep.section("B. schema_version、金标准逐样本与 Java 维度校验")
    check_schema_and_golden(rep, root, args.golden, args.tolerance)
    check_java_checks(rep, root)
    if not args.no_java:
        check_java_selfcheck(rep, root)

    rep.section("C. UI 精度数字与演示态标注")
    check_ui(rep, root)

    rep.section("D. 启动脚本 Java 门槛")
    check_launcher(rep, root)

    return rep.finish()


if __name__ == "__main__":
    raise SystemExit(main())
