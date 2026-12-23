import hashlib
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TW_TZ = timezone(timedelta(hours=8))
DATA_FILE = "data.json"
MAX_GROUPS_PER_SOURCE = 25
MAX_HIGHLIGHTS_PER_GROUP = 8
MAX_HIGHLIGHT_LEN = 360

# Gemini API 設定（透過環境變數控制，免改程式碼）
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "").strip()  # 選填：minimal / low / medium / high
AI_BATCH_SIZE = max(1, int(os.getenv("AI_BATCH_SIZE", "5")))
MAX_AI_ITEMS_PER_RUN = max(1, int(os.getenv("MAX_AI_ITEMS", "25")))
AI_SLEEP_SECONDS = float(os.getenv("AI_SLEEP_SECONDS", "2.0"))

ALLOWED_TAGS = [
    "模型發布",
    "價格變動",
    "開發者/API",
    "管理員/合規",
    "功能更新",
    "注意/停用",
    "教學彙整",
]
ALLOWED_PRIORITIES = ("high", "medium", "low")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}

SOURCES = [
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "Release Notes (zh-TW)",
        "url": "https://learn.microsoft.com/zh-tw/copilot/improve/release-notes",
        "mode": "changelog_html",
        "lang": "zh-TW",
    },
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "Cowork What's New (zh-TW)",
        "url": "https://learn.microsoft.com/zh-tw/microsoft-365/copilot/cowork/whats-new",
        "mode": "changelog_html",
        "lang": "zh-TW",
    },
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "M365 Roadmap (Copilot)",
        "url": "https://www.microsoft.com/releasecommunications/api/v1/m365",
        "mode": "m365_roadmap",
        "lang": "en",
    },
    {
        "vendor": "Microsoft 365 Copilot",
        "source": "Copilot Blog (Tech Community)",
        "url": "https://techcommunity.microsoft.com/t5/s/gxcuf89792/rss/board?board.id=microsoft-copilot-blog",
        "mode": "rss",
        "lang": "en",
    },
    {
        "vendor": "OpenAI",
        "source": "Release Notes (zh-TW)",
        "url": "https://openai.com/zh-Hant/products/release-notes/",
        "mode": "openai_rn",
        "lang": "zh-TW",
    },
    {
        "vendor": "OpenAI",
        "source": "ChatGPT Release Notes",
        "url": "https://help.openai.com/en/articles/6825453-chatgpt-release-notes",
        "mode": "changelog_html",
        "lang": "en",
    },
    {
        "vendor": "Google (Gemini)",
        "source": "Gemini App Release Notes (zh-TW)",
        "url": "https://gemini.google/release-notes/",
        "mode": "changelog_html",
        "lang": "zh-TW",
    },
    {
        "vendor": "Google (Gemini)",
        "source": "AI Studio Changelog",
        "url": "https://aistudio.google.com/docs/changelog.md",
        "mode": "changelog_md",
        "lang": "en",
    },
    {
        "vendor": "Google (Gemini)",
        "source": "Gemini Blog",
        "url": "https://blog.google/products-and-platforms/products/gemini/rss/",
        "mode": "rss",
        "lang": "en",
    },
    {
        "vendor": "Anthropic (Claude)",
        "source": "API Release Notes",
        "url": "https://platform.claude.com/docs/en/release-notes/overview",
        "mode": "changelog_html",
        "lang": "en",
    },
    {
        "vendor": "Anthropic (Claude)",
        "source": "Announcements",
        "url": "https://www.anthropic.com/news/announcements",
        "mode": "anthropic_news",
        "lang": "en",
    },
]

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

SKIP_HEADINGS = (
    "意見反應", "回饋", "相關內容", "其他資源", "後續步驟", "本頁內容", "相關文章",
    "related content", "feedback", "next steps", "in this article", "on this page",
    "additional resources", "see also", "table of contents",
    "submit and view feedback", "was this page helpful", "本頁面是否有幫助",
)

# 過濾 RSS 常見的封面圖 alt 描述文字
IMG_CAPTION_RE = re.compile(
    r"(?:^(?:an?\s+)?(?:hero|animated|static|abstract)\s+(?:image|banner|graphic|illustration)\b"
    r"|\b(?:hero image|animated\b.*\bbanner|banner cycling|illustration of|photo of|"
    r"graphic depicting|screenshot of|image (?:showing|depicting|that reads))\b)",
    re.IGNORECASE,
)

