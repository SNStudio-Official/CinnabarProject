"""导出 Java 端自检样本集(逐样本金标准)。

用独立种子(DATA_SEED+2)生成一批独立样本,导出:
  - 已归一化的网络输入 x(36 维,6 位小数),Java 直接喂给 MLP;
  - 解码所需的参考台站经纬度(ref = 最早到时台站)与真实震源;
  - Python 端对同一份(舍入后的)x 计算出的逐样本输出 out、震中误差 err_km、深度误差;
  - Python 基准分位数(median/mean/p90/p99),供 Java 端逐样本比对。

Java 端按 features.decode_output 完全相同的公式反归一化,并逐样本比较:
  |Java_output - Python_output| 的最大值,以及 |Java_err - Python_err| 的最大值。
因此 "推理一致" 不再只看中位误差,而是逐样本最大偏差 + 分位数。

样本分布说明:本样本集来自合成数据生成器(跨分布参考),不是训练/验证分布;
震中中位误差约 50km 属正常水平,不可与训练集指标混用。

产物写入 config.SELFCHECK_JSON(ai/model_weights/selfcheck_samples.json),
需复制到 bin/Cinnabar/ai/selfcheck_samples.json 供 Java 端(classpath 资源)自检。
"""
from __future__ import annotations

import json
import math

import numpy as np

import config
from features import build_features, decode_output
from generator import DataGenerator
from model import MLP, load_weights

N_SELFCHECK = 1500
SELFCHECK_SEED = config.DATA_SEED + 2
SAMPLE_SCHEMA_VERSION = 2
_KM_PER_DEG_LAT = 110.574
_KM_PER_DEG_LON = 111.320
# 与 Java SelfCheck 保持一致的判定容差(写入 JSON 便于核对,Java 侧硬编码同值)
OUT_ABS_TOL = 1e-5
ERR_DELTA_TOL_KM = 0.002


def _err_km(lat: float, lon: float, eq_lat: float, eq_lon: float) -> float:
    d_lat = lat - eq_lat
    d_lon = (lon - eq_lon) * math.cos(math.radians(eq_lat))
    return math.hypot(d_lat * _KM_PER_DEG_LAT, d_lon * _KM_PER_DEG_LON)


def main() -> None:
    # 加载已训练模型
    with open(config.MODEL_JSON, "r", encoding="utf-8") as f:
        raw = json.load(f)
    m = raw["model"]
    model = MLP(input_dim=m["input_dim"], hidden_sizes=m["hidden_sizes"], output_dim=m["output_dim"])
    load_weights(model, {"weights": m["weights"], "biases": m["biases"]})

    gen = DataGenerator(SELFCHECK_SEED)
    samples = gen.generate(N_SELFCHECK)

    # Java 读的是 JSON 里 6 位小数的 x,因此 Python 基准也必须用舍入后的 x 计算,
    # 否则逐样本比对的偏差里会混入导出舍入误差。
    xs_full = np.asarray([build_features(s.arrivals) for s in samples], dtype=np.float32)
    xs_rounded = np.round(xs_full.astype(np.float64), 6).astype(np.float32)
    out = model.predict(xs_rounded)

    exported = []
    errs = []
    depth_errs = []
    for i, s in enumerate(samples):
        arr = sorted(s.arrivals, key=lambda a: a[2])
        ref_lat, ref_lon, _ = arr[0]
        lon, lat, depth = decode_output(out[i], s.arrivals)
        e = _err_km(lat, lon, s.eq_lat, s.eq_lon)
        de = abs(depth - s.eq_depth)
        errs.append(e)
        depth_errs.append(de)
        exported.append({
            "x": [round(float(v), 6) for v in xs_rounded[i]],
            "out": [round(float(v), 9) for v in out[i]],
            "err_km": round(float(e), 4),
            "depth_err_km": round(float(de), 4),
            "ref_lat": round(ref_lat, 6),
            "ref_lon": round(ref_lon, 6),
            "eq_lat": round(s.eq_lat, 6),
            "eq_lon": round(s.eq_lon, 6),
            "eq_depth": round(s.eq_depth, 3),
        })

    errs = np.asarray(errs)
    depth_errs = np.asarray(depth_errs)
    baseline = {
        "n": N_SELFCHECK,
        "seed": SELFCHECK_SEED,
        "median_km": float(np.median(errs)),
        "mean_km": float(errs.mean()),
        "p90_km": float(np.percentile(errs, 90)),
        "p99_km": float(np.percentile(errs, 99)),
        "median_depth_km": float(np.median(depth_errs)),
        "mean_depth_km": float(depth_errs.mean()),
        "distribution": "synthetic_cross_distribution",
        "note": "独立合成分布,震中中位约 50km 属正常;不可与训练/留出事件指标混用",
    }

    payload = {
        "schema_version": SAMPLE_SCHEMA_VERSION,
        "model": {
            "trained_at": m.get("trained_at", ""),
            "version": m.get("version", ""),
            "n_params": m.get("n_params", -1),
            "input_dim": m.get("input_dim", -1),
            "hidden_sizes": m.get("hidden_sizes", []),
        },
        "scales": {
            "out_dist_scale_km": config.OUT_DIST_SCALE,
            "depth_scale_km": config.DEPTH_SCALE,
            "km_per_deg_lat": _KM_PER_DEG_LAT,
            "km_per_deg_lon": _KM_PER_DEG_LON,
        },
        "tolerance": {
            "out_abs": OUT_ABS_TOL,
            "err_km": ERR_DELTA_TOL_KM,
        },
        "python_baseline": baseline,
        "samples": exported,
    }
    with open(config.SELFCHECK_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    print(f"已导出 {N_SELFCHECK} 条自检样本 -> {config.SELFCHECK_JSON}")
    print(
        f"[Python 基准] 震中: 中位={baseline['median_km']:.1f}km "
        f"均值={baseline['mean_km']:.1f}km P90={baseline['p90_km']:.1f}km "
        f"P99={baseline['p99_km']:.1f}km | 深度: 中位={baseline['median_depth_km']:.1f}km"
    )
    print(f"    判定容差: |Δout| <= {OUT_ABS_TOL:g}, |Δerr| <= {ERR_DELTA_TOL_KM:g} km(逐样本)")


if __name__ == "__main__":
    main()
