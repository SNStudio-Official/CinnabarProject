"""导出逐层金标准向量:Python 与 Java 前向的逐层数值比对基准。

与 selfcheck_samples 的区别:
- selfcheck 比的是"端到端误差"(归一化输出 → km),只看统计量容易掩盖局部错误;
- 本文件导出 6 条固定输入及 Python 每一层的激活值,Java 端逐层逐元素比对,
  容差为相对/绝对混合(|Δ| <= atol + rtol*|python|),可定位到具体层。

产物写入 config.GOLDEN_JSON(ai/model_weights/golden_vectors.json),
需复制到 bin/Cinnabar/ai/golden_vectors.json 供 Java 端(classpath 资源)自检。
"""
from __future__ import annotations

import json

import numpy as np

import config
from features import build_features
from generator import DataGenerator
from model import MLP, load_weights

N_VECTORS = 6
GOLDEN_SEED = config.DATA_SEED + 3
GOLDEN_SCHEMA_VERSION = 1
# 与 Java SelfCheck 一致的容差(double 与 float32 前向的差异应远小于此)
RTOL = 1e-5
ATOL = 1e-6


def main() -> None:
    with open(config.MODEL_JSON, "r", encoding="utf-8") as f:
        raw = json.load(f)
    m = raw["model"]
    model = MLP(input_dim=m["input_dim"], hidden_sizes=m["hidden_sizes"], output_dim=m["output_dim"])
    load_weights(model, {"weights": m["weights"], "biases": m["biases"]})

    samples = DataGenerator(GOLDEN_SEED).generate(N_VECTORS)
    vectors = []
    for s in samples:
        x = build_features(s.arrivals)
        acts = model.forward(x)  # [输入, 隐藏层..., 输出]
        vectors.append({
            "x": [float(v) for v in x],
            "layers": [[float(v) for v in a] for a in acts],
        })

    payload = {
        "schema_version": GOLDEN_SCHEMA_VERSION,
        "model": {
            "trained_at": m.get("trained_at", ""),
            "version": m.get("version", ""),
            "n_params": m.get("n_params", -1),
            "input_dim": m.get("input_dim", -1),
            "hidden_sizes": m.get("hidden_sizes", []),
            "output_dim": m.get("output_dim", -1),
        },
        "tolerance": {"rtol": RTOL, "atol": ATOL},
        "vectors": vectors,
    }
    with open(config.GOLDEN_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    shapes = [len(a) for a in model.forward(build_features(samples[0].arrivals))]
    peak = max(abs(v) for vec in vectors for layer in vec["layers"] for v in layer)
    print(f"已导出 {N_VECTORS} 条逐层金标准 -> {config.GOLDEN_JSON}")
    print(f"    每层维度: {shapes}  最大激活绝对值: {peak:.3f}")
    print(f"    判定容差: rtol={RTOL:g}, atol={ATOL:g}")


if __name__ == "__main__":
    main()
