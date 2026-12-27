"""导出 Java 端自检样本集。

用独立种子(DATA_SEED+2)生成一批不与训练/验证重叠的样本,导出:
  - 已归一化的网络输入 x(36 维),Java 直接喂给 MLP,无需重算特征;
  - 解码所需的参考台站经纬度(ref = 最早到时台站);
  - 真实震源 (eq_lat, eq_lon, eq_depth);
  - Python 端用已训练模型跑出的误差基准(median/mean/p90),供 Java 对比。

Java 端按 export.py/features.py/train.py 完全相同的公式反归一化并计算 km 误差,
结果应与这里的 Python 基准几乎一致(浮点误差 <1km),以此证明 Java 推理正确。

产物写入 config.MODEL_DIR(ai/model_weights/selfcheck_samples.json),需复制到
bin/Cinnabar/ai/selfcheck_samples.json 供 Java 端(classpath 资源)自检。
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
_KM_PER_DEG_LAT = 110.574
_KM_PER_DEG_LON = 111.320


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

    xs = np.asarray([build_features(s.arrivals) for s in samples], dtype=np.float32)
    out = model.predict(xs)

    exported = []
    errs = []
    depth_errs = []
    for i, s in enumerate(samples):
        arr = sorted(s.arrivals, key=lambda a: a[2])
        ref_lat, ref_lon, _ = arr[0]
        lon, lat, depth = decode_output(out[i], s.arrivals)
        e = _err_km(lat, lon, s.eq_lat, s.eq_lon)
        errs.append(e)
        depth_errs.append(abs(depth - s.eq_depth))
        exported.append({
            "x": [round(float(v), 6) for v in xs[i]],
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
        "median_depth_km": float(np.median(depth_errs)),
        "mean_depth_km": float(depth_errs.mean()),
    }

    payload = {
        "schema_version": 1,
        "scales": {
            "out_dist_scale_km": config.OUT_DIST_SCALE,
            "depth_scale_km": config.DEPTH_SCALE,
            "km_per_deg_lat": _KM_PER_DEG_LAT,
            "km_per_deg_lon": _KM_PER_DEG_LON,
        },
        "python_baseline": baseline,
        "samples": exported,
    }
    out_path = config.MODEL_DIR / "selfcheck_samples.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    print(f"已导出 {N_SELFCHECK} 条自检样本 -> {out_path}")
    print(
        f"[Python 基准] 震中: 中位={baseline['median_km']:.1f}km "
        f"均值={baseline['mean_km']:.1f}km P90={baseline['p90_km']:.1f}km | "
        f"深度: 中位={baseline['median_depth_km']:.1f}km"
    )


if __name__ == "__main__":
    main()