BATCH_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "results": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "zh_title": {"type": "STRING"},
                    "zh_highlights": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "tags": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "priority": {
                        "type": "STRING",
                        "enum": ["high", "medium", "low"],
                    },
                },
                "required": ["id", "zh_title", "zh_highlights", "tags", "priority"],
            },
        }
    },
    "required": ["results"],
}


def normalize_text(text):
    return " ".join((text or "").split())


def clean_spacing(text):
    text = normalize_text(text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+([,.;:!?%])", r"\1", text)
    text = re.sub(r"\s+([，。；：！？、）」』])", r"\1", text)
    text = re.sub(r"([（「『])\s+", r"\1", text)
    return text.strip()


def clean_heading(text):
    text = clean_spacing(text)
    text = re.sub(r"[\s¶#]+$", "", text)
    text = re.sub(r"\s*(Permalink|Copy link|複製連結)$", "", text, flags=re.IGNORECASE)
    return text.strip()


def is_skip_heading(text):
    low = text.lower().strip()
    return any(k in low for k in SKIP_HEADINGS)


def truncate_text(text, limit=MAX_HIGHLIGHT_LEN):
    text = clean_spacing(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sentence_end = max(cut.rfind(". "), cut.rfind("。"), cut.rfind("；"))
    if sentence_end >= limit * 0.55:
        return cut[: sentence_end + 1].strip()
    last_space = cut.rfind(" ")
    if last_space >= limit * 0.7:
        return cut[:last_space].rstrip(" ,;:-") + "…"
    return cut.rstrip() + "…"


def extract_date(text):
    if not text:
        return None

    m = re.search(r"(20\d{2})\s*年\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*日)?", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), m.group(3)
        if 1 <= mo <= 12:
            if d and 1 <= int(d) <= 31:
                return f"{y:04d}-{mo:02d}-{int(d):02d}"
            return f"{y:04d}-{mo:02d}"

    m = re.search(r"\b(20\d{2})[-/.](0?[1-9]|1[0-2])(?:[-/.](0?[1-9]|[12]\d|3[01]))?\b", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), m.group(3)
        if d:
            return f"{y:04d}-{mo:02d}-{int(d):02d}"
        return f"{y:04d}-{mo:02d}"

    m = re.search(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?:(\d{1,2}),?\s+)?(20\d{2})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        mo = MONTH_MAP[m.group(1)[:3].lower()]
        d, y = m.group(2), int(m.group(3))
        if d and 1 <= int(d) <= 31:
            return f"{y:04d}-{mo:02d}-{int(d):02d}"
        return f"{y:04d}-{mo:02d}"

    m = re.search(
        r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,?\s+(20\d{2})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        d, mo, y = int(m.group(1)), MONTH_MAP[m.group(2)[:3].lower()], int(m.group(3))
        if 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    return None


def get_anchor(tag):
    if tag.get("id"):
        return tag["id"].strip()
    a = tag.find("a", attrs={"id": True}) or tag.find("a", attrs={"name": True})
    if a:
        return (a.get("id") or a.get("name") or "").strip()
    return ""


def clean_markdown_inline(line):
    line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
    line = re.sub(r"[`*_]{1,2}", "", line)
    return clean_spacing(line)


def make_key(item):
    return "|".join([
        item.get("vendor", ""),
        item.get("source", ""),
        item.get("release_date", ""),
        item.get("category", ""),
        item.get("title", ""),
    ])


def make_id(item):
    return hashlib.md5(make_key(item).encode("utf-8")).hexdigest()[:12]


def parse_changelog_html(html_text, cfg, fetched_at):
    soup = BeautifulSoup(html_text, "html.parser")
    container = soup.find("main") or soup.find("article") or soup.body
    if not container:
        return []

    base_url = cfg["url"].split("#")[0]
    groups = []
    current_date = None
    date_anchor = ""
    current_cat = ""
    current_anchor = ""
    sub_heading = ""
    skip_section = False
    active_group = None

    def get_or_create_group():
        nonlocal active_group
        if not current_date:
            return None
        category = current_cat or "一般更新"
        if (
            active_group
            and active_group["release_date"] == current_date
            and active_group["category"] == category
        ):
            return active_group
        anchor_str = f"#{current_anchor}" if current_anchor else ""
        active_group = {
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": current_date,
            "category": category,
            "title": "",
            "highlights": [],
            "url": base_url + anchor_str,
            "fetched_at": fetched_at,
        }
        groups.append(active_group)
        return active_group

    def add_highlight(raw_text):
        line = clean_spacing(raw_text)
        if len(line) < 8 or is_skip_heading(line):
            return
        if sub_heading and not line.startswith(sub_heading):
            line = f"{sub_heading}：{line}"
        line = truncate_text(line)
        grp = get_or_create_group()
        if not grp:
            return
        if line not in grp["highlights"] and len(grp["highlights"]) < MAX_HIGHLIGHTS_PER_GROUP:
            grp["highlights"].append(line)

    for tag in container.find_all(["h2", "h3", "h4", "ul", "ol", "p", "table"]):
        if tag.find_parent(["nav", "aside", "footer", "header"]):
            continue
        if tag.find_parent(attrs={"role": re.compile(r"navigation|complementary", re.I)}):
            continue

        if tag.name in ("h2", "h3"):
            text = clean_heading(tag.get_text())
            if not text:
                continue
            if is_skip_heading(text):
                skip_section = True
                active_group = None
                continue

            anchor = get_anchor(tag)
            dt = extract_date(text) if len(text) <= 60 else None

            if tag.name == "h2":
                if dt:
                    skip_section = False
                    current_date = dt
                    date_anchor = anchor
                    current_cat = ""
                    current_anchor = anchor
                    sub_heading = ""
                    active_group = None
                elif current_date and not skip_section:
                    current_cat = text
                    current_anchor = anchor or date_anchor
                    sub_heading = ""
                    active_group = None
            else:
                if dt and (current_date is None or len(dt) == 10 or len(current_date) < 7):
                    skip_section = False
                    current_date = dt
                    date_anchor = anchor
                    current_cat = ""
                    current_anchor = anchor
                    sub_heading = ""
                    active_group = None
                elif current_date and not skip_section:
                    current_cat = text
                    current_anchor = anchor or date_anchor
                    sub_heading = ""
                    active_group = None

        elif tag.name == "h4":
            if current_date and not skip_section:
                text = clean_heading(tag.get_text())
                if text and not is_skip_heading(text):
                    sub_heading = truncate_text(text, 40)

        elif tag.name in ("ul", "ol"):
            if current_date and not skip_section and not tag.find_parent(["ul", "ol", "table"]):
                for li in tag.find_all("li", recursive=False):
                    add_highlight(li.get_text(" ", strip=True))

        elif tag.name == "p":
            if current_date and not skip_section and not tag.find_parent(["ul", "ol", "table"]):
                text = clean_spacing(tag.get_text(" ", strip=True))
                if len(text) >= 12 and not text.endswith((":", "：")):
                    add_highlight(text)

        elif tag.name == "table":
            if current_date and not skip_section and not tag.find_parent("table"):
                for tr in tag.find_all("tr"):
                    tds = tr.find_all("td", recursive=False)
                    if len(tds) < 2:
                        continue
                    cells = [clean_spacing(c.get_text(" ", strip=True)) for c in tds]
                    line = " ｜ ".join([c for c in cells if c][:3])
                    if len(line) >= 10:
                        add_highlight(line)

    valid = [g for g in groups if g["highlights"]]
    return valid[:MAX_GROUPS_PER_SOURCE]


def parse_changelog_md(md_text, cfg, fetched_at):
    base_url = cfg["url"].replace(".md", "").split("#")[0]
    groups = []
    current_date = None
    current_cat = ""
    current_anchor = ""
    active_group = None
    in_code_block = False

    def get_or_create_group():
        nonlocal active_group
        if not current_date:
            return None
        category = current_cat or "Changelog"
        if (
            active_group
            and active_group["release_date"] == current_date
            and active_group["category"] == category
        ):
            return active_group
        anchor_str = f"#{current_anchor}" if current_anchor else ""
        active_group = {
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": current_date,
            "category": category,
            "title": "",
            "highlights": [],
            "url": base_url + anchor_str,
            "fetched_at": fetched_at,
        }
        groups.append(active_group)
        return active_group

    def add_highlight(raw_text):
        cleaned = clean_markdown_inline(raw_text)
        if len(cleaned) < 8:
            return
        cleaned = truncate_text(cleaned)
        grp = get_or_create_group()
        if not grp:
            return
        if cleaned not in grp["highlights"] and len(grp["highlights"]) < MAX_HIGHLIGHTS_PER_GROUP:
            grp["highlights"].append(cleaned)

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not line or line.startswith(("<!--", "|---", "---")):
            continue

        m_h = re.match(r"^(#{2,3})\s+(.*?)(?:\s*\{#([^}]+)\})?$", line)
        if m_h:
            level = m_h.group(1)
            text = clean_markdown_inline(m_h.group(2))
            anchor = m_h.group(3) or ""
            dt = extract_date(text) if len(text) <= 60 else None
            if level == "##" and dt:
                current_date = dt
                current_cat = ""
                current_anchor = anchor
                active_group = None
            elif level == "###" and dt and current_date is None:
                current_date = dt
                current_cat = ""
                current_anchor = anchor
                active_group = None
            elif current_date and not is_skip_heading(text):
                current_cat = text
                if anchor:
                    current_anchor = anchor
                active_group = None
            continue

        if not current_date:
            continue

        m_li = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", line)
        if m_li:
            add_highlight(m_li.group(1))
        elif not line.startswith(("#", "|", "<")):
            add_highlight(line)

    valid = [g for g in groups if g["highlights"]]
    return valid[:MAX_GROUPS_PER_SOURCE]


def extract_clean_rss_summary(desc_raw, title):
    if not desc_raw:
        return ""
    frag = BeautifulSoup(desc_raw, "html.parser")
    for bad in frag.find_all(["figure", "figcaption", "picture", "img", "script", "style"]):
        bad.decompose()
    plain = clean_spacing(frag.get_text(" ", strip=True))
    if len(plain) < 12 or plain == clean_spacing(title) or IMG_CAPTION_RE.search(plain):
        return ""
    return truncate_text(plain)


def parse_rss(xml_text, cfg, fetched_at):
    root = ET.fromstring(xml_text.lstrip("\ufeff \r\n\t"))

    def child_text(parent, *names):
        for child in parent:
            tag = child.tag.split("}", 1)[-1]
            if tag in names and child.text and child.text.strip():
                return child.text.strip()
        return ""

    def child_link(parent):
        fallback = ""
        for child in parent:
            if child.tag.split("}", 1)[-1] != "link":
                continue
            href = (child.attrib.get("href") or "").strip()
            rel = (child.attrib.get("rel") or "alternate").strip().lower()
            if href:
                if rel == "alternate":
                    return href
                if not fallback and rel not in ("self", "enclosure"):
                    fallback = href
            elif child.text and child.text.strip():
                return child.text.strip()
        return fallback

    def parse_pub_date(raw):
        if not raw:
            return ""
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(TW_TZ).strftime("%Y-%m-%d")
        except Exception:
            pass
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(TW_TZ).strftime("%Y-%m-%d")
        except Exception:
            return extract_date(raw) or ""

    entries = [el for el in root.iter() if el.tag.split("}", 1)[-1] in ("item", "entry")]
    results = []
    seen_urls = set()

    for entry in entries:
        title = clean_spacing(child_text(entry, "title"))
        link = child_link(entry)
        if not title or not link or link in seen_urls:
            continue

        date_str = parse_pub_date(child_text(entry, "pubDate", "published", "updated", "date"))
        summary = ""
        for tag_name in ("description", "summary", "encoded", "content"):
            cleaned = extract_clean_rss_summary(child_text(entry, tag_name), title)
            if cleaned:
                summary = cleaned
                break

        seen_urls.add(link)
        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": date_str,
            "category": "文章快訊",
            "title": title,
            "highlights": [summary] if summary else [],
            "url": link,
            "fetched_at": fetched_at,
        })
        if len(results) >= 15:
            break

    return results


def parse_blog_listing(html_text, cfg, fetched_at):
    soup = BeautifulSoup(html_text, "html.parser")
    container = soup.find("main") or soup.body
    if not container:
        return []

    base_url = cfg["url"].split("#")[0].rstrip("/")
    results = []
    seen_urls = set()
    seen_titles = set()

    for card in container.find_all("article"):
        a = card.find("a", href=True)
        if not a:
            continue
        full_url = urljoin(cfg["url"], a["href"]).split("#")[0]
        if not full_url.startswith("http") or full_url.rstrip("/") == base_url:
            continue
        h = card.find(["h2", "h3", "h4"])
        title = clean_heading(h.get_text(" ", strip=True) if h else a.get_text(" ", strip=True))
        if len(title) < 8 or len(title) > 160:
            continue
        if full_url in seen_urls or title in seen_titles:
            continue

        time_tag = card.find("time")
        date_str = extract_date(time_tag.get("datetime", "") or time_tag.get_text()) if time_tag else None
        if not date_str:
            date_str = extract_date(card.get_text(" ", strip=True)[:200])

        summary = ""
        for p in card.find_all("p"):
            txt = clean_spacing(p.get_text(" ", strip=True))
            if len(txt) >= 15 and txt != title:
                summary = truncate_text(txt)
                break

        seen_urls.add(full_url)
        seen_titles.add(title)
        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": date_str or "",
            "category": "文章快訊",
            "title": title,
            "highlights": [summary] if summary else [],
            "url": full_url,
            "fetched_at": fetched_at,
        })
        if len(results) >= 15:
            break

    return results


