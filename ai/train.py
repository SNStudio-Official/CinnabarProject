"""训练入口:生成数据 -> 训练 MLP -> 评估 -> 导出权重 JSON。

用法:
    python3 train.py [--quick]        # --quick 用少量样本快速验证流程
    python3 train.py                  # 完整训练
    python3 train.py --catalog data/cenc_catalog.csv   # 真实目录 + 事件/区域级留出

评估口径(v0.1 修正):
- train:训练事件上的指标(同分布,事件可能重复,不可作为泛化指标);
- val:留出事件上的指标(同分布,事件与训练集互斥,主要泛化指标);
- val_regions:留出地理分块上的指标(跨区域分布,最接近上线表现);
- selfcheck(另见 export_selfcheck.py):独立合成分布,跨分布参考。
旧版 val 18.1km 因训练/验证抽到同一事件而偏乐观,不可对外承诺。
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

import config
from export import export_model
from features import build_features, build_target, decode_output, input_dim
from generator import (RealCatalogGenerator, generate_train_val, load_cenc_catalog,
                      split_catalog)
from model import MLP


def build_dataset(samples) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for s in samples:
        xs.append(build_features(s.arrivals))
        ys.append(build_target(s.eq_lat, s.eq_lon, s.eq_depth, s.arrivals))
    return np.asarray(xs, dtype=np.float32), np.asarray(ys, dtype=np.float32)


def eval_errors(model: MLP, samples, xs: np.ndarray, name: str = "val") -> dict:
    """评估定位误差(震中 km / 深度 km),含 P99。"""
    out = model.predict(xs)
    errs = []
    depth_errs = []
    for i, s in enumerate(samples):
        lon, lat, depth = decode_output(out[i], s.arrivals)
        # 震中误差(km)
        d_lat = lat - s.eq_lat
        d_lon = (lon - s.eq_lon) * np.cos(np.deg2rad(s.eq_lat))
        err_km = np.hypot(d_lat * 110.574, d_lon * 111.320)
        errs.append(err_km)
        depth_errs.append(abs(depth - s.eq_depth))
    errs = np.asarray(errs)
    depth_errs = np.asarray(depth_errs)
    print(f"[{name}] 震中误差: 均值={errs.mean():.1f}km 中位={np.median(errs):.1f}km "
          f"P90={np.percentile(errs, 90):.1f}km P99={np.percentile(errs, 99):.1f}km")
    print(f"[{name}] 深度误差: 均值={depth_errs.mean():.1f}km 中位={np.median(depth_errs):.1f}km")
    return {
        "name": name,
        "n": int(len(samples)),
        "mean_km": float(errs.mean()),
        "median_km": float(np.median(errs)),
        "p90_km": float(np.percentile(errs, 90)),
        "p99_km": float(np.percentile(errs, 99)),
        "mean_depth_km": float(depth_errs.mean()),
        "median_depth_km": float(np.median(depth_errs)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="训练震中预测 MLP 模型")
    parser.add_argument("--quick", action="store_true", help="快速验证(小数据、少轮次)")
    parser.add_argument("--catalog", type=str, default=None,
                        help="CENC 地震目录 CSV 路径,用真实震中/深度分布训练(默认用合成数据)")
    args = parser.parse_args()

    if args.quick:
        config.N_TRAIN = 20_000
        config.N_VAL = 4_000
        config.EPOCHS = 8

    print("==> 生成训练数据 ...")
    t0 = time.time()
    split_info = None
    region_samples = None
    if args.catalog:
        catalog = load_cenc_catalog(args.catalog)
        train_events, val_events, region_events, split_info = split_catalog(catalog)
        print(f"    载入真实地震事件 {len(catalog)} 条 -> {args.catalog}")
        print(f"    事件级切分: 训练事件 {split_info['events_train']} / 留出事件 {split_info['events_val']}"
              f" / 留出区域事件 {split_info['events_val_region']}"
              f" (分块 {split_info['region_cells_held_out']}/{split_info['region_cells_total']})")
        train_samples = RealCatalogGenerator(train_events, config.DATA_SEED).generate(config.N_TRAIN)
        val_samples = RealCatalogGenerator(val_events, config.DATA_SEED + 1).generate(config.N_VAL)
        region_samples = RealCatalogGenerator(region_events, config.DATA_SEED + 2).generate(config.N_VAL)
    else:
        train_samples, val_samples = generate_train_val()
    print(f"    训练 {len(train_samples)} 条, 验证 {len(val_samples)} 条, 用时 {time.time()-t0:.1f}s")

    print("==> 构建特征/标签 ...")
    x_train, y_train = build_dataset(train_samples)
    x_val, y_val = build_dataset(val_samples)
    x_region, _ = build_dataset(region_samples) if region_samples is not None else (None, None)
    print(f"    输入维度: {x_train.shape[1]} (3 * {config.MAX_STATIONS} 个台站)")

    print("==> 初始化 MLP 并训练 ...")
    model = MLP(input_dim=input_dim(), hidden_sizes=config.HIDDEN_SIZES, output_dim=3)
    n_params = sum(int(w.size) + int(b.size) for w, b in zip(model.W, model.b))
    print(f"    结构: {[input_dim()] + config.HIDDEN_SIZES + [3]}  参数量: {n_params}")

    history = model.train(
        x_train, y_train, x_val, y_val,
        epochs=config.EPOCHS, batch_size=config.BATCH_SIZE, lr=config.LEARNING_RATE,
        on_epoch=lambda e, l, vl: print(f"    epoch {e+1:2d}/{config.EPOCHS}  loss={l:.5f}  val_loss={vl:.5f}"),
    )

    print("==> 评估(三种口径)...")
    metrics = {
        "train": eval_errors(model, train_samples[: min(5000, len(train_samples))],
                             x_train[: min(5000, len(x_train))], "train"),
        "val": eval_errors(model, val_samples, x_val, "val_events"),
    }
    if region_samples is not None:
        metrics["val_regions"] = eval_errors(model, region_samples, x_region, "val_regions")

    notes = (
        "train=训练事件(同分布,事件可能重复,不是泛化指标);"
        "val=留出事件(同分布,事件与训练集互斥,主要泛化指标);"
        "val_regions=留出地理分块(跨区域分布,最接近上线表现)。"
        "旧口径(0.1 之前)只报告含事件级泄漏的 val=18.1km,以及跨分布的 selfcheck=49.8km;"
        "两者不可混用或对外承诺。"
    )
    print("==> 评估口径对照(v0.1 修正)")
    print(f"    训练集(同分布/事件可重复)  中位 {metrics['train']['median_km']:.1f}km"
          f"  P90 {metrics['train']['p90_km']:.1f}km")
    print(f"    留出事件(同分布)          中位 {metrics['val']['median_km']:.1f}km"
          f"  P90 {metrics['val']['p90_km']:.1f}km")
    if "val_regions" in metrics:
        print(f"    留出区域(跨分布)          中位 {metrics['val_regions']['median_km']:.1f}km"
              f"  P90 {metrics['val_regions']['p90_km']:.1f}km")
    print("    旧口径参照: val 18.1km(含事件级泄漏) / selfcheck 49.8km(跨分布)")

    print("==> 导出模型 ...")
    export_model(model, metrics=metrics, history=history, n_params=n_params,
                 split=split_info, notes=notes)
    print(f"    已导出到 {config.MODEL_JSON}")

    # 汇总写入结果
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "n_train": len(train_samples),
        "n_val": len(val_samples),
        "n_val_regions": 0 if region_samples is None else len(region_samples),
        "epochs": config.EPOCHS,
        "hidden_sizes": config.HIDDEN_SIZES,
        "max_stations": config.MAX_STATIONS,
        "input_dim": input_dim(),
        "n_params": n_params,
        "split": split_info,
        "notes": notes,
        "metrics": metrics,
        "history_tail": {"loss": history["loss"][-5:], "val_loss": history["val_loss"][-5:]},
    }
    with open(config.RESULTS_DIR / "training_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"    汇总已写入 {config.RESULTS_DIR / 'training_summary.json'}")
    print("完成!")


if __name__ == "__main__":
    main()
