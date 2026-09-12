"""特征工程:把"台站集合 + P 波到时"转成固定长度的神经网络输入/输出。

输入(固定 MAX_STATIONS 个台站,按到时排序,不足补零):
  - 以"最早到时台站"为参考(ref);
  - 每个台站 3 个特征:东向偏移 x(km)、北向偏移 y(km)、相对到时差 dt(秒);
  - 全部除以对应缩放系数归一化。

输出(相对参考台站的震源):
  - 东向偏移 ex(km)、北向偏移 ey(km)、深度 depth(km),同样做归一化。

Java 端推理必须与这里的变换、缩放完全一致(见 export.py 导出的 JSON)。
"""
from __future__ import annotations

import math

import numpy as np

from config import (
    DEPTH_SCALE,
    DIST_SCALE,
    MAX_STATIONS,
    OUT_DIST_SCALE,
    TIME_SCALE,
)

_KM_PER_DEG_LAT = 110.574
_KM_PER_DEG_LON = 111.320


def build_features(arrivals: list[tuple[float, float, float]]) -> np.ndarray:
    """arrivals: (lat, lon, t_sec) 列表(任意顺序)。返回长度 3*MAX_STATIONS 的向量。"""
    # 按到时排序
    arr = sorted(arrivals, key=lambda a: a[2])
    ref_lat, ref_lon, ref_t = arr[0]
    cos_lat = math.cos(math.radians(ref_lat))

    feats: list[float] = []
    for i in range(MAX_STATIONS):
        if i < len(arr):
            lat, lon, t = arr[i]
            x = (lon - ref_lon) * cos_lat * _KM_PER_DEG_LON  # 东向,km
            y = (lat - ref_lat) * _KM_PER_DEG_LAT            # 北向,km
            dt = t - ref_t                                   # 秒
            feats.extend([x / DIST_SCALE, y / DIST_SCALE, dt / TIME_SCALE])
        else:
            feats.extend([0.0, 0.0, 0.0])
    return np.asarray(feats, dtype=np.float32)


def build_target(eq_lat: float, eq_lon: float, eq_depth: float,
                 arrivals: list[tuple[float, float, float]]) -> np.ndarray:
    """把真实震源转成网络输出(相对参考台站,归一化)。"""
    arr = sorted(arrivals, key=lambda a: a[2])
    ref_lat, ref_lon, _ = arr[0]
    cos_lat = math.cos(math.radians(ref_lat))
    ex = (eq_lon - ref_lon) * cos_lat * _KM_PER_DEG_LON  # km
    ey = (eq_lat - ref_lat) * _KM_PER_DEG_LAT            # km
    return np.asarray([ex / OUT_DIST_SCALE, ey / OUT_DIST_SCALE, eq_depth / DEPTH_SCALE], dtype=np.float32)


def decode_output(out: np.ndarray, arrivals: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """把网络输出还原为 (经度, 纬度, 深度)。out: [ex, ey, depth](归一化)。"""
    arr = sorted(arrivals, key=lambda a: a[2])
    ref_lat, ref_lon, _ = arr[0]
    cos_lat = math.cos(math.radians(ref_lat))
    ex = float(out[0]) * OUT_DIST_SCALE
    ey = float(out[1]) * OUT_DIST_SCALE
    depth = float(out[2]) * DEPTH_SCALE
    lon = ref_lon + ex / (_KM_PER_DEG_LON * cos_lat)
    lat = ref_lat + ey / _KM_PER_DEG_LAT
    return lon, lat, depth


def input_dim() -> int:
    return 3 * MAX_STATIONS