def sanitize_existing_item(item, rss_sources):
    """清除舊資料裡的標點多餘空白與 RSS 封面圖 alt 雜訊。"""
    highlights = item.get("highlights")
    if isinstance(highlights, list):
        is_rss = (item.get("vendor"), item.get("source")) in rss_sources
        cleaned = []
        for line in highlights:
            s = clean_spacing(str(line))
            if not s:
                continue
            if is_rss and IMG_CAPTION_RE.search(s):
                continue
            cleaned.append(s)
        item["highlights"] = cleaned
    return item


def call_gemini_batch(batch):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY,
    }

    input_payload = [
        {
            "id": item["id"],
            "vendor": item.get("vendor", ""),
            "source": item.get("source", ""),
            "category": item.get("category", ""),
            "title": item.get("title", ""),
            "highlights": item.get("highlights", []),
        }
        for item in batch
    ]

    system_text = (
        "你是熟悉 AI 產品與企業軟體的台灣繁體中文編輯，主要服務對象是企業內的 M365 Copilot 推廣單位。"
        "請針對輸入的官方更新條目，逐筆輸出繁體中文（台灣用語）重點摘要，並只回傳符合 schema 的 JSON。\n"
        "規則：\n"
        "1. id 必須與輸入完全一致，不可遺漏或新增。\n"
        "2. zh_title：精簡標題（約 12～36 字），直接點出主要變化與應用價值，不要只寫「一般更新」。\n"
        "3. zh_highlights：整理 2～4 條短重點（每條一句話），優先呈現「新增了什麼功能/模型、對企業或日常工作有什麼實際應用、以及需要注意的限制/價格/合規變化」；若輸入沒有 highlights 只有 title，請回傳空陣列或 1 條簡短說明。嚴格忠於原文，不可自行編造規格、數字或推論。\n"
        "4. 模型代碼（如 claude-opus-5-6）、產品英文專有名詞、API 參數、美元價格與單位（如 $4 USD、MTok）請保留原文精確寫法。\n"
        f"5. tags：從以下清單選 1～2 個最適合的標籤：{', '.join(ALLOWED_TAGS)}。\n"
        "6. priority：high（新模型發布、價格異動、停用/淘汰、不相容變更、資料保留/合規變更）、"
        "medium（一般功能新增或改進）、low（使用技巧、案例彙整、回顧或行銷活動）。"
    )

    generation_config = {
        "responseMimeType": "application/json",
        "responseSchema": BATCH_RESPONSE_SCHEMA,
    }
    if GEMINI_THINKING_LEVEL:
        generation_config["thinkingConfig"] = {"thinkingLevel": GEMINI_THINKING_LEVEL}

    body = {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": json.dumps(input_payload, ensure_ascii=False),
                    }
                ],
            }
        ],
        "generationConfig": generation_config,
    }

    resp = requests.post(url, headers=headers, json=body, timeout=60)
    if resp.status_code != 200:
        err_msg = ""
        try:
            err_msg = resp.json().get("error", {}).get("message", "")[:240]
        except Exception:
            err_msg = resp.text[:240]
        raise RuntimeError(f"HTTP {resp.status_code}: {err_msg}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini API 未回傳 candidates")

    parts = candidates[0].get("content", {}).get("parts") or []
    # 跳過思考模型的 thought 區塊，取正式輸出文字
    text_parts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
    if not text_parts:
        finish_reason = candidates[0].get("finishReason", "UNKNOWN")
        raise ValueError(f"無文字輸出（finishReason={finish_reason}）")

    raw_json = text_parts[-1].strip()
    raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.IGNORECASE)
    parsed = json.loads(raw_json)
    return parsed.get("results") or []


