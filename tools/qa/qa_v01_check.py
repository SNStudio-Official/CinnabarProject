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
SPLIT_KEYS = ("train", "val", "valid", "validation", "test", "val_regions")
EXPECTED_OUT_KEYS = ("out", "expected", "expected_out", "golden_out", "y", "output")
GOLDEN_NAMES = ("golden_vectors.json", "golden.json", "gold_outputs.json")


# --------------------------------------------------------------------------- 通用
def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _resolve(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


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


def _artifact_path(root: Path, name: str) -> Path:
    """v0.1 训练产物在 ai/model_weights；兼容旧布局回退到部署副本。"""
    train = root / "ai/model_weights" / name
    return train if train.is_file() else root / "bin/Cinnabar/ai" / name


def _forward_layers(weights: list, biases: list, x: list[float]) -> list[list[float]]:
    """返回 [输入, 隐藏层..., 输出]，与 Java EpicenterAI.forwardLayers 对齐。"""
    acts = [list(x)]
    h = list(x)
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
        acts.append(h)
    return acts


def _forward(weights: list, biases: list, x: list[float]) -> list[float]:
    return _forward_layers(weights, biases, x)[-1]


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

def catalog_probe():
    from pathlib import Path
    path = None
    for cand in (Path("data/cenc_catalog.csv"), Path("ai/data/cenc_catalog.csv")):
        if cand.is_file():
            path = cand
            break
    if path is None:
        return None
    catalog = generator.load_cenc_catalog(str(path))
    train, val, region, info = generator.split_catalog(catalog)
    from collections import Counter
    base = Counter(map(tuple, catalog))
    parts = Counter(map(tuple, train)) + Counter(map(tuple, val)) + Counter(map(tuple, region))
    lost = sum((base - parts).values())
    extra = sum((parts - base).values())
    st, sv, sr = set(map(tuple, train)), set(map(tuple, val)), set(map(tuple, region))
    return {
        "ok": True, "mode": "catalog",
        "train_samples": info["events_train"], "val_samples": info["events_val"],
        "train_ids": len(train), "val_ids": len(val),
        "identified": len(catalog),
        "partition_ok": lost == 0 and extra == 0 and len(train) + len(val) + len(region) == len(catalog),
        "coord_overlap": len(st & sv) + len(st & sr) + len(sv & sr),
        "strategy": info.get("strategy"), "regions": info.get("region_cells_held_out"),
    }

try:
    probe = catalog_probe()
    if probe:
        print(json.dumps(probe, ensure_ascii=False))
        raise SystemExit(0)
except SystemExit:
    raise
except BaseException:
    pass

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
        if data.get("mode") == "catalog":
            detail = (
                f"真实目录探针（{data.get('strategy')}）：train {data['train_ids']} / "
                f"val {data['val_ids']} 事件，留出区域 {data.get('regions')} 块；"
                f"记录级分区{'完整' if data.get('partition_ok') else '有丢失/重复'}"
                f"（坐标重复 {data.get('coord_overlap', 0)} 组属不同事件，不计泄漏）"
            )
            if not data.get("partition_ok"):
                rep.fail("事件级切分（动态探针）", detail + "；目录事件未做到一条只进一个集合。")
                return False
            if data["train_ids"] and data["val_ids"]:
                rep.ok("事件级切分（动态探针）", detail)
                return True
            rep.warn("事件级切分（动态探针）", detail + "；某一侧为空。")
            return None
        else:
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
        candidates.append(_resolve(root, explicit))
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
        paths.append(_resolve(root, explicit))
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
    model_path = _artifact_path(root, "epicenter_model.json")
    samples_path = _artifact_path(root, "selfcheck_samples.json")
    model_payload = _load_json(model_path)
    samples_payload = _load_json(samples_path)
    if not isinstance(model_payload, dict) or not isinstance(samples_payload, dict):
        rep.fail("schema_version 与模型绑定", "模型或自检样本 JSON 无法解析，无法继续。")
        return
    model = model_payload.get("model") or {}
    model_v = model_payload.get("schema_version")
    samples_v = samples_payload.get("schema_version")
    golden_files = _find_golden(root, golden_arg)
    golden_payloads: list[tuple[Path, dict]] = []
    issues: list[str] = []
    if model_v != 1:
        issues.append(f"模型 schema_version={model_v}，Java 客户端支持 1")
    if samples_v != 2:
        issues.append(f"自检样本 schema_version={samples_v}，v0.1 要求 2（逐样本 out/err）")
    if not golden_files:
        issues.append("未找到金标准文件 ai/model_weights/golden_vectors.json")
    for path in golden_files:
        payload = _load_json(path)
        if not isinstance(payload, dict):
            issues.append(f"{path} 无法解析")
            continue
        golden_payloads.append((path, payload))
        if payload.get("schema_version") != 1:
            issues.append(f"{path.name} schema_version={payload.get('schema_version')}，金标准协议要求 1")

    model_meta = {
        "trained_at": model.get("trained_at"),
        "n_params": model.get("n_params"),
        "input_dim": model.get("input_dim"),
        "hidden_sizes": model.get("hidden_sizes"),
    }
    for label, payload in [("selfcheck", samples_payload)] + [
        (path.name, payload) for path, payload in golden_payloads
    ]:
        meta = payload.get("model")
        if not isinstance(meta, dict):
            issues.append(f"{label} 缺少 model 指纹，无法证明与当前权重同源")
            continue
        for key, want in model_meta.items():
            got = meta.get(key)
            if got != want:
                issues.append(f"{label}.model.{key}={got}，与模型 {want} 不一致")
    if issues:
        rep.fail("schema_version 与模型绑定", "\n".join(issues))
    else:
        rep.ok(
            "schema_version 与模型绑定",
            "model=1，selfcheck=2，golden=1（独立协议）；三者的 trained_at/"
            "n_params/input_dim/hidden_sizes 与当前模型一致",
        )

    weights, biases = model.get("weights"), model.get("biases")
    dims = [model.get("input_dim"), *(model.get("hidden_sizes") or []), model.get("output_dim")]
    if not isinstance(weights, list) or not isinstance(biases, list) or not all(isinstance(d, int) for d in dims):
        rep.fail("逐样本前向复算", "模型结构字段不完整，无法复算。")
        return

    # 逐样本：selfcheck_samples 的 out / err_km 是 Python 对同一条 x 的金标准输出。
    sc_samples = samples_payload.get("samples") if isinstance(samples_payload.get("samples"), list) else []
    tol = samples_payload.get("tolerance") or {}
    out_tol = float(tol.get("out_abs", 1e-5))
    err_tol = float(tol.get("err_km", 0.002))
    max_out = max_err = max_depth = 0.0
    bad_dim: list[int] = []
    missing_out = 0
    for i, sample in enumerate(sc_samples):
        x = sample.get("x") if isinstance(sample, dict) else None
        if not isinstance(x, list):
            bad_dim.append(i)
            continue
        if len(x) != dims[0]:
            bad_dim.append(i)
            continue
        out = _forward(weights, biases, [float(v) for v in x])
        py_out = sample.get("out")
        if not isinstance(py_out, list) or len(py_out) != 3:
            missing_out += 1
            continue
        max_out = max(max_out, max(abs(out[j] - float(py_out[j])) for j in range(3)))
        if isinstance(sample.get("err_km"), (int, float)):
            max_err = max(max_err, abs(_error_km(model, sample, out) - float(sample["err_km"])))
        if isinstance(sample.get("depth_err_km"), (int, float)):
            _, _, depth = _decode(model, sample, out)
            max_depth = max(max_depth, abs(abs(depth - float(sample["eq_depth"])) - float(sample["depth_err_km"])))
    if not sc_samples:
        rep.fail("逐样本金标准（selfcheck）", "样本为空。")
    elif missing_out:
        rep.fail("逐样本金标准（selfcheck）", f"{missing_out}/{len(sc_samples)} 条缺少 out，无法逐样本比对。")
    elif bad_dim:
        rep.fail("逐样本金标准（selfcheck）", f"{len(bad_dim)} 条 x 维度不是 {dims[0]}（例：#{bad_dim[0]}）。")
    elif max_out > out_tol or max_err > err_tol:
        rep.fail(
            "逐样本金标准（selfcheck）",
            f"{len(sc_samples)} 条；|Δout|max={max_out:.2e}（限 {out_tol:g}），"
            f"|Δerr|max={max_err:.4f}km（限 {err_tol:g}km）",
        )
    else:
        rep.ok(
            "逐样本金标准（selfcheck）",
            f"{len(sc_samples)} 条；|Δout|max={max_out:.2e}（限 {out_tol:g}），"
            f"|Δerr|max={max_err:.4f}km（限 {err_tol:g}km），"
            f"|Δdepth_err|max={max_depth:.4f}km",
        )

    # 逐层：golden_vectors 的 vectors[].layers，与 Java forwardLayers 同构。
    vectors: list[tuple[Path, dict, dict]] = []
    for path, payload in golden_payloads:
        if isinstance(payload.get("vectors"), list):
            for vec in payload["vectors"]:
                if isinstance(vec, dict):
                    vectors.append((path, payload, vec))
    if vectors:
        gtol = vectors[0][1].get("tolerance") or {}
        rtol = float(gtol.get("rtol", 1e-5))
        atol = float(gtol.get("atol", 1e-6))
        max_ratio = 0.0
        problems: list[str] = []
        for path, payload, vec in vectors:
            x = vec.get("x")
            layers = vec.get("layers")
            if not isinstance(x, list) or len(x) != dims[0]:
                problems.append(f"{path.name} 存在 x 维度不是 {dims[0]} 的向量")
                continue
            if not isinstance(layers, list):
                problems.append(f"{path.name} 存在缺 layers 的向量")
                continue
            acts = _forward_layers(weights, biases, [float(v) for v in x])
            if len(layers) != len(acts):
                problems.append(f"层数 {len(layers)} != {len(acts)}")
                continue
            for l, (expected_layer, actual_layer) in enumerate(zip(layers, acts)):
                if not isinstance(expected_layer, list) or len(expected_layer) != len(actual_layer):
                    problems.append(f"第 {l} 层维度不一致")
                    continue
                for expected, actual in zip(expected_layer, actual_layer):
                    ratio = abs(actual - float(expected)) / (atol + rtol * abs(float(expected)))
                    max_ratio = max(max_ratio, ratio)
        if problems:
            rep.fail("逐层金标准（golden）", "；".join(problems[:5]))
        elif max_ratio <= 1.0:
            rep.ok(
                "逐层金标准（golden）",
                f"{len(vectors)} 条向量、{len(acts)} 层；最大容差占用率 {max_ratio:.3f}（≤1 通过）",
            )
        else:
            rep.fail(
                "逐层金标准（golden）",
                f"最大容差占用率 {max_ratio:.3f} > 1；Python/Java 前向或权重不一致。",
            )
    else:
        rep.fail("逐层金标准（golden）", "未找到 vectors[].layers 形式的金标准。")

    # 聚合复算：与 qa_ai_selfcheck 相互印证。
    baseline = samples_payload.get("python_baseline") or {}
    errs, depth_errs = [], []
    for sample in sc_samples:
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


def check_java_checks(rep: Report, root: Path, check_compiled: bool = True) -> None:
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
        re.search(r"(?:w\.length|weights\[0\]\.length|inDim)\s*!=\s*(?:inputDim|layerIn)", model_src)
        or re.search(r"inDim\s*!=\s*inputDim", model_src)
        or re.search(r"layerIn\s*!=\s*outputDim", model_src)
    )
    if dim_guard and weight_guard and not silent:
        rep.ok("Java 维度校验（静态）", "forward 输入维度、SelfCheck 样本数组维度与各层权重维度均有校验")
    else:
        reasons = []
        if not dim_guard:
            reasons.append("缺少 x 维度与 inputDim 的显式校验")
        if not weight_guard:
            reasons.append("缺少各层权重输入维度与 inputDim/前一层输出维度的校验")
        if silent:
            reasons.append(
                "SelfCheck 仍以 k < x.length && k < xArr.size() 静默截断/补零，"
                "样本或金标准 x 维度不符时不会报错"
            )
        rep.fail("Java 维度校验（静态）", "；".join(reasons))

    cls = root / "bin/Cinnabar/net/globalquake/ai"
    epicenter_cls = cls / "EpicenterAI.class"
    if not check_compiled:
        rep.skip("编译产物包含 schema 校验", "未重编译（无 Java 22 环境或 --skip-compiled），class 新鲜度未验证。")
    elif schema_src and epicenter_cls.is_file():
        if b"schema_version" in epicenter_cls.read_bytes():
            rep.ok("编译产物包含 schema 校验", "EpicenterAI.class 已重新编译")
        else:
            rep.fail(
                "编译产物包含 schema 校验",
                "源码已加入 schema_version，但 EpicenterAI.class 中不存在该常量；"
                "请用 Java 22 重新执行 javac -cp 'bin/Cinnabar:libs/*' -d bin/Cinnabar ai-java/src/net/globalquake/ai/*.java",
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
            "    System.out.println(\"QA\\t\" + r.n + \"\\t\" + r.ok + \"\\t\" + r.perSample\n"
            "      + \"\\t\" + r.maxOutDelta + \"\\t\" + r.maxErrDeltaKm\n"
            "      + \"\\t\" + r.goldenVectors + \"\\t\" + r.goldenMaxTolRatio + \"\\t\" + r.goldenOk\n"
            "      + \"\\t\" + r.javaMedianKm + \"\\t\" + r.pyMedianKm);\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        # 用训练产物做 classpath 资源，不复制到 bin/Cinnabar/ai（部署不在验收范围）
        res = temp / "res"
        (res / "ai").mkdir(parents=True)
        for name in ("epicenter_model.json", "selfcheck_samples.json", "golden_vectors.json"):
            src = root / "ai/model_weights" / name
            if not src.is_file():
                src = root / "bin/Cinnabar/ai" / name
            if src.is_file():
                shutil.copy2(src, res / "ai" / name)
        classpath = f"{root / 'bin/Cinnabar'}:{root / 'libs'}/*"
        compile_proc = subprocess.run(
            [javac, "-cp", classpath, "-d", str(temp), str(harness)],
            capture_output=True, text=True, timeout=180,
        )
        if compile_proc.returncode != 0:
            rep.fail("Java 自检实跑", "harness 编译失败：\n" + (compile_proc.stderr or "").strip()[-800:])
            return
        run_proc = subprocess.run(
            [java, "-Djava.awt.headless=true", "-cp", f"{temp}:{res}:{classpath}",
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
        n = int(parts[1])
        ok, per_sample, golden_ok = parts[2] == "true", parts[3] == "true", parts[8] == "true"
        max_out, max_err = float(parts[4]), float(parts[5])
        golden_n, golden_ratio = int(parts[6]), float(parts[7])
        jm, pym = float(parts[9]), float(parts[10])
        detail = (
            f"n={n}；perSample={per_sample}，|Δout|max={max_out:.2e}，"
            f"|Δerr|max={max_err:.4f}km；golden={golden_n} 条，容差占用率 {golden_ratio:.3f}；"
            f"Java 中位 {jm:.2f}km / Python {pym:.2f}km"
        )
        if (
            n == 1500 and ok and per_sample and max_out <= 1e-5 and max_err <= 0.002
            and golden_ok and golden_n > 0 and golden_ratio <= 1.0 and abs(jm - pym) <= 3.0
        ):
            rep.ok("Java 自检实跑", detail)
        else:
            rep.fail("Java 自检实跑", detail)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


# --------------------------------------------------------------------------- C UI
def check_ui(rep: Report, root: Path, check_compiled: bool = True) -> None:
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
    if not demo_source:
        pass
    elif not check_compiled:
        rep.skip("演示态标注（编译产物）", "未重编译（无 Java 22 环境或 --skip-compiled），class 新鲜度未验证。")
    else:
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
    parser.add_argument(
        "--skip-compiled", action="store_true",
        help="未重编译时跳过 class 新鲜度检查（仅检查源码）",
    )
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
    check_java_checks(rep, root, check_compiled=not args.skip_compiled)
    if not args.no_java:
        check_java_selfcheck(rep, root)

    rep.section("C. UI 精度数字与演示态标注")
    check_ui(rep, root, check_compiled=not args.skip_compiled)

    rep.section("D. 启动脚本 Java 门槛")
    check_launcher(rep, root)

    return rep.finish()


if __name__ == "__main__":
    raise SystemExit(main())
