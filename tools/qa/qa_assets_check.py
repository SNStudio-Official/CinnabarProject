#!/usr/bin/env python3
"""Cinnabar 资源一致性检查（汉化高风险区回归）。

静态校验：
  1. cities/geonames_cities.csv 与 country-capital-lat-long-population.csv 的
     分隔符、表头列名、列数、人口/坐标可解析性、国家名中文覆盖率；
  2. polygons / polygons_converted / faults 下 GeoJSON 是否可解析、是否为
     FeatureCollection、几何结构是否完整、抽样坐标是否在合法经纬度范围；
  3. fonts/*.ttf 内部 name 表家族名/字重是否与汉化预期一致，cmap 是否包含
     中文界面所需的字形（中/震/级）；
  4. travel_table.dat 是否为 Java 序列化的 TauPTravelTable（ak135）；
  5. ai/epicenter_model.json、ai/selfcheck_samples.json 的结构、维度、缩放
     参数是否与 ai/config.py、ai/features.py 一致；
  6. ai/model_weights 与 bin/Cinnabar/ai 两处部署副本是否一致。

用法：
    python3 tools/qa/qa_assets_check.py [--repo 仓库路径]

退出码：0 = 无失败项；1 = 存在失败项。
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qa_common import ROOT, Report  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
SELFCHECK_N = 1500

# 汉化后字体文件名沿用旧名，但内部 name 表必须为 Noto Sans CJK SC。
FONT_EXPECT: dict[str, tuple[str, str]] = {
    "DejaVuSans.ttf": ("Noto Sans CJK SC", "Regular"),
    "DejaVuSans-Bold.ttf": ("Noto Sans CJK SC", "Bold"),
}
CJK_PROBES = {0x4E2D: "中", 0x9707: "震", 0x7EA7: "级"}


# --------------------------------------------------------------------------- CSV
def _first(items: list[str], limit: int = 3) -> str:
    text = "；".join(items[:limit])
    return text + (f" …（共 {len(items)} 处）" if len(items) > limit else "")


def check_geonames(rep: Report, root: Path) -> None:
    rel = "bin/Cinnabar/cities/geonames_cities.csv"
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    bom = path.open("rb").read(3) == b"\xef\xbb\xbf"
    width_bad: list[str] = []
    pop_bad: list[str] = []
    coord_bad: list[str] = []
    name_empty = 0
    country_nonempty = country_cjk = country_empty = 0
    rows = 0
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=";")
            header = next(reader)
            required = ["名称", "人口", "坐标"]
            missing = [col for col in required if col not in header]
            if missing:
                rep.fail(
                    f"{rel} 表头",
                    "缺少程序按列名读取的列：" + "、".join(missing)
                    + "\n实际表头：" + " | ".join(header[:10]) + " …",
                )
                return
            duplicated = [col for col in required if header.count(col) > 1]
            if duplicated:
                rep.fail(f"{rel} 表头", "重复列名：" + "、".join(duplicated))
                return
            idx_name = header.index("名称")
            idx_pop = header.index("人口")
            idx_coord = header.index("坐标")
            idx_country = header.index("国家（中文）") if "国家（中文）" in header else None
            ncol = len(header)
            for line_no, row in enumerate(reader, start=2):
                rows += 1
                if len(row) != ncol:
                    width_bad.append(f"第 {line_no} 行 {len(row)} 列")
                    continue
                if not row[idx_name].strip():
                    name_empty += 1
                pop = row[idx_pop].strip()
                if pop:
                    try:
                        int(pop)
                    except ValueError:
                        pop_bad.append(f"第 {line_no} 行 '{pop}'")
                else:
                    pop_bad.append(f"第 {line_no} 行 空值")
                coord = row[idx_coord].strip()
                parts = [piece.strip() for piece in coord.split(",")]
                ok_coord = False
                if len(parts) == 2:
                    try:
                        lat, lon = float(parts[0]), float(parts[1])
                        ok_coord = -90 <= lat <= 90 and -180 <= lon <= 180
                    except ValueError:
                        ok_coord = False
                if not ok_coord:
                    coord_bad.append(f"第 {line_no} 行 '{coord}'")
                if idx_country is not None:
                    country = row[idx_country].strip()
                    if country:
                        country_nonempty += 1
                        if CJK.search(country):
                            country_cjk += 1
                    else:
                        country_empty += 1
    except UnicodeDecodeError as exc:
        rep.fail(rel, f"不是合法 UTF-8：{exc}（疑似被保存成 GBK/ANSI）")
        return
    except (csv.Error, StopIteration) as exc:
        rep.fail(rel, f"CSV 解析失败：{exc}")
        return

    issues: list[str] = []
    if width_bad:
        issues.append("列数不一致：" + _first(width_bad))
    if name_empty:
        issues.append(f"名称为空 {name_empty} 行")
    if pop_bad:
        issues.append("人口列不可解析为整数：" + _first(pop_bad))
    if coord_bad:
        issues.append("坐标列不是合法的 '纬度, 经度'：" + _first(coord_bad))
    ratio = country_cjk / country_nonempty if country_nonempty else 0.0
    if ratio < 0.95:
        issues.append(
            f"国家（中文）列中文覆盖仅 {ratio:.2%}，疑似汉化回退或编码错误"
        )
    if issues:
        rep.fail(f"{rel}（{rows:,} 行）", "\n".join(issues))
    else:
        rep.ok(
            f"{rel}（{rows:,} 行）",
            f"分隔符 ;，必需列 名称/人口/坐标 齐全；人口与坐标全部可解析；"
            f"国家（中文）覆盖 {ratio:.2%}"
            f"（空值 {country_empty} 行，非中文 {country_nonempty - country_cjk} 行）"
            + ("；UTF-8 含 BOM" if bom else "；UTF-8 无 BOM"),
        )


def check_capitals(rep: Report, root: Path) -> None:
    rel = "bin/Cinnabar/cities/country-capital-lat-long-population.csv"
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    expected = ["国家", "首都", "纬度", "经度", "人口", "首都类型"]
    bom = path.open("rb").read(3) == b"\xef\xbb\xbf"
    width_bad: list[str] = []
    value_bad: list[str] = []
    country_cjk = city_cjk = rows = 0
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=",")
            header = next(reader)
            if header != expected:
                rep.fail(
                    f"{rel} 表头",
                    "预期：" + " | ".join(expected)
                    + "\n实际：" + " | ".join(header),
                )
                return
            for line_no, row in enumerate(reader, start=2):
                if not row:
                    continue
                rows += 1
                if len(row) != len(expected):
                    width_bad.append(f"第 {line_no} 行 {len(row)} 列")
                    continue
                country, city, lat_s, lon_s, pop_s, kind = (c.strip() for c in row)
                if CJK.search(country):
                    country_cjk += 1
                if CJK.search(city):
                    city_cjk += 1
                try:
                    lat, lon = float(lat_s), float(lon_s)
                    ok = -90 <= lat <= 90 and -180 <= lon <= 180
                except ValueError:
                    ok = False
                if not ok:
                    value_bad.append(f"第 {line_no} 行 坐标 '{lat_s},{lon_s}'")
                try:
                    int(pop_s)
                except ValueError:
                    value_bad.append(f"第 {line_no} 行 人口 '{pop_s}'")
                if not country or not city or not kind:
                    value_bad.append(f"第 {line_no} 行 存在空字段")
    except UnicodeDecodeError as exc:
        rep.fail(rel, f"不是合法 UTF-8：{exc}（疑似被保存成 GBK/ANSI）")
        return
    except (csv.Error, StopIteration) as exc:
        rep.fail(rel, f"CSV 解析失败：{exc}")
        return

    issues: list[str] = []
    if width_bad:
        issues.append("列数不一致：" + _first(width_bad))
    if value_bad:
        issues.append("字段异常：" + _first(value_bad))
    c_ratio = country_cjk / rows if rows else 0.0
    city_ratio = city_cjk / rows if rows else 0.0
    if c_ratio < 0.95 or city_ratio < 0.95:
        issues.append(
            f"中文覆盖不足（国家 {c_ratio:.2%}，首都 {city_ratio:.2%}），疑似汉化回退"
        )
    if issues:
        rep.fail(f"{rel}（{rows} 行）", "\n".join(issues))
    else:
        rep.ok(
            f"{rel}（{rows} 行）",
            "表头与程序按列索引解析的 6 列一致；坐标/人口全部合法；"
            f"国家与首都中文覆盖 {c_ratio:.0%}/{city_ratio:.0%}"
            + ("；UTF-8 含 BOM" if bom else ""),
        )


# --------------------------------------------------------------------------- GeoJSON
def _sample_points(coords: list, limit: int) -> list[list]:
    """从嵌套坐标数组中取前 limit 个点（不遍历整个大文件）。"""
    points: list[list] = []

    def walk(node: object) -> None:
        if len(points) >= limit:
            return
        if (
            isinstance(node, list)
            and node
            and isinstance(node[0], (int, float))
        ):
            points.append(node)  # type: ignore[arg-type]
            return
        if isinstance(node, list):
            for child in node:
                walk(child)
                if len(points) >= limit:
                    break

    walk(coords)
    return points


def check_geojson(
    rep: Report,
    root: Path,
    rel: str,
    allowed_types: set[str],
    sample_limit: int = 400,
) -> None:
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        rep.fail(
            rel,
            f"JSON 解析失败：第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}",
        )
        return
    except UnicodeDecodeError as exc:
        rep.fail(rel, f"不是合法 UTF-8：{exc}")
        return

    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        rep.fail(rel, f"顶层不是 FeatureCollection（type={data.get('type') if isinstance(data, dict) else type(data).__name__}）")
        return
    features = data.get("features")
    if not isinstance(features, list) or not features:
        rep.fail(rel, "features 为空或不是数组")
        return

    bad_geom: list[str] = []
    bad_points: list[str] = []
    type_counts: dict[str, int] = {}
    sampled = 0
    for i, feature in enumerate(features):
        geom = feature.get("geometry") if isinstance(feature, dict) else None
        if not isinstance(geom, dict):
            bad_geom.append(f"#{i} 无 geometry")
            continue
        gtype = geom.get("type")
        if not isinstance(gtype, str):
            bad_geom.append(f"#{i} 几何类型非字符串 {gtype!r}")
            continue
        type_counts[gtype] = type_counts.get(gtype, 0) + 1
        if gtype not in allowed_types:
            bad_geom.append(f"#{i} 类型 {gtype}")
            continue
        coords = geom.get("coordinates")
        if not isinstance(coords, list) or not coords:
            bad_geom.append(f"#{i} 无 coordinates")
            continue
        if sampled < sample_limit:
            for point in _sample_points(coords, sample_limit - sampled):
                sampled += 1
                if (
                    len(point) < 2
                    or not all(isinstance(v, (int, float)) for v in point[:2])
                    or not all(math.isfinite(v) for v in point[:2])
                ):
                    bad_points.append(f"#{i} 坐标非数字 {point[:3]}")
                    continue
                lon, lat = float(point[0]), float(point[1])
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    bad_points.append(f"#{i} 经纬度越界 ({lon}, {lat})")

    shape = " / ".join(f"{k} {v}" for k, v in sorted(type_counts.items()))
    issues: list[str] = []
    if bad_geom:
        issues.append("几何结构异常：" + _first(bad_geom))
    if bad_points:
        issues.append("坐标数值异常：" + _first(bad_points))
    if issues:
        rep.fail(rel, "\n".join(issues))
    else:
        rep.ok(
            rel,
            f"FeatureCollection {len(features):,} 要素（{shape}）；"
            f"结构完整，抽样 {sampled} 个坐标均在合法经纬度范围内",
        )


# --------------------------------------------------------------------------- 字体
def _sfnt_offset(data: bytes) -> int:
    if data[:4] == b"ttcf":
        return int.from_bytes(data[12:16], "big")
    return 0


def _sfnt_tables(data: bytes) -> dict[str, tuple[int, int]]:
    off = _sfnt_offset(data)
    if len(data) < off + 12:
        raise ValueError("文件过短，不是合法 SFNT/TTF")
    if data[off : off + 4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError(f"未知 SFNT 签名 {data[off:off + 4]!r}")
    count = int.from_bytes(data[off + 4 : off + 6], "big")
    tables: dict[str, tuple[int, int]] = {}
    for i in range(count):
        p = off + 12 + 16 * i
        if p + 16 > len(data):
            raise ValueError("表目录越界")
        tag = data[p : p + 4].decode("latin1")
        start = int.from_bytes(data[p + 8 : p + 12], "big")
        length = int.from_bytes(data[p + 12 : p + 16], "big")
        tables[tag] = (start, length)
    return tables


def _font_names(data: bytes, tables: dict[str, tuple[int, int]]) -> dict[int, set[str]]:
    if "name" not in tables:
        raise ValueError("缺少 name 表")
    start, _ = tables["name"]
    count = int.from_bytes(data[start + 2 : start + 4], "big")
    string_off = int.from_bytes(data[start + 4 : start + 6], "big")
    names: dict[int, set[str]] = {}
    for i in range(count):
        p = start + 6 + 12 * i
        if p + 12 > len(data):
            raise ValueError("name 记录越界")
        platform = int.from_bytes(data[p : p + 2], "big")
        name_id = int.from_bytes(data[p + 6 : p + 8], "big")
        length = int.from_bytes(data[p + 8 : p + 10], "big")
        offset = int.from_bytes(data[p + 10 : p + 12], "big")
        raw = data[
            start + string_off + offset : start + string_off + offset + length
        ]
        try:
            text = raw.decode("utf-16-be") if platform in (0, 3) else raw.decode("latin1")
        except UnicodeDecodeError:
            text = raw.decode("utf-16-be", "replace") if platform in (0, 3) else raw.decode("latin1", "replace")
        names.setdefault(name_id, set()).add(text)
    return names


def _font_has_glyph(data: bytes, tables: dict[str, tuple[int, int]], cp: int) -> bool | None:
    if "cmap" not in tables:
        return None
    start, _ = tables["cmap"]
    count = int.from_bytes(data[start + 2 : start + 4], "big")
    chosen: tuple[int, int] | None = None
    for i in range(count):
        p = start + 4 + 8 * i
        platform = int.from_bytes(data[p : p + 2], "big")
        encoding = int.from_bytes(data[p + 2 : p + 4], "big")
        sub = start + int.from_bytes(data[p + 4 : p + 8], "big")
        fmt = int.from_bytes(data[sub : sub + 2], "big")
        if fmt == 12 and (platform, encoding) in ((3, 10), (0, 4), (0, 6)):
            chosen = (sub, fmt)
            break
        if fmt == 4 and chosen is None and (platform, encoding) in ((3, 1), (0, 3)):
            chosen = (sub, fmt)
    if chosen is None:
        return None
    sub, fmt = chosen
    if fmt == 4:
        seg_x2 = int.from_bytes(data[sub + 6 : sub + 8], "big")
        seg = seg_x2 // 2
        end_base = sub + 14
        start_base = end_base + seg_x2 + 2
        delta_base = start_base + seg_x2
        range_base = delta_base + seg_x2
        for i in range(seg):
            end = int.from_bytes(data[end_base + 2 * i : end_base + 2 * i + 2], "big")
            if cp > end:
                continue
            begin = int.from_bytes(data[start_base + 2 * i : start_base + 2 * i + 2], "big")
            if cp < begin:
                return False
            delta = int.from_bytes(data[delta_base + 2 * i : delta_base + 2 * i + 2], "big")
            range_off = int.from_bytes(data[range_base + 2 * i : range_base + 2 * i + 2], "big")
            if range_off == 0:
                return ((cp + delta) & 0xFFFF) != 0
            pos = range_base + 2 * i + range_off + 2 * (cp - begin)
            if pos + 2 > len(data):
                return False
            glyph = int.from_bytes(data[pos : pos + 2], "big")
            return glyph != 0 and ((glyph + delta) & 0xFFFF) != 0
        return False
    # format 12
    groups = int.from_bytes(data[sub + 12 : sub + 16], "big")
    for i in range(groups):
        p = sub + 16 + 12 * i
        g_start = int.from_bytes(data[p : p + 4], "big")
        g_end = int.from_bytes(data[p + 4 : p + 8], "big")
        g_glyph = int.from_bytes(data[p + 8 : p + 12], "big")
        if g_start <= cp <= g_end:
            return g_glyph + (cp - g_start) != 0
        if cp < g_start:
            return False
    return False


def check_font(rep: Report, root: Path, rel: str, family: str, style: str) -> None:
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    data = path.read_bytes()
    try:
        tables = _sfnt_tables(data)
        names = _font_names(data, tables)
    except (ValueError, IndexError) as exc:
        rep.fail(rel, f"字体结构异常：{exc}")
        return

    families = sorted(names.get(1, set()))
    styles = sorted(names.get(2, set()))
    issues: list[str] = []
    if family not in families:
        issues.append(
            f"内部家族名 {families} ≠ 期望 {family}"
            "（汉化字体被替换回不含中文的字体时，界面中文会显示为方块）"
        )
    if style not in styles:
        issues.append(f"内部字重 {styles} ≠ 期望 {style}")
    if "cmap" not in tables:
        issues.append("缺少 cmap 表")
    else:
        missing = [
            ch
            for cp, ch in CJK_PROBES.items()
            if _font_has_glyph(data, tables, cp) is not True
        ]
        if missing:
            issues.append("cmap 缺少中文字形：" + "、".join(missing))

    if issues:
        rep.fail(rel, "\n".join(issues))
    else:
        note = ""
        if path.stem.startswith("DejaVu") and family != "DejaVu Sans":
            note = "；文件名沿用旧名（README 已说明），以内部 name 表为准"
        rep.ok(
            rel,
            f"家族 {family} / {style}；含 中/震/级 字形；"
            f"{'CFF' if 'CFF ' in tables else 'TrueType'} 轮廓{note}",
        )


# --------------------------------------------------------------------------- 走时表
def check_travel_table(rep: Report, root: Path) -> None:
    rel = "bin/Cinnabar/travel_table/travel_table.dat"
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    head = path.open("rb").read(4096)
    issues: list[str] = []
    if not head.startswith(b"\xac\xed\x00\x05"):
        issues.append(
            "文件头不是 Java 序列化魔数 AC ED 00 05（可能被解压/替换损坏）"
        )
    if b"net.globalquake.core.geo.taup.TauPTravelTable" not in head:
        issues.append("未找到 TauPTravelTable 类描述符")
    if b"ak135" not in head:
        issues.append("未找到 ak135 速度模型名")
    if issues:
        rep.fail(rel, "\n".join(issues))
    else:
        rep.ok(
            rel,
            "Java 序列化的 TauPTravelTable，速度模型 ak135，"
            f"{path.stat().st_size / 1024 / 1024:.1f}MB",
        )


# --------------------------------------------------------------------------- AI 资产
def _load_ai_config(root: Path):
    path = root / "ai/config.py"
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_cinnabar_ai_config", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module
    except Exception:  # noqa: BLE001 - config 不可导入时降级为固定期望值
        return None


def _features_const(root: Path, name: str) -> float | None:
    path = root / "ai/features.py"
    if not path.is_file():
        return None
    match = re.search(
        rf"^{name}\s*=\s*([0-9.]+)", path.read_text(encoding="utf-8"), re.MULTILINE
    )
    return float(match.group(1)) if match else None


def _all_finite(value: object) -> bool:
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_all_finite(item) for item in value)
    return False


def _expected_scales(config) -> dict[str, float]:
    if config is None:
        return {
            "dist_scale_km": 250.0,
            "time_scale_s": 60.0,
            "out_dist_scale_km": 250.0,
            "depth_scale_km": 700.0,
            "max_stations": 12,
            "km_per_deg_lat": 110.574,
            "km_per_deg_lon": 111.32,
        }
    return {
        "dist_scale_km": float(config.DIST_SCALE),
        "time_scale_s": float(config.TIME_SCALE),
        "out_dist_scale_km": float(config.OUT_DIST_SCALE),
        "depth_scale_km": float(config.DEPTH_SCALE),
        "max_stations": int(config.MAX_STATIONS),
        "km_per_deg_lat": float(config.KM_PER_DEG_LAT),
        "km_per_deg_lon": 111.32,
    }


def check_model(rep: Report, root: Path, config) -> None:
    rel = "bin/Cinnabar/ai/epicenter_model.json"
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        rep.fail(rel, f"JSON 解析失败：{exc}")
        return
    if payload.get("schema_version") != 1:
        rep.fail(rel, f"schema_version={payload.get('schema_version')}，预期 1")
        return
    model = payload.get("model")
    if not isinstance(model, dict):
        rep.fail(rel, "缺少 model 对象")
        return

    issues: list[str] = []
    hidden = model.get("hidden_sizes")
    dims: list[int] = []
    if (
        isinstance(model.get("input_dim"), int)
        and isinstance(model.get("output_dim"), int)
        and isinstance(hidden, list)
        and all(isinstance(d, int) and d > 0 for d in hidden)
    ):
        dims = [model["input_dim"], *hidden, model["output_dim"]]
        if not all(d > 0 for d in dims):
            issues.append(f"网络维度非法：{dims}")
            dims = []
    else:
        issues.append(
            f"网络维度非法：input_dim={model.get('input_dim')}，"
            f"hidden_sizes={hidden}，output_dim={model.get('output_dim')}"
        )
    params: int | None = None
    weights = model.get("weights")
    biases = model.get("biases")
    if not isinstance(weights, list) or not isinstance(biases, list):
        issues.append("缺少 weights/biases 数组")
    elif dims:
        if len(weights) != len(dims) - 1 or len(biases) != len(dims) - 1:
            issues.append(
                f"层数不匹配：权重 {len(weights)} 层，偏置 {len(biases)} 层，"
                f"维度 {dims} 需要 {len(dims) - 1} 层"
            )
        else:
            params = 0
            for layer, (fan_in, fan_out) in enumerate(zip(dims, dims[1:])):
                matrix = weights[layer]
                if (
                    not isinstance(matrix, list)
                    or len(matrix) != fan_in
                    or any(not isinstance(row, list) or len(row) != fan_out for row in matrix)
                ):
                    issues.append(f"第 {layer} 层权重形状不是 {fan_in}×{fan_out}")
                if not isinstance(biases[layer], list) or len(biases[layer]) != fan_out:
                    issues.append(f"第 {layer} 层偏置长度不是 {fan_out}")
                params += fan_in * fan_out + fan_out
            declared = model.get("n_params")
            if declared not in (None, params):
                issues.append(f"n_params={declared}，按形状计算应为 {params}")
            if not _all_finite(weights) or not _all_finite(biases):
                issues.append("权重/偏置中存在 NaN 或 Inf")
    if model.get("activation") != "relu":
        issues.append(f"activation={model.get('activation')}，预期 relu")

    expected = _expected_scales(config)
    scales = model.get("scales")
    if not isinstance(scales, dict):
        issues.append("缺少 model.scales")
    else:
        for key, want in expected.items():
            got = scales.get(key)
            if got is None:
                issues.append(f"scales.{key} 缺失")
            elif abs(float(got) - want) > 1e-9:
                issues.append(f"scales.{key}={got}，与 Python 侧 {want} 不一致")

    if config is None:
        issues.append("无法导入 ai/config.py，缩放参数按内置默认值比对")
    km_lon = _features_const(root, "_KM_PER_DEG_LON")
    if km_lon is None or abs(km_lon - 111.32) > 1e-9:
        issues.append(f"ai/features.py 的 _KM_PER_DEG_LON={km_lon}，预期 111.320")

    if issues:
        rep.fail(rel, "\n".join(issues))
    else:
        declared = model.get("n_params")
        rep.ok(
            rel,
            f"{'→'.join(str(d) for d in dims)}，"
            f"{len(weights)} 层权重/偏置形状正确，"
            f"n_params={declared if declared is not None else params:,}；"
            f"缩放参数与 ai/config.py、ai/features.py 一致；权重均为有限浮点",
        )


def check_selfcheck_samples(rep: Report, root: Path, config) -> dict | None:
    rel = "bin/Cinnabar/ai/selfcheck_samples.json"
    path = root / rel
    if not path.is_file():
        rep.fail(rel, "文件缺失")
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        rep.fail(rel, f"JSON 解析失败：{exc}")
        return None
    issues: list[str] = []
    if payload.get("schema_version") != 1:
        issues.append(f"schema_version={payload.get('schema_version')}，预期 1")
    samples = payload.get("samples")
    baseline = payload.get("python_baseline")
    if not isinstance(samples, list) or not isinstance(baseline, dict):
        rep.fail(rel, "缺少 samples 或 python_baseline")
        return None
    n = baseline.get("n")
    if n != SELFCHECK_N or len(samples) != SELFCHECK_N:
        issues.append(
            f"样本数 baseline.n={n}，实际 {len(samples)}，预期 {SELFCHECK_N}"
        )
    expected_seed = int(config.DATA_SEED) + 2 if config is not None else 20260833
    if baseline.get("seed") != expected_seed:
        issues.append(f"seed={baseline.get('seed')}，预期 DATA_SEED+2={expected_seed}")

    bad_x: list[str] = []
    bad_coord: list[str] = []
    antimeridian = 0
    max_depth = float(config.MAX_DEPTH_KM) if config is not None else 200.0
    for i, sample in enumerate(samples):
        x = sample.get("x")
        if not isinstance(x, list) or len(x) != 36 or not _all_finite(x):
            bad_x.append(f"#{i}")
        try:
            lat, lon = float(sample["eq_lat"]), float(sample["eq_lon"])
            rlat, rlon = float(sample["ref_lat"]), float(sample["ref_lon"])
            depth = float(sample["eq_depth"])
            # 合成数据未对 180° 子午线做回卷，经度允许略微超出 ±180（±20° 内容忍）。
            if abs(lon) > 180 or abs(rlon) > 180:
                antimeridian += 1
            ok = (
                -90 <= lat <= 90
                and -90 <= rlat <= 90
                and abs(lon) <= 200
                and abs(rlon) <= 200
                and 0 <= depth <= max_depth + 1
            )
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            bad_coord.append(f"#{i}")
    if bad_x:
        issues.append("x 向量缺失/非 36 维/含 NaN：" + _first(bad_x))
    if bad_coord:
        issues.append("样本经纬度或深度越界：" + _first(bad_coord))

    for key in ("median_km", "mean_km", "p90_km", "median_depth_km"):
        if not isinstance(baseline.get(key), (int, float)):
            issues.append(f"python_baseline.{key} 缺失或非数值")
    if all(isinstance(baseline.get(k), (int, float)) for k in ("median_km", "p90_km")):
        if not (0 <= baseline["median_km"] <= baseline["p90_km"]):
            issues.append("基准误差排序异常：median_km 应为非负且不大于 p90_km")

    expected = _expected_scales(config)
    scales = payload.get("scales")
    if not isinstance(scales, dict):
        issues.append("缺少 scales")
    else:
        for key in ("out_dist_scale_km", "depth_scale_km", "km_per_deg_lat", "km_per_deg_lon"):
            got = scales.get(key)
            if got is None or abs(float(got) - expected[key]) > 1e-9:
                issues.append(f"scales.{key}={got}，与模型/Python 侧 {expected[key]} 不一致")

    if issues:
        rep.fail(rel, "\n".join(issues))
        return baseline
    rep.ok(
        rel,
        f"{len(samples):,} 条样本，x 维度 36，seed={baseline.get('seed')}；"
        f"Python 基准：中位 {baseline['median_km']:.2f}km / 均值 {baseline['mean_km']:.2f}km / "
        f"P90 {baseline['p90_km']:.2f}km / 深度中位 {baseline['median_depth_km']:.2f}km"
        + (
            f"；{antimeridian} 条经度略超 180°（合成数据未回卷，已知特性）"
            if antimeridian
            else ""
        ),
    )
    return baseline


def check_deploy_copy(rep: Report, root: Path) -> None:
    from qa_common import sha256_file  # 局部导入避免顶部依赖过多

    names = ["epicenter_model.json", "selfcheck_samples.json"]
    issues: list[str] = []
    details: list[str] = []
    for name in names:
        train = root / "ai/model_weights" / name
        deployed = root / "bin/Cinnabar/ai" / name
        if not train.is_file() or not deployed.is_file():
            issues.append(f"{name} 缺少副本（{train if not train.is_file() else deployed}）")
            continue
        a, b = sha256_file(train), sha256_file(deployed)
        if a != b:
            issues.append(
                f"{name} 不一致：训练产物 {a[:12]}… / 部署副本 {b[:12]}…"
                "（客户端会使用 bin 下的旧副本）"
            )
        else:
            details.append(f"{name} {a[:12]}…")
    if issues:
        rep.fail("AI 部署副本一致性", "\n".join(issues))
    else:
        rep.ok("AI 部署副本一致性", "ai/model_weights 与 bin/Cinnabar/ai 完全相同：" + "，".join(details))


def check_version_properties(rep: Report, root: Path) -> None:
    rel = "bin/Cinnabar/version.properties"
    path = root / rel
    if not path.is_file():
        rep.warn(rel, "文件缺失（若程序某处读取版本号会失败）")
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    if "@project.version@" in text:
        rep.warn(
            rel,
            "版本号仍是未替换的 Maven 占位符 @project.version@。\n"
            "当前未发现 class 引用该文件，风险低；发布前建议确认界面版本号来源。",
        )
    else:
        rep.ok(rel, text.strip().replace("\n", "；"))


# --------------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description="Cinnabar 资源一致性检查")
    parser.add_argument("--repo", default=str(ROOT), help="仓库根目录")
    args = parser.parse_args()
    root = Path(args.repo).resolve()
    if not (root / "bin/Cinnabar").is_dir():
        print(f"错误：{root} 不像 Cinnabar 仓库根目录（缺少 bin/Cinnabar）。")
        return 2

    rep = Report("Cinnabar 资源一致性检查")
    print(f"仓库：{root}")
    config = _load_ai_config(root)

    rep.section("CSV 表头与内容（cities）")
    check_geonames(rep, root)
    check_capitals(rep, root)

    rep.section("GeoJSON 可解析性与几何结构")
    for name in ("countriesMD.json", "countriesHD.json", "countriesUHD.json"):
        check_geojson(rep, root, f"bin/Cinnabar/polygons/{name}", {"Polygon", "MultiPolygon"})
    for name in (
        "hawaii-countries.geojson",
        "AK-02-alaska-counties.geojson",
        "italy_provinces.geojson",
        "jp-prefectures.geojson",
        "new-zealand-districts.geojson",
        "us-albers.geojson",
    ):
        check_geojson(
            rep,
            root,
            f"bin/Cinnabar/polygons_converted/{name}",
            {"Polygon", "MultiPolygon"},
        )
    check_geojson(
        rep,
        root,
        "bin/Cinnabar/faults/gem_active_faults_harmonized.geojson",
        {"LineString", "MultiLineString"},
        sample_limit=2000,
    )

    rep.section("字体内部家族名与中文字形")
    for name, (family, style) in FONT_EXPECT.items():
        check_font(rep, root, f"bin/Cinnabar/fonts/{name}", family, style)

    rep.section("走时表与 AI 资产")
    check_travel_table(rep, root)
    check_model(rep, root, config)
    check_selfcheck_samples(rep, root, config)
    check_version_properties(rep, root)

    rep.section("部署副本一致性")
    check_deploy_copy(rep, root)

    return rep.finish()


if __name__ == "__main__":
    raise SystemExit(main())