def enrich_with_gemini(items, source_lang_map, fetched_at):
    if not GEMINI_API_KEY:
        print("[INFO] 未設定 GEMINI_API_KEY，略過 AI 繁中摘要")
        return 0

    candidates = []
    for item in items:
        lang = source_lang_map.get((item.get("vendor"), item.get("source")), "en")
        if lang == "zh-TW":
            continue
        if item.get("zh_title"):
            continue
        if not item.get("title") and not item.get("highlights"):
            continue
        candidates.append(item)

    if not candidates:
        print("[OK] 所有英文條目皆已有繁中摘要，無需呼叫 Gemini API")
        return 0

    target = candidates[:MAX_AI_ITEMS_PER_RUN]
    remaining = len(candidates) - len(target)
    print(f"[INFO] 準備以 {GEMINI_MODEL} 處理 {len(target)} 則新/未翻譯條目（尚有 {remaining} 則留待下次）")

    by_id = {item["id"]: item for item in target}
    enriched_count = 0

    for i in range(0, len(target), AI_BATCH_SIZE):
        batch = target[i : i + AI_BATCH_SIZE]
        batch_no = i // AI_BATCH_SIZE + 1
        try:
            results = call_gemini_batch(batch)
            hit = 0
            for res in results:
                item_id = str(res.get("id", "")).strip()
                item = by_id.get(item_id)
                if not item:
                    continue

                zh_title = clean_spacing(str(res.get("zh_title", "")))
                if not zh_title:
                    continue

                zh_hl_raw = res.get("zh_highlights") or []
                zh_highlights = [
                    clean_spacing(str(x))
                    for x in zh_hl_raw
                    if clean_spacing(str(x))
                ][:4]

                tags_raw = res.get("tags") or []
                tags = []
                for t in tags_raw:
                    t_clean = str(t).strip()
                    if t_clean in ALLOWED_TAGS and t_clean not in tags:
                        tags.append(t_clean)
                tags = tags[:3]

                priority = str(res.get("priority", "medium")).strip().lower()
                if priority not in ALLOWED_PRIORITIES:
                    priority = "medium"

                item["zh_title"] = zh_title
                item["zh_highlights"] = zh_highlights
                item["tags"] = tags
                item["priority"] = priority
                item["ai_enriched_at"] = fetched_at
                hit += 1
                enriched_count += 1

            print(f"[OK] Gemini 批次 {batch_no}: 完成 {hit}/{len(batch)} 則")
        except Exception as e:
            msg = str(e)
            print(f"[WARN] Gemini 批次 {batch_no} 失敗：{msg}")
            if any(code in msg for code in ("HTTP 429", "HTTP 400", "HTTP 401", "HTTP 403")):
                print("[WARN] 遇到配額或設定錯誤，提前結束 AI 處理並保留已完成結果")
                break

        if i + AI_BATCH_SIZE < len(target):
            time.sleep(AI_SLEEP_SECONDS)

    return enriched_count


