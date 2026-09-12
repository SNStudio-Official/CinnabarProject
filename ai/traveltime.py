"""P 波走时模型(用于生成 AI 训练数据)。

采用平滑解析模型而非完整射线追踪,原因:
- 训练只要求"到时差 -> 震中"的映射关系是平滑、单调、可逆的;
- 解析模型无离散网格/分支选择带来的伪影(如零距离处走时不归零),
  生成数据既快又稳;
- 曲线标定到区域 P 波初至的典型特征(震中距增大 -> 深部高速路径占比
  增大 -> 表观速度增大;震源越深 -> 经过高速地幔更多 -> 走时略小)。

公式:
    t_shallow(Δ) = a·Δ + b·Δ²            (Δ 为震中距,单位度)
    t(Δ, h)      = t_shallow(Δ) − h·(c0 + c1·Δ)   (h 为震源深度,单位 km)

系数由浅源 P 波初至曲线拟合得到:
    Δ=1°→15s, Δ=5°→~74s, Δ=10°→~145s, Δ=20°→~278s, Δ=30°→~400s
在训练涉及的范围内(Δ<=30°, h<=200km)保持对 Δ 单调不减、对 h 单调不增。
"""
from __future__ import annotations

import numpy as np

from config import MAX_DEPTH_KM, MAX_DIST_DEG, TRAVEL_TABLE_NPY, TT_DEPTH_STEP, TT_DIST_STEP

# 浅源走时二次项系数
_A = 15.0575   # s / deg
_B = -0.0575   # s / deg^2
# 深度修正系数(秒每千米)
_C0 = 0.02
_C1 = 0.0035


def p_wave_travel_time(depth_km: float, dist_deg: float) -> float:
    """P 波走时(秒)。"""
    dist_deg = float(np.clip(dist_deg, 0.0, MAX_DIST_DEG))
    depth_km = float(np.clip(depth_km, 0.0, MAX_DEPTH_KM))
    t_shallow = _A * dist_deg + _B * dist_deg * dist_deg
    corr = depth_km * (_C0 + _C1 * dist_deg)
    return max(0.0, t_shallow - corr)


class TravelTimeTable:
    """走时查询接口:直接调用解析公式,无需网格/插值。"""

    def __init__(self) -> None:
        # 兼容旧的缓存文件引用(不再使用网格表,这里仅保留接口)
        self.depths: np.ndarray = np.arange(0.0, MAX_DEPTH_KM + TT_DEPTH_STEP, TT_DEPTH_STEP)
        self.dists: np.ndarray = np.arange(0.0, MAX_DIST_DEG + TT_DIST_STEP, TT_DIST_STEP)
        self.table: np.ndarray = np.zeros((self.depths.size, self.dists.size))
        for i, h in enumerate(self.depths):
            for j, d in enumerate(self.dists):
                self.table[i, j] = p_wave_travel_time(float(h), float(d))
        self._cache: dict[tuple[int, int], float] = {}

    def p_wave_travel_time(self, depth_km: float, dist_deg: float) -> float:
        return p_wave_travel_time(depth_km, dist_deg)


_TT_INSTANCE: TravelTimeTable | None = None


def get_table() -> TravelTimeTable:
    """全局单例,构建一次即可。"""
    global _TT_INSTANCE
    if _TT_INSTANCE is None:
        _TT_INSTANCE = TravelTimeTable()
    return _TT_INSTANCE


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """两点间大圆距离(km)。"""
    r1 = np.deg2rad(lat1)
    r2 = np.deg2rad(lat2)
    dr = np.deg2rad(lat2 - lat1)
    dlam = np.deg2rad(lon2 - lon1)
    a = np.sin(dr / 2) ** 2 + np.cos(r1) * np.cos(r2) * np.sin(dlam / 2) ** 2
    return 6371.0 * 2.0 * np.arcsin(np.sqrt(a))


def great_circle_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """两点间大圆距离(度)。"""
    return haversine_km(lat1, lon1, lat2, lon2) / 111.1949


if __name__ == "__main__":
    print("P 波走时样例(秒):")
    for d in [0.0, 1.0, 5.0, 10.0, 20.0, 30.0]:
        t0 = p_wave_travel_time(0.0, d)
        t200 = p_wave_travel_time(200.0, d)
        print(f"  Δ={d:5.1f}°: h=0km -> {t0:7.1f}s | h=200km -> {t200:7.1f}s")
