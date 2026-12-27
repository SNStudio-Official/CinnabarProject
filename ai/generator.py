"""合成地震与台站数据生成器。

为训练生成"模拟一次地震被若干台站记录到 P 波初至"的样本:
- 随机震源(震中在台站网内,深度 0~200km);
- 随机台站(数量 3~30,分布在台站网半径内);
- 每个台站的 P 波到时 = 走时(由 traveltime 模型给出) + 拾取噪声 + 离群误差;
- 输出:台站 (lat, lon, 到时秒) 列表 与 真实震源 (lat, lon, depth)。

由于模型输入只使用"相对首台的到时差"与"相对首台的位置",绝对发震时刻
(origin)会被消掉,因此这里统一取 origin=0,到时即相对时间(秒)。
"""
from __future__ import annotations

import csv
import math

import numpy as np

from config import (
    CENC_CATALOG_CSV,
    DATA_SEED,
    MAX_DEPTH_KM,
    N_STATIONS_MAX,
    N_STATIONS_MIN,
    N_TRAIN,
    N_VAL,
    OUTLIER_BIAS_S,
    OUTLIER_RATIO,
    PICK_NOISE_S,
    REGION_CELL_LAT_DEG,
    REGION_CELL_LON_DEG,
    STATION_NETWORK_RADIUS_KM,
    VAL_EVENT_RATIO,
    VAL_REGION_RATIO,
)
from traveltime import great_circle_deg, p_wave_travel_time

# 经纬度 -> km 换算
_KM_PER_DEG_LAT = 110.574
_KM_PER_DEG_LON = 111.320


class Sample:
    """一条训练样本。arrivals 为 (lat, lon, t_sec) 列表,t_sec 相对 origin=0。"""

    __slots__ = ("arrivals", "eq_lat", "eq_lon", "eq_depth")

    def __init__(self, arrivals: list[tuple[float, float, float]], eq_lat: float, eq_lon: float, eq_depth: float):
        self.arrivals = arrivals
        self.eq_lat = eq_lat
        self.eq_lon = eq_lon
        self.eq_depth = eq_depth


class DataGenerator:
    """可复现的合成数据生成器。"""

    def __init__(self, seed: int = DATA_SEED) -> None:
        self.rng = np.random.default_rng(seed)

    def generate_one(self) -> Sample:
        rng = self.rng
        # ---- 震中与台站网中心 ----
        # 避开高纬地区,避免经度变形过大
        center_lat = rng.uniform(-65.0, 65.0)
        center_lon = rng.uniform(-180.0, 180.0)
        cos_lat = math.cos(math.radians(center_lat))

        # 台站网半径(km)
        radius = STATION_NETWORK_RADIUS_KM

        # ---- 震源 ----
        eq_ang = rng.uniform(0.0, 360.0)
        eq_dist = rng.uniform(0.0, radius * 0.85)  # 震中偏向网内
        eq_lat = center_lat + eq_dist * math.cos(math.radians(eq_ang)) / _KM_PER_DEG_LAT
        eq_lon = center_lon + eq_dist * math.sin(math.radians(eq_ang)) / (_KM_PER_DEG_LON * max(cos_lat, 0.2))
        eq_depth = rng.uniform(0.0, MAX_DEPTH_KM)

        # ---- 台站 ----
        n_stations = int(rng.integers(N_STATIONS_MIN, N_STATIONS_MAX + 1))
        stations: list[tuple[float, float]] = []
        for _ in range(n_stations):
            ang = rng.uniform(0.0, 360.0)
            dist = rng.uniform(0.0, radius)
            lat = center_lat + dist * math.cos(math.radians(ang)) / _KM_PER_DEG_LAT
            lon = center_lon + dist * math.sin(math.radians(ang)) / (_KM_PER_DEG_LON * max(cos_lat, 0.2))
            stations.append((float(lat), float(lon)))

        # ---- 到时 ----
        arrivals: list[tuple[float, float, float]] = []
        for lat, lon in stations:
            dist_deg = great_circle_deg(eq_lat, eq_lon, lat, lon)
            t = p_wave_travel_time(eq_depth, dist_deg)  # 秒
            t += rng.uniform(-PICK_NOISE_S, PICK_NOISE_S)
            if rng.random() < OUTLIER_RATIO:
                # 离群拾取:错误触发或 P/S 混淆
                t += rng.uniform(-OUTLIER_BIAS_S, OUTLIER_BIAS_S)
            t = max(0.0, t)
            arrivals.append((lat, lon, t))

        return Sample(arrivals, eq_lat, eq_lon, eq_depth)

    def generate(self, n: int) -> list[Sample]:
        return [self.generate_one() for _ in range(n)]

    def generate_train_val(self) -> tuple[list[Sample], list[Sample]]:
        # 用不同子种子生成训练/验证集,避免重叠
        train_gen = DataGenerator(DATA_SEED)
        val_gen = DataGenerator(DATA_SEED + 1)
        return train_gen.generate(N_TRAIN), val_gen.generate(N_VAL)