def load_existing():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {"items": []}
        except Exception as e:
            print(f"[WARN] 讀取舊 data.json 失敗，將重新建立：{e}")
    return {"items": []}


def parse_openai_release_notes(html_text, cfg, fetched_at):
    """解析 openai.com/zh-Hant/products/release-notes/ 繁中發布說明。"""
    soup = BeautifulSoup(html_text, "html.parser")
    container = soup.find("main") or soup.body
    if not container:
        return []

    base_url = cfg["url"].split("#")[0]
    results = []
    seen_titles = set()

    for h2 in container.find_all("h2"):
        if h2.find_parent(["nav", "aside", "footer", "header"]):
            continue
        title = clean_heading(h2.get_text(" ", strip=True))
        if len(title) < 4 or is_skip_heading(title) or title in seen_titles:
            continue

        # 往上找單一卡片容器（包含日期與內文，但不要包到整個清單）
        card = h2.parent
        for _ in range(3):
            if not card or card.name in ("main", "body"):
                break
            if len(card.find_all("h2")) > 1:
                break
            if extract_date(card.get_text(" ", strip=True)[:120]):
                break
            card = card.parent

        if not card or len(card.find_all("h2")) > 1:
            card = h2.parent

        card_text = card.get_text(" ", strip=True)
        date_str = extract_date(card_text[:160]) or ""
        if not date_str:
            continue

        highlights = []
        for p in card.find_all(["p", "li"]):
            txt = clean_spacing(p.get_text(" ", strip=True))
            if len(txt) < 10 or txt == title:
                continue
            if txt in ("查看來源", "在新視窗中開啟", "分享"):
                continue
            txt = truncate_text(txt)
            if txt not in highlights and len(highlights) < MAX_HIGHLIGHTS_PER_GROUP:
                highlights.append(txt)

        link = base_url
        for a in card.find_all("a", href=True):
            href = urljoin(base_url, a["href"])
            if href.startswith("http") and href.rstrip("/") != base_url.rstrip("/"):
                link = href
                break

        seen_titles.add(title)
        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": date_str,
            "category": "產品發布",
            "title": title,
            "highlights": highlights,
            "url": link,
            "fetched_at": fetched_at,
        })
        if len(results) >= 15:
            break

    return results


