"""从中国地震台网中心(CENC)公开"地震速报目录"爬取历史地震事件。

数据源: data.earthquake.cn 的"最新地震"报表(PAGEID=zxdzall),基于 Wabacus 报表框架。
接口: POST /datashare/report.shtml,参数放在请求体(form-urlencoded)中,关键参数
      WX_ISAJAXLOAD=true 让服务端返回纯数据片段(而非完整页面)。

字段(每行 8 列,第 2 列为隐藏列):
    序号 | (隐藏) | 发震时刻(UTC+8) | 经度(°) | 纬度(°) | 震源深度(千米) | 震级(M) | 震中位置

输出: ai/data/cenc_catalog.csv,列为 time,longitude,latitude,depth_km,magnitude,location。
"""
from __future__ import annotations

import concurrent.futures
import csv
import os
import re
import sys
import time
import urllib.request

PAGE_ID = "zxdzall"
REPORT_URL = "https://data.earthquake.cn/datashare/report.shtml"
OUTPUT_CSV = "data/cenc_catalog.csv"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": f"https://data.earthquake.cn/datashare/report.shtml?PAGEID={PAGE_ID}",
}


def httpPost(body: str, timeout: int = 30) -> str:
    req = urllib.request.Request(REPORT_URL, data=body.encode("utf-8"), headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def httpGet(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parsePageInfo(html: str) -> tuple[int, int]:
    """从 RESULTS_INFO 的 pageurl 中解析 (recordCount, pageCount)。"""
    m = re.search(r"catalog_PAGECOUNT=(\d+)&catalog_RECORDCOUNT=(\d+)", html)
    if m is None:
        return 0, 0
    return int(m.group(2)), int(m.group(1))


def buildBody(pageNo: int, recordCount: int, pageCount: int) -> str:
    # 该参数是 Wabacus 报表的数据过滤键,值末尾带分号,必须原样发送(不能整体 urlencode)。
    allDatasets = "catalog__default_default_default_key__default_default_default_key"
    params = [
        ("DISPLAY_TYPE", "1"),
        ("PAGEID", PAGE_ID),
        ("catalog_PAGENO", str(pageNo)),
        ("catalog_ALLDATASETS_RECORDCOUNT", f"{allDatasets}={recordCount};"),
        ("catalog_RECORDCOUNT", str(recordCount)),
        ("catalog_PAGECOUNT", str(pageCount)),
        ("WX_ISAJAXLOAD", "true"),
    ]
    return "&".join(f"{k}={v}" for k, v in params)


def parseRows(html: str) -> list[list[str]]:
    """解析数据表,返回每行的单元格文本(含隐藏列)。"""
    table = re.search(r'<table class="cls-data-table".*?</table>', html, re.S)
    if table is None:
        return []
    rows = re.findall(r"<tr[^>]*>.*?</tr>", table.group(0), re.S)
    parsed: list[list[str]] = []
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        texts = [re.sub(r"<[^>]+>", "", cell).strip() for cell in cells]
        parsed.append(texts)
    return parsed


def isDataRow(cells: list[str]) -> bool:
    """数据行有 8 列,且第 3 列(发震时刻)形如 2026-9-05 16:28:24。"""
    return len(cells) >= 8 and re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2} \d{2}:\d{2}:\d{2}", cells[2]) is not None


def fetchPage(pageNo: int, recordCount: int, pageCount: int, retries: int = 4) -> str:
    body = buildBody(pageNo, recordCount, pageCount)
    lastErr: Exception | None = None
    for attempt in range(retries):
        try:
            html = httpPost(body)
        except Exception as exc:  # noqa: BLE001
            lastErr = exc
            time.sleep(1.5 * (attempt + 1))
            continue
        # 服务端偶发返回空表("无数据"),重试即可
        if "无数据" in html and attempt < retries - 1:
            time.sleep(1.0 * (attempt + 1))
            continue
        return html
    raise RuntimeError(f"第 {pageNo} 页抓取失败: {lastErr}") from lastErr


def fetchAndParse(pageNo: int, recordCount: int, pageCount: int) -> list[tuple]:
    """抓取一页并解析为数据行,返回 [(time, lon, lat, depth, mag, location), ...]。"""
    rows: list[tuple] = []
    html = fetchPage(pageNo, recordCount, pageCount)
    for cells in parseRows(html):
        if not isDataRow(cells):
            continue
        try:
            eqTime = cells[2]
            longitude = float(cells[3])
            latitude = float(cells[4])
            depthKm = float(cells[5])
            magnitude = float(cells[6])
        except ValueError:
            # 深度等字段可能为 '-' 表示未知,跳过
            continue
        rows.append((eqTime, longitude, latitude, depthKm, magnitude, cells[7]))
    return rows


def main() -> None:
    print("==> 获取目录规模 ...")
    pageHtml = httpGet(f"https://data.earthquake.cn/datashare/report.shtml?PAGEID={PAGE_ID}")
    recordCount, pageCount = parsePageInfo(pageHtml)
    if pageCount <= 0:
        # 兜底:页面 span 里也携带分页信息
        m = re.search(r"catalog_RECORDCOUNT=(\d+)&catalog_PAGECOUNT=(\d+)", pageHtml)
        if m is not None:
            recordCount, pageCount = int(m.group(1)), int(m.group(2))
    print(f"    记录总数={recordCount} 页数={pageCount}")
    if pageCount <= 0:
        print("无法解析分页信息,请检查接口是否变化", file=sys.stderr)
        sys.exit(1)

    os.makedirs(os.path.dirname(OUTPUT_CSV) or ".", exist_ok=True)
    seen = set()
    total = 0
    fieldNames = ["time", "longitude", "latitude", "depth_km", "magnitude", "location"]
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(fieldNames)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                pool.submit(fetchAndParse, pageNo, recordCount, pageCount): pageNo
                for pageNo in range(1, pageCount + 1)
            }
            done = 0
            for future in concurrent.futures.as_completed(futures):
                for row in future.result():
                    key = row[:5]
                    if key in seen:
                        continue
                    seen.add(key)
                    writer.writerow(row)
                    total += 1
                done += 1
                if done % 50 == 0 or done == pageCount:
                    print(f"    进度 {done}/{pageCount} 页,已写入 {total} 条")
    print(f"完成!共写入 {total} 条 -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
