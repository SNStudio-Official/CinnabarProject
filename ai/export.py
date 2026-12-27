"""权重导出:把训练好的 MLP 与所有特征/缩放参数打包成 Java 可读的 JSON。

导出的 JSON 结构(括号内为当前模型的实际取值):
{
  "schema_version": 1,
  "model": {
    "name": "EpicenterPredictorMLP",
    "version": "1.0.0",
    "input_dim": 36,                 # 12 个台站 × 3 特征
    "hidden_sizes": [96, 96],
    "output_dim": 3,
    "activation": "relu",
    "n_params": 13155,
    "scales": {
      "dist_scale_km": 250.0,        # 距离特征缩放
      "time_scale_s": 60.0,          # 时间特征缩放
      "out_dist_scale_km": 250.0,    # 输出位置缩放
      "depth_scale_km": 700.0,       # 输出深度缩放
      "max_stations": 12,            # 使用的最早到时台站数
      "km_per_deg_lat": 110.574,
      "km_per_deg_lon": 111.320
    },
    "weights": [...], "biases": [...],
    "training": {
      "metrics": {                  # train=同分布(事件可重复) / val=留出事件 / val_regions=跨分布
        "train": {...}, "val": {...}, "val_regions": {...}
      },
      "split": {...},               # 事件/区域留出的切分信息
      "notes": "...",               # 口径说明(含旧口径 18.1/49.8km 的由来)
      "history": {...}
    }
  }
}

产物写入 config.MODEL_JSON(ai/model_weights/epicenter_model.json)。Java 端
(net.globalquake.ai.EpicenterAI)从 classpath 资源 ai/epicenter_model.json 读取,
所以导出后需复制到 bin/Cinnabar/ai/epicenter_model.json 才会被客户端加载。
Java 端按与 features.py 相同的顺序计算特征并逐层推理。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np

import config
from model import MLP


def export_model(model: MLP, metrics=None, history=None, n_params: int = 0,
                 split=None, notes: str = "") -> str:
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    data = {
        "schema_version": 1,
        "model": {
            "name": "EpicenterPredictorMLP",
            "version": "1.0.0",
            "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input_dim": model.input_dim,
            "hidden_sizes": model.hidden_sizes,
            "output_dim": model.output_dim,
            "activation": "relu",
            "n_params": n_params,
            "scales": {
                "dist_scale_km": config.DIST_SCALE,
                "time_scale_s": config.TIME_SCALE,
                "out_dist_scale_km": config.OUT_DIST_SCALE,
                "depth_scale_km": config.DEPTH_SCALE,
                "max_stations": config.MAX_STATIONS,
                "km_per_deg_lat": 110.574,
                "km_per_deg_lon": 111.320,
            },
            "weights": [w.tolist() for w in model.W],
            "biases": [b.tolist() for b in model.b],
            "training": {
                "metrics": metrics or {},
                "split": split or {},
                "notes": notes,
                "history": {k: v for k, v in (history or {}).items()},
            },
        },
    }
    with open(config.MODEL_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return str(config.MODEL_JSON)


if __name__ == "__main__":
    # 演示:加载已训练权重(如果有)并重新导出
    import os
    if config.MODEL_JSON.exists():
        with open(config.MODEL_JSON, "r", encoding="utf-8") as f:
            raw = json.load(f)
        print("模型已存在:", raw["model"]["name"], "版本", raw["model"]["version"])
    else:
        print("没有已训练模型,请先运行 train.py")