def parse_anthropic_announcements(html_text, cfg, fetched_at):
    """解析 anthropic.com/news/announcements 清單頁。"""
    soup = BeautifulSoup(html_text, "html.parser")
    container = soup.find("main") or soup.body
    if not container:
        return []

    base_url = cfg["url"].split("#")[0]
    results = []
    seen_urls = set()

    for a in container.find_all("a", href=True):
        href = a["href"].strip()
        if "/news/" not in href or href.rstrip("/").endswith(("/news", "/news/announcements")):
            continue
        full_url = urljoin(base_url, href).split("#")[0].split("?")[0]
        if full_url in seen_urls:
            continue

        title = clean_heading(a.get_text(" ", strip=True))
        if len(title) < 12 or len(title) > 150:
            continue

        # 嘗試從鄰近區塊找日期與摘要
        date_str = ""
        summary = ""
        parent = a.parent
        for _ in range(3):
            if not parent or parent.name in ("main", "body"):
                break
            p_text = parent.get_text(" ", strip=True)
            if not date_str:
                date_str = extract_date(p_text[:240]) or ""
            if not summary:
                for p in parent.find_all("p"):
                    txt = clean_spacing(p.get_text(" ", strip=True))
                    if len(txt) >= 20 and txt != title:
                        summary = truncate_text(txt)
                        break
            if date_str and summary:
                break
            parent = parent.parent

        seen_urls.add(full_url)
        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": date_str,
            "category": "官方公告",
            "title": title,
            "highlights": [summary] if summary else [],
            "url": full_url,
            "fetched_at": fetched_at,
        })
        if len(results) >= 15:
            break

    return results