def generate_train_val() -> tuple[list[Sample], list[Sample]]:
    """便捷入口:返回 (训练样本, 验证样本)。"""
    return DataGenerator().generate_train_val()


def load_cenc_catalog(path=CENC_CATALOG_CSV, min_depth: float = 0.0,
                      max_depth: float = MAX_DEPTH_KM) -> list[tuple[float, float, float]]:
    """从爬取的 CENC 地震目录 CSV 加载真实事件,返回 [(lat, lon, depth), ...]。

    仅保留深度落在 [min_depth, max_depth] 内的事件,保证其深度在模型输出范围内。
    """
    events: list[tuple[float, float, float]] = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            depth = float(row["depth_km"])
            if depth < min_depth or depth > max_depth:
                continue
            events.append((float(row["latitude"]), float(row["longitude"]), depth))
    return events


def region_cell(lat: float, lon: float) -> tuple[int, int]:
    """粗粒度地理分块编号(默认 30°×60°),用于"留出区域"跨分布评估。"""
    return (int((lat + 90.0) // REGION_CELL_LAT_DEG),
            int((lon + 180.0) // REGION_CELL_LON_DEG))


def split_catalog(catalog: list[tuple[float, float, float]],
                  event_val_ratio: float = VAL_EVENT_RATIO,
                  region_val_ratio: float = VAL_REGION_RATIO,
                  min_cell_events: int = 30,
                  seed: int = DATA_SEED) -> tuple[
                      list[tuple[float, float, float]],
                      list[tuple[float, float, float]],
                      list[tuple[float, float, float]],
                      dict]:
    """按事件/区域留出切分真实目录,避免同一事件同时出现在训练与验证集。

    返回 (train, val_events, val_regions, info):
    - val_events:随机留出的整事件(训练集中不再出现),用于"同分布、跨事件"评估;
    - val_regions:随机留出的若干地理分块内的其余事件,用于"跨区域分布"评估;
    - 同一事件只归属一个集合(事件留出优先)。

    区域块按事件数加权选取:只挑事件数 >= min_cell_events 且不超过总事件数 5% 的块,
    避免留出"只有几条事件"的稀疏块,也避免一次性砍掉某个高密度块造成训练集骤减。
    """
    if len(catalog) < 50:
        raise ValueError(f"真实地震目录过小({len(catalog)} 条),无法做事件级切分")
    rng = np.random.default_rng(seed + 7919)
    n = len(catalog)

    n_val_events = max(1, int(round(n * event_val_ratio)))
    order = rng.permutation(n)
    is_val_event = np.zeros(n, dtype=bool)
    is_val_event[order[:n_val_events]] = True

    # 区域留出:在"非事件留出"的事件上统计分块密度
    cell_counts: dict[tuple[int, int], int] = {}
    for i in order[n_val_events:]:
        cell = region_cell(catalog[i][0], catalog[i][1])
        cell_counts[cell] = cell_counts.get(cell, 0) + 1
    max_cell_events = max(200, int(round(n * 0.05)))
    eligible = [c for c, k in cell_counts.items() if min_cell_events <= k <= max_cell_events]
    rng.shuffle(eligible)
    target = int(round(n * region_val_ratio))
    region_cells: set[tuple[int, int]] = set()
    held = 0
    for cell in eligible:
        region_cells.add(cell)
        held += cell_counts[cell]
        if held >= target:
            break
    if held < target:
        raise ValueError("可用于留出的区域块不足,请调小 region_val_ratio")

    train: list[tuple[float, float, float]] = []
    val_events: list[tuple[float, float, float]] = []
    val_regions: list[tuple[float, float, float]] = []
    for i, ev in enumerate(catalog):
        if is_val_event[i]:
            val_events.append(ev)
        elif region_cell(ev[0], ev[1]) in region_cells:
            val_regions.append(ev)
        else:
            train.append(ev)

    if not train or not val_events or not val_regions:
        raise ValueError("切分后存在空集合,请调整 VAL_EVENT_RATIO / VAL_REGION_RATIO")

    info = {
        "strategy": "event_holdout+region_holdout",
        "events_total": n,
        "events_train": len(train),
        "events_val": len(val_events),
        "events_val_region": len(val_regions),
        "event_val_ratio": event_val_ratio,
        "region_val_ratio": region_val_ratio,
        "region_cells_total": len(cell_counts),
        "region_cells_held_out": len(region_cells),
        "seed": seed,
    }
    return train, val_events, val_regions, info


class RealCatalogGenerator:
    """用真实地震目录(震中 + 深度)做标签,台站到时仍由走时模型合成。

    与 DataGenerator 的区别仅在于:震源不再随机生成,而是从真实目录抽样,
    台站网以真实震中为中心随机铺开。这样模型能学习到真实地震的震中/深度分布。
    """

    def __init__(self, catalog: list[tuple[float, float, float]], seed: int = DATA_SEED) -> None:
        if len(catalog) == 0:
            raise ValueError("真实地震目录为空,请先运行 crawl_cenc.py 抓取数据")
        self.catalog = catalog
        self.rng = np.random.default_rng(seed)

    def generate_one(self) -> Sample:
        rng = self.rng
        idx = int(rng.integers(0, len(self.catalog)))
        eq_lat, eq_lon, eq_depth = self.catalog[idx]

        # 台站网以真实震中为中心
        center_lat, center_lon = eq_lat, eq_lon
        cos_lat = math.cos(math.radians(center_lat))

        n_stations = int(rng.integers(N_STATIONS_MIN, N_STATIONS_MAX + 1))
        stations: list[tuple[float, float]] = []
        for _ in range(n_stations):
            ang = rng.uniform(0.0, 360.0)
            dist = rng.uniform(0.0, STATION_NETWORK_RADIUS_KM)
            lat = center_lat + dist * math.cos(math.radians(ang)) / _KM_PER_DEG_LAT
            lon = center_lon + dist * math.sin(math.radians(ang)) / (_KM_PER_DEG_LON * max(cos_lat, 0.2))
            stations.append((float(lat), float(lon)))

        arrivals: list[tuple[float, float, float]] = []
        for lat, lon in stations:
            dist_deg = great_circle_deg(eq_lat, eq_lon, lat, lon)
            t = p_wave_travel_time(eq_depth, dist_deg)
            t += rng.uniform(-PICK_NOISE_S, PICK_NOISE_S)
            if rng.random() < OUTLIER_RATIO:
                t += rng.uniform(-OUTLIER_BIAS_S, OUTLIER_BIAS_S)
            t = max(0.0, t)
            arrivals.append((lat, lon, t))

        return Sample(arrivals, eq_lat, eq_lon, eq_depth)

    def generate(self, n: int) -> list[Sample]:
        return [self.generate_one() for _ in range(n)]

    def generate_train_val(self) -> tuple[list[Sample], list[Sample]]:
        train_gen = RealCatalogGenerator(self.catalog, DATA_SEED)
        val_gen = RealCatalogGenerator(self.catalog, DATA_SEED + 1)
        return train_gen.generate(N_TRAIN), val_gen.generate(N_VAL)
