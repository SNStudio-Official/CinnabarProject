"""训练入口:生成数据 -> 训练 MLP -> 评估 -> 导出权重 JSON。

用法:
    python3 train.py [--quick]        # --quick 用少量样本快速验证流程
    python3 train.py                  # 完整训练
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

import config
from export import export_model
from features import build_features, build_target, decode_output, input_dim
from generator import RealCatalogGenerator, generate_train_val, load_cenc_catalog
from model import MLP


def build_dataset(samples) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for s in samples:
        xs.append(build_features(s.arrivals))
        ys.append(build_target(s.eq_lat, s.eq_lon, s.eq_depth, s.arrivals))
    return np.asarray(xs, dtype=np.float32), np.asarray(ys, dtype=np.float32)


def eval_errors(model: MLP, samples, xs: np.ndarray, name: str = "val") -> dict:
    """评估定位误差(震中 km / 深度 km)。"""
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
          f"P90={np.percentile(errs, 90):.1f}km")
    print(f"[{name}] 深度误差: 均值={depth_errs.mean():.1f}km 中位={np.median(depth_errs):.1f}km")
    return {
        "name": name,
        "mean_km": float(errs.mean()),
        "median_km": float(np.median(errs)),
        "p90_km": float(np.percentile(errs, 90)),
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
    if args.catalog:
        catalog = load_cenc_catalog(args.catalog)
        print(f"    载入真实地震事件 {len(catalog)} 条 -> {args.catalog}")
        train_samples, val_samples = RealCatalogGenerator(catalog).generate_train_val()
    else:
        train_samples, val_samples = generate_train_val()
    print(f"    训练 {len(train_samples)} 条, 验证 {len(val_samples)} 条, 用时 {time.time()-t0:.1f}s")

    print("==> 构建特征/标签 ...")
    x_train, y_train = build_dataset(train_samples)
    x_val, y_val = build_dataset(val_samples)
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

    print("==> 评估 ...")
    metrics = {
        "train": eval_errors(model, train_samples[: min(5000, len(train_samples))],
                             x_train[: min(5000, len(x_train))], "train"),
        "val": eval_errors(model, val_samples, x_val, "val"),
    }

    print("==> 导出模型 ...")
    export_model(model, metrics=metrics, history=history, n_params=n_params)
    print(f"    已导出到 {config.MODEL_JSON}")

    # 汇总写入结果
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "n_train": len(train_samples),
        "n_val": len(val_samples),
        "epochs": config.EPOCHS,
        "hidden_sizes": config.HIDDEN_SIZES,
        "max_stations": config.MAX_STATIONS,
        "input_dim": input_dim(),
        "n_params": n_params,
        "metrics": metrics,
        "history_tail": {"loss": history["loss"][-5:], "val_loss": history["val_loss"][-5:]},
    }
    with open(config.RESULTS_DIR / "training_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"    汇总已写入 {config.RESULTS_DIR / 'training_summary.json'}")
    print("完成!")


if __name__ == "__main__":
    main()