def parse_m365_roadmap(json_text, cfg, fetched_at):
    """解析 Microsoft 365 Roadmap 官方公開 JSON，篩選 Copilot 相關更新。"""
    data = json.loads(json_text)
    if not isinstance(data, list):
        return []

    copilot_items = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        title = clean_spacing(str(entry.get("title", "")))
        desc_raw = str(entry.get("description", ""))
        tags = [str(t.get("tagName", "")) for t in (entry.get("tags") or []) if isinstance(t, dict)]
        hay = " ".join([title, desc_raw, " ".join(tags)]).lower()
        if "copilot" not in hay:
            continue
        copilot_items.append(entry)

    copilot_items.sort(key=lambda x: str(x.get("modified") or x.get("created") or ""), reverse=True)

    results = []
    for entry in copilot_items[:15]:
        rid = entry.get("id")
        title = clean_spacing(str(entry.get("title", "")))
        if not title or not rid:
            continue

        desc_soup = BeautifulSoup(str(entry.get("description", "")), "html.parser")
        desc = truncate_text(desc_soup.get_text(" ", strip=True))

        status = clean_spacing(str(entry.get("status", "")))
        ga_date = clean_spacing(str(entry.get("publicDisclosureAvailabilityDate", "")))
        meta_parts = [p for p in (f"Status: {status}" if status else "", f"Target: {ga_date}" if ga_date else "") if p]

        highlights = []
        if desc:
            highlights.append(desc)
        if meta_parts:
            highlights.append(" ｜ ".join(meta_parts))

        modified_raw = str(entry.get("modified") or entry.get("created") or "")
        date_str = modified_raw[:10] if re.match(r"^20\d{2}-\d{2}-\d{2}", modified_raw) else ""

        results.append({
            "vendor": cfg["vendor"],
            "source": cfg["source"],
            "release_date": date_str,
            "category": status or "Roadmap",
            "title": title,
            "highlights": highlights,
            "url": f"https://www.microsoft.com/zh-tw/microsoft-365/roadmap?featureid={rid}",
            "fetched_at": fetched_at,
        })

    return results


