import json
import os
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup

# 台灣時間
TW_TZ = timezone(timedelta(hours=8))
DATA_FILE = "data.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}

# 第一批先放結構相對穩定的來源，之後可隨時擴充
SOURCES = [
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "Release Notes (zh-TW)",
        "url": "https://learn.microsoft.com/zh-tw/copilot/improve/release-notes",
        "selector": "h2, h3"
    },
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "Cowork What's New (zh-TW)",
        "url": "https://learn.microsoft.com/zh-tw/microsoft-365/copilot/cowork/whats-new",
        "selector": "h2, h3"
    },
    {
        "vendor": "Google (Gemini)",
        "source": "AI Studio Changelog",
        "url": "https://aistudio.google.com/docs/changelog.md",
        "type": "markdown"
    },
    {
        "vendor": "Google (Gemini)",
        "source": "Gemini Blog",
        "url": "https://blog.google/products-and-platforms/products/gemini/",
        "selector": "h2, h3"
    },
    {
        "vendor": "Anthropic (Claude)",
        "source": "API Release Notes",
        "url": "https://platform.claude.com/docs/en/release-notes/overview",
        "selector": "h2, h3"
    }
]

def load_existing():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"updated_at": "", "items": []}

def scrape_source(cfg):
    resp = requests.get(cfg["url"], headers=HEADERS, timeout=15)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    results = []
    seen = set()

    # 如果是 Markdown 格式，直接抓 ## 開頭的標題
    if cfg.get("type") == "markdown":
        for line in resp.text.splitlines():
            if line.startswith("## "):
                title = line.replace("## ", "").split("{#")[0].strip()
                if title and title not in seen:
                    seen.add(title)
                    results.append({
                        "vendor": cfg["vendor"],
                        "source": cfg["source"],
                        "title": title,
                        "url": cfg["url"].replace(".md", ""),
                        "fetched_at": datetime.now(TW_TZ).strftime("%Y-%m-%d")
                    })
                    if len(results) >= 15:
                        break
        return results

    soup = BeautifulSoup(resp.content, "html.parser")
    results = []
    seen = set()
    # 先抓頁面中的標題作為最新動態清單，取前 8 筆
    for tag in soup.select(cfg["selector"]):
        title = " ".join(tag.get_text().split())
        if len(title) < 6 or len(title) > 120 or title in seen:
            continue
        seen.add(title)
        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "title": title,
            "url": cfg["url"],
            "fetched_at": datetime.now(TW_TZ).strftime("%Y-%m-%d")
        })
        if len(results) >= 8:
            break
    return results

def main():
    old_data = load_existing()
    old_items = old_data.get("items", [])
    new_items = []

    for cfg in SOURCES:
        try:
            items = scrape_source(cfg)
            if items:
                print(f"[OK] {cfg['vendor']} - {cfg['source']}: 抓到 {len(items)} 筆")
                new_items.extend(items)
            else:
                raise ValueError("未解析到任何標題")
        except Exception as e:
            print(f"[WARN] {cfg['vendor']} - {cfg['source']} 失敗: {e}，保留舊資料")
            fallback = [x for x in old_items if x.get("source") == cfg["source"]]
            new_items.extend(fallback)

    output = {
        "updated_at": datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M"),
        "items": new_items
    }
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()