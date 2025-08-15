# Tushare 文档页面字段提取器 - 遍历全部接口导航页
# 安装依赖：pip install requests beautifulsoup4

import csv
import time

import requests

from bs4 import BeautifulSoup

BASE_URL = "https://tushare.pro"
NAV_URL = f"{BASE_URL}/document/2"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def get_interface_links():
    resp = requests.get(NAV_URL, headers=HEADERS)
    soup = BeautifulSoup(resp.text, "html.parser")
    links = soup.select("a[href^='/document/2?doc_id=']")
    results = []
    for a in links:
        href = a["href"]
        doc_id = href.split("=")[-1]
        name = a.get_text(strip=True)
        results.append((doc_id, name))
    return results


def scrape_interface(doc_id, interface_name):
    url = f"{BASE_URL}/document/2?doc_id={doc_id}"
    resp = requests.get(url, headers=HEADERS)
    soup = BeautifulSoup(resp.text, "html.parser")

    # 分类
    category_tag = soup.select_one(".breadcrumb a:nth-of-type(3)")
    category = category_tag.get_text(strip=True) if category_tag else ""

    # 输出字段表格
    field_table = soup.find("table", string=lambda t: "字段" in t if t else False)
    tables = soup.find_all("table")
    target = None
    for t in tables:
        headers = [th.get_text(strip=True) for th in t.select("tr th")]
        if "名称" in headers and "类型" in headers and "描述" in headers:
            target = t
            break
    if not target:
        return []

    rows = []
    for tr in target.select("tr")[1:]:
        tds = tr.select("td")
        if len(tds) < 3:
            continue
        field_name = tds[0].get_text(strip=True)
        field_type = tds[1].get_text(strip=True)
        field_desc = tds[2].get_text(strip=True)
        is_default = ""
        if len(tds) >= 4:
            is_default = tds[3].get_text(strip=True)
        rows.append([interface_name, field_name, field_type, is_default, field_desc, category])
    return rows


def crawl_all_interfaces(output="tushare_doc_fields.csv"):
    all_links = get_interface_links()
    print(f"共检测到 {len(all_links)} 个接口文档，开始采集字段信息...")

    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["接口名", "字段名", "字段类型", "默认字段", "字段说明", "所属分类"])

        for doc_id, name in all_links:
            try:
                print(f"📄 采集接口 [{name}] ...")
                rows = scrape_interface(doc_id, name)
                writer.writerows(rows)
                time.sleep(0.8)
            except Exception as e:
                print(f"⚠️ 失败：{name} - {e}")
                continue

    print("✅ 字段提取完毕，输出为 tushare_doc_fields.csv")


if __name__ == "__main__":
    crawl_all_interfaces()