def scrape_source(cfg, fetched_at):
    resp = requests.get(cfg["url"], headers=HEADERS, timeout=30)
    resp.raise_for_status()
    text = resp.content.decode("utf-8-sig", errors="replace")

    mode = cfg.get("mode", "changelog_html")
    if mode == "rss":
        return parse_rss(text, cfg, fetched_at)
    if mode == "changelog_md":
        return parse_changelog_md(text, cfg, fetched_at)
    if mode == "blog_listing":
        return parse_blog_listing(text, cfg, fetched_at)
    if mode == "openai_rn":
        return parse_openai_release_notes(text, cfg, fetched_at)
    if mode == "anthropic_news":
        return parse_anthropic_announcements(text, cfg, fetched_at)
    if mode == "m365_roadmap":
        return parse_m365_roadmap(text, cfg, fetched_at)
    return parse_changelog_html(text, cfg, fetched_at)


def main():
    fetched_at = datetime.now(TW_TZ).strftime("%Y-%m-%d")
    source_lang_map = {(c["vendor"], c["source"]): c.get("lang", "en") for c in SOURCES}
    rss_sources = {(c["vendor"], c["source"]) for c in SOURCES if c.get("mode") == "rss"}

    old_data = load_existing()
    merged = {}
    for item in old_data.get("items", []):
        if isinstance(item, dict) and "release_date" in item and "category" in item:
            if not item.get("id"):
                item["id"] = make_id(item)
            sanitize_existing_item(item, rss_sources)
            merged[make_key(item)] = item

    for cfg in SOURCES:
        try:
            items = scrape_source(cfg, fetched_at)
            if not items:
                raise ValueError("未解析到有效內容")

            added, updated = 0, 0
            for item in items:
                item["id"] = make_id(item)
                key = make_key(item)
                if key not in merged:
                    merged[key] = item
                    added += 1
                else:
                    existing = merged[key]
                    old_hl = list(existing.get("highlights", []))
                    changed = False
                    for line in item.get("highlights", []):
                        if line not in old_hl and len(old_hl) < MAX_HIGHLIGHTS_PER_GROUP:
                            old_hl.append(line)
                            changed = True
                    if "#" in item.get("url", "") and "#" not in existing.get("url", ""):
                        existing["url"] = item["url"]
                        changed = True
                    if changed:
                        existing["highlights"] = old_hl
                        existing["fetched_at"] = fetched_at
                        updated += 1

            print(f"[OK] {cfg['vendor']} - {cfg['source']}: 抓到 {len(items)} 筆（新增 {added}、補充 {updated}）")
        except Exception as e:
            print(f"[WARN] {cfg['vendor']} - {cfg['source']} 失敗：{e}（保留舊資料）")

    all_items = sorted(
        merged.values(),
        key=lambda x: (x.get("release_date") or "0000-00-00", x.get("fetched_at") or "0000-00-00"),
        reverse=True,
    )

    enriched = enrich_with_gemini(all_items, source_lang_map, fetched_at)

    output = {
        "updated_at": datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M"),
        "total_count": len(all_items),
        "items": all_items,
    }
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"[DONE] 歷史總筆數：{len(all_items)}｜本次新增繁中摘要：{enriched}")


if __name__ == "__main__":
    main()