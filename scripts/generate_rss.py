#!/usr/bin/env python3
"""RSS Feed 與週報 HTML 生成腳本

讀取週報 JSON 檔案，產生：
1. RSS 2.0 feed (feed.xml)
2. 每篇週報的 HTML 頁面 (reports/*.html)

用法：
    python scripts/generate_rss.py [--output-dir docs] [--max-items 20]
"""

import argparse
import html
import json
import re
import sys
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# 專案根目錄
PROJECT_ROOT = Path(__file__).parent.parent

# 引入術語庫（需動態加入 path，因此無法放在檔案頂端）
sys.path.insert(0, str(PROJECT_ROOT / "packages" / "glossary" / "src"))
from security_glossary_tw import Glossary  # noqa: E402

# 初始化術語庫
GLOSSARY = Glossary(terms_dir=PROJECT_ROOT / "packages" / "glossary" / "terms")
GLOSSARY_BASE_URL = "https://glossary.astroicers.link/glossary"

SITE_URL = "https://glossary.astroicers.link/weekly"
FEED_TITLE = "資安週報 | Security Weekly TW"
# 圖檔放在術語庫 repo 的 docs/assets/
SHARE_IMAGE = "https://glossary.astroicers.link/assets/og-weekly.png"


# 「我們的觀點」：事件底下另起一段，和公告的事實分開
MAX_VIEWPOINT = 200
VIEWPOINT_CSS = """
        .viewpoint { margin-top: 0.75rem; padding-left: 0.75rem; border-left: 3px solid var(--primary); }
        .viewpoint-note { color: var(--text-muted); font-size: 0.875rem; margin-bottom: 1rem; }
        .sources-section { font-size: 0.875rem; }
        .sources-section li { margin-left: 1.25rem; }
        .sources-section p { color: var(--text-muted); margin-top: 0.5rem; }"""
VIEWPOINT_NOTE = """<p class="viewpoint-note">每則先寫公告和紀錄裡查得到的事實。標明「我們的觀點」的段落，是坤安科技根據這些事實做的判斷和建議。</p>
            """


def shorten(text: str, limit: int) -> str:
    """超過長度才截斷並加上省略號，沒有超過就原樣回傳。"""
    return text if len(text) <= limit else f"{text[:limit].rstrip()}…"


def plain_text(value: str | None) -> str:
    """把來源給的摘要變成純文字。

    新聞來源的摘要可能帶 HTML。原樣放進頁面會跑出壞掉的連結，也可能帶進別人的程式碼。
    """
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", value or "", flags=re.I | re.S)
    text = re.sub(r"</?[a-zA-Z!][^>]*(>|$)", " ", text)  # 來源截斷時，最後一個標籤可能沒有結尾
    return " ".join(html.unescape(text).split())


def safe_url(value: str | None) -> str:
    """只接受 http 和 https 的網址，其他一律變成 #。"""
    url = (value or "").strip()
    return html.escape(url) if re.match(r"https?://", url, re.I) else "#"


def add_term_links_html(text: str, linked_terms: set) -> tuple[str, set, list]:
    """為文本中的術語加上 HTML 連結（只為首次出現的術語加連結）

    Args:
        text: 要處理的文本
        linked_terms: 已經連結過的術語 ID 集合

    Returns:
        tuple: (處理後的 HTML，術語連結以外的文字都已跳脫, 更新後的已連結術語集合, 本次新連結的術語資訊列表)
    """
    if not text:
        return text, linked_terms, []

    # 找出文本中的所有術語
    matches = GLOSSARY.find_terms(text)
    if not matches:
        return html.escape(text), linked_terms, []

    # 從後往前處理，每一段只跳脫一次
    matches_sorted = sorted(matches, key=lambda m: m.start, reverse=True)

    new_terms = []
    parts: list[str] = []
    end = len(text)

    for match in matches_sorted:
        # 只為首次出現的術語加連結
        if match.term_id in linked_terms or match.end > end:
            continue

        term = GLOSSARY.get(match.term_id)
        if not term:
            continue

        # 記錄新連結的術語
        linked_terms.add(match.term_id)
        new_terms.append({
            "id": term.id,
            "term_en": term.term_en,
            "term_zh": term.term_zh,
            "definition": term.definitions.brief if term.definitions else "",
        })

        # 生成連結 HTML
        term_url = f"{GLOSSARY_BASE_URL}/{term.id}"
        tooltip = html.escape(term.term_zh or term.term_en)
        matched_text = text[match.start:match.end]
        link_html = f'<a href="{term_url}" class="term-link" title="{tooltip}">{html.escape(matched_text)}</a>'

        parts += [html.escape(text[match.end:end]), link_html]
        end = match.start

    parts.append(html.escape(text[:end]))
    return "".join(reversed(parts)), linked_terms, new_terms


FEED_DESCRIPTION = "台灣資安週報，每週更新最新資安威脅、漏洞與新聞"
TIMEZONE = ZoneInfo("Asia/Taipei")


def parse_publish_date(date_str: str) -> datetime:
    """解析發布日期字串為 datetime 物件"""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return dt.replace(tzinfo=TIMEZONE)


def extract_terms_from_report(report: dict) -> list[dict]:
    """從週報內容中提取術語（用於 RSS 摘要）"""
    linked_terms: set = set()
    all_terms: list = []

    # 掃描事件摘要
    for event in report.get("events", []):
        _, linked_terms, new_terms = add_term_links_html(
            plain_text(event.get("summary")), linked_terms
        )
        all_terms.extend(new_terms)

    # 掃描漏洞標題
    for vuln in report.get("vulnerabilities", []):
        _, linked_terms, new_terms = add_term_links_html(
            (vuln.get("title") or ""), linked_terms
        )
        all_terms.extend(new_terms)

    # 去重
    seen = set()
    unique_terms = []
    for term in all_terms:
        if term["id"] not in seen:
            seen.add(term["id"])
            unique_terms.append(term)

    return unique_terms


def format_description(report: dict) -> str:
    """格式化 RSS item 的 description"""
    summary = report.get("summary", {})
    events = report.get("events", [])

    threat_level_map = {
        "normal": "一般",
        "elevated": "升高",
        "high": "高",
        "critical": "嚴重",
    }
    threat_level = threat_level_map.get(summary.get("threat_level", "normal"), "一般")

    total_events = summary.get("total_events", 0)
    total_vulns = summary.get("total_vulnerabilities", 0)

    lines = [
        f"威脅等級：{threat_level}",
        f"本期收錄 {total_events} 則事件、{total_vulns} 個漏洞",
        "",
    ]

    # 取前 3 則重要新聞
    top_events = events[:3]
    if top_events:
        lines.append("重點新聞：")
        for event in top_events:
            title = (event.get("title") or "")
            # 移除 emoji 並截斷過長標題
            title = title.lstrip(" \u26a1\u2728\u2757\u274c\u2705")
            if len(title) > 60:
                title = title[:57] + "..."
            lines.append(f"• {title}")

    # 加入本期術語摘要
    terms = extract_terms_from_report(report)
    if terms:
        lines.append("")
        term_names = [t.get("term_en") or (t.get("term_zh") or "") for t in terms[:5]]
        lines.append(f"相關術語：{', '.join(term_names)}")

    return "\n".join(lines)


def format_sources(report: dict) -> str:
    """資料來源和授權標示。只有寫了 source_notes 的週報才有這一段，其他週報輸出不變。"""
    notes = report.get("source_notes") or []
    if not notes:
        return ""
    links = "".join(
        f'<li><a href="{safe_url(item.get("url"))}" target="_blank" rel="noopener">'
        f"{html.escape(item.get('title') or '')}</a></li>"
        for item in report.get("references", [])
    )
    paragraphs = "".join(f"<p>{html.escape(note)}</p>" for note in notes)
    return f"""<section class="sources-section">
            <h2>資料來源</h2>
            <ul>{links}</ul>
            {paragraphs}
        </section>

        """


CHINESE = re.compile(r"[\u4e00-\u9fff]")


def text_width(text: str) -> float:
    """大約的顯示寬度：中文字算 1，英文、數字和半形符號算半個。"""
    return sum(0.5 if ord(char) < 0x2E80 else 1 for char in text)


def clip_headline(title: str, limit: int = 30) -> str:
    """把事件標題縮到適合放進網頁標題的長度。

    只從後面刪，不改寫：先拿掉括號裡的補充，再停在最後一個放得下的標點。
    沒有可以停的地方，才截斷並加上省略號。
    """
    text = re.sub(r"\s*(（[^（）]*）|\([^()]*\))\s*", " ", " ".join(title.split())).strip()
    # 拿掉括號留下的空格，只有兩邊都是英文或數字時才需要
    text = re.sub(r" (?=[：，；、。])|(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])", "", text) or title
    if text_width(text) <= limit:
        return text
    in_chinese = len(CHINESE.findall(text)) >= 4

    def fits(end: int) -> bool:
        # 只剩產品名稱和漏洞編號就看不出發生什麼事，所以至少要留下幾個中文字
        enough = len(CHINESE.findall(text[:end])) >= 4 if in_chinese else True
        return enough and limit / 3 <= text_width(text[:end]) <= limit

    stops = [m.start() for m in re.finditer(r"[，；：、]|: |, ", text) if fits(m.start())]
    # 頓號列的是同一串東西，停在那裡會少掉後面的，所以最後才考慮
    for marks in ("，；：:,", "、"):
        ends = [i for i in stops if text[i] in marks]
        if ends:
            return text[: ends[-1]]
    end = max(i for i in range(len(text) + 1) if text_width(text[:i]) <= limit - 1)
    if end < len(text) and text[end - 1].isascii() and text[end].isascii():
        end = text.rfind(" ", 0, end) if " " in text[:end] else end
    return text[:end].rstrip() + "…"


def report_headlines(report: dict, count: int = 3) -> list[str]:
    """當期最重要的幾則。

    事件的順序就是重要程度，所以取最前面的。中文標題優先，整期都是英文才用英文。
    """
    titles = [t for t in ((e.get("title") or "").strip() for e in report.get("events", [])) if t]
    chinese = [t for t in titles if CHINESE.search(t)]
    return [clip_headline(title) for title in (chinese or titles)[:count]]


def share_text(report: dict) -> tuple[str, str]:
    """網頁標題和簡介，給搜尋結果和轉貼時用。內容只取自這一期自己的文字。"""
    title = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\1/\2/\3", report.get("title") or "資安週報")
    # 同一年就不重複寫年份：2026/12/21 - 2026/12/27 變成 2026/12/21 - 12/27
    issue = re.sub(r"(\d{4})(/\d{2}/\d{2}) - \1/", r"\1\2 - ", title)
    summary = report.get("summary", {})
    counts = f"{summary.get('total_events', 0)} 則資安事件、{summary.get('total_vulnerabilities', 0)} 個漏洞"
    headlines = report_headlines(report)
    if not headlines:
        return issue, f"{issue}，收錄 {counts}和行動建議。"
    points = headlines[:1]
    for headline in headlines[1:]:
        if text_width("；".join([*points, headline])) <= 80:
            points.append(headline)
    description = "本期重點：" + "；".join(points) + "。"
    return f"{headlines[0]}｜{issue}", description


def generate_report_html(report: dict) -> str:
    """生成單篇週報的 HTML 頁面"""
    title = report.get("title", "資安週報")
    report_id = (report.get("report_id") or "")
    summary = report.get("summary", {})
    events = report.get("events", [])
    vulnerabilities = report.get("vulnerabilities", [])
    action_items = report.get("action_items", [])

    threat_level_map = {
        "normal": ("一般", "#22c55e"),
        "elevated": ("升高", "#eab308"),
        "high": ("高", "#f97316"),
        "critical": ("嚴重", "#ef4444"),
    }
    threat_level, threat_color = threat_level_map.get(
        summary.get("threat_level", "normal"), ("一般", "#22c55e")
    )

    # 追蹤已連結的術語（首次出現才連結）
    linked_terms: set = set()
    all_linked_terms: list = []

    # 選填的開場總覽（目前供跨週總整理使用；沒有 intro 的週報輸出不變）
    intro = report.get("intro") or ""
    intro_html = (
        f"""<section>
            <h2>本期總覽</h2>
            <p>{html.escape(intro)}</p>
        </section>

        """
        if intro
        else ""
    )

    # 選填的「我們的觀點」（沒有這個欄位的週報輸出不變）
    has_viewpoint = any(event.get("viewpoint") for event in events)
    viewpoint_css = VIEWPOINT_CSS if has_viewpoint else ""
    viewpoint_note = VIEWPOINT_NOTE if has_viewpoint else ""

    # 生成事件列表 HTML（加入術語連結）
    events_html = ""
    for event in events:
        event_title = (event.get("title") or "")
        event_summary = shorten(plain_text(event.get("summary")), 200)
        event_source = html.escape((event.get("source") or ""))
        event_url = safe_url(event.get("url"))
        event_date = (event.get("date") or "")[:10]

        # 為事件摘要加術語連結
        linked_summary, linked_terms, new_terms = add_term_links_html(event_summary, linked_terms)
        all_linked_terms.extend(new_terms)

        # 觀點自己一段並標明，讀者才分得出哪些是公告的事實、哪些是我們的判斷
        viewpoint_html = ""
        if event.get("viewpoint"):
            viewpoint = shorten(plain_text(event["viewpoint"]), MAX_VIEWPOINT)
            viewpoint_html = (
                f'\n            <p class="viewpoint"><strong>我們的觀點：</strong>{html.escape(viewpoint)}</p>'
            )

        events_html += f"""
        <div class="event-card">
            <h3><a href="{event_url}" target="_blank" rel="noopener">{html.escape(event_title)}</a></h3>
            <p class="event-meta">{event_source} · {event_date}</p>
            <p>{linked_summary}</p>{viewpoint_html}
        </div>
        """

    # 生成漏洞列表 HTML（加入術語連結）
    vulns_html = ""
    for vuln in vulnerabilities[:10]:  # 限制顯示 10 個
        cve_id = html.escape((vuln.get("cve_id") or ""))
        vuln_title = shorten(vuln.get("title") or "", 100)
        severity = vuln.get("severity", "low")
        cvss = vuln.get("cvss") or 0

        # 為漏洞標題加術語連結
        linked_vuln_title, linked_terms, new_terms = add_term_links_html(vuln_title, linked_terms)
        all_linked_terms.extend(new_terms)

        severity_colors = {
            "critical": "#ef4444",
            "high": "#f97316",
            "medium": "#eab308",
            "low": "#22c55e",
        }
        sev_color = severity_colors.get(severity, "#64748b")

        vulns_html += f"""
        <tr>
            <td><a href="https://nvd.nist.gov/vuln/detail/{cve_id}" target="_blank">{cve_id}</a></td>
            <td>{linked_vuln_title}</td>
            <td style="color: {sev_color}; font-weight: 600;">{severity.upper()}</td>
            <td>{cvss if (cvss is not None and cvss > 0) else "N/A"}</td>
        </tr>
        """

    # 生成行動建議 HTML（加入術語連結）
    actions_html = ""
    for item in action_items:
        priority = item.get("priority", "low")
        action = (item.get("action") or "")
        priority_icons = {"high": "🔴", "medium": "🟡", "low": "🟢"}
        icon = priority_icons.get(priority, "⚪")

        # 為行動建議加術語連結
        linked_action, linked_terms, new_terms = add_term_links_html(action, linked_terms)
        all_linked_terms.extend(new_terms)

        actions_html += f"<li>{icon} {linked_action}</li>\n"

    # 生成「本期術語」區塊 HTML
    terms_html = ""
    if all_linked_terms:
        # 去重並保持順序
        seen = set()
        unique_terms = []
        for term in all_linked_terms:
            if term["id"] not in seen:
                seen.add(term["id"])
                unique_terms.append(term)

        terms_cards = ""
        for term in unique_terms[:10]:  # 最多顯示 10 個術語
            term_url = f"{GLOSSARY_BASE_URL}/{term['id']}"
            term_en = html.escape((term.get("term_en") or ""))
            term_zh = html.escape((term.get("term_zh") or ""))
            term_def = html.escape((term.get("definition") or ""))

            terms_cards += f"""
            <div class="term-card">
                <h3><a href="{term_url}" target="_blank">{term_en}</a></h3>
                <p class="term-zh">{term_zh}</p>
                <p class="term-def">{term_def}</p>
            </div>
            """

        terms_html = f"""
        <section class="terms-section">
            <h2>📚 本期術語 ({len(unique_terms)})</h2>
            <div class="terms-grid">
                {terms_cards}
            </div>
        </section>
        """

    sources_html = format_sources(report)

    share_title, share_description = (html.escape(text) for text in share_text(report))
    share_url = html.escape(f"{SITE_URL}/reports/{report_id}.html")

    return f"""<!DOCTYPE html>
<html lang="zh-TW">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{share_title}</title>
    <meta name="description" content="{share_description}">
    <meta property="og:type" content="article">
    <meta property="og:site_name" content="資安週報">
    <meta property="og:locale" content="zh_TW">
    <meta property="og:title" content="{share_title}">
    <meta property="og:description" content="{share_description}">
    <meta property="og:url" content="{share_url}">
    <meta property="og:image" content="{SHARE_IMAGE}">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta name="twitter:card" content="summary_large_image">
    <link rel="alternate" type="application/rss+xml" title="資安週報 RSS" href="../feed.xml">
    <style>
        :root {{
            --primary: #2563eb;
            --bg: #f8fafc;
            --text: #1e293b;
            --text-muted: #64748b;
            --border: #e2e8f0;
            --card-bg: #ffffff;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
            padding: 2rem 1rem;
        }}
        .container {{ max-width: 900px; margin: 0 auto; }}
        header {{ margin-bottom: 2rem; }}
        h1 {{ font-size: 1.75rem; margin-bottom: 0.5rem; }}
        .meta {{ color: var(--text-muted); margin-bottom: 1rem; }}
        .back-link {{ color: var(--primary); text-decoration: none; display: inline-block; margin-bottom: 1.5rem; }}
        .back-link:hover {{ text-decoration: underline; }}
        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 1rem;
            margin-bottom: 2rem;
        }}
        .summary-card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 1rem;
            text-align: center;
        }}
        .summary-card .value {{ font-size: 1.5rem; font-weight: 700; }}
        .summary-card .label {{ color: var(--text-muted); font-size: 0.875rem; }}
        section {{ margin-bottom: 2rem; }}
        h2 {{ font-size: 1.25rem; margin-bottom: 1rem; padding-bottom: 0.5rem; border-bottom: 2px solid var(--border); }}
        .event-card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 1rem;
            margin-bottom: 1rem;
        }}
        .event-card h3 {{ font-size: 1rem; margin-bottom: 0.25rem; }}
        .event-card h3 a {{ color: var(--text); text-decoration: none; }}
        .event-card h3 a:hover {{ color: var(--primary); }}
        .event-meta {{ color: var(--text-muted); font-size: 0.875rem; margin-bottom: 0.5rem; }}
        table {{ width: 100%; border-collapse: collapse; background: var(--card-bg); border-radius: 8px; overflow: hidden; }}
        th, td {{ padding: 0.75rem; text-align: left; border-bottom: 1px solid var(--border); }}
        th {{ background: var(--bg); font-weight: 600; }}
        td a {{ color: var(--primary); text-decoration: none; }}
        td a:hover {{ text-decoration: underline; }}
        .actions {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; }}
        .actions ul {{ list-style: none; }}
        .actions li {{ padding: 0.5rem 0; }}
        /* 術語連結樣式 */
        .term-link {{
            color: var(--primary);
            text-decoration: underline dotted;
            text-underline-offset: 2px;
            cursor: help;
        }}
        .term-link:hover {{
            text-decoration: underline solid;
        }}
        /* 本期術語區塊樣式 */
        .terms-section {{
            margin-top: 2rem;
            padding: 1.5rem;
            background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
            border-radius: 12px;
            border: 1px solid #bae6fd;
        }}
        .terms-section h2 {{
            border-bottom-color: #7dd3fc;
        }}
        .terms-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
            gap: 1rem;
        }}
        .term-card {{
            background: var(--card-bg);
            padding: 1rem;
            border-radius: 8px;
            border-left: 3px solid var(--primary);
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        .term-card h3 {{
            font-size: 1rem;
            margin-bottom: 0.25rem;
        }}
        .term-card h3 a {{
            color: var(--primary);
            text-decoration: none;
        }}
        .term-card h3 a:hover {{
            text-decoration: underline;
        }}
        .term-zh {{
            color: var(--text-muted);
            font-size: 0.9rem;
            margin-bottom: 0.5rem;
        }}
        .term-def {{
            font-size: 0.85rem;
            color: var(--text);
            line-height: 1.5;
        }}
        footer {{ margin-top: 3rem; text-align: center; color: var(--text-muted); font-size: 0.875rem; }}
        footer a {{ color: var(--primary); text-decoration: none; }}{viewpoint_css}
    </style>
</head>
<body>
    <div class="container">
        <a href="../" class="back-link">&larr; 返回週報列表</a>

        <header>
            <h1>{html.escape(title)}</h1>
            <p class="meta">報告編號：{report_id} · 發布日期：{report.get('publish_date', '')}</p>
        </header>

        <div class="summary-grid">
            <div class="summary-card">
                <div class="value" style="color: {threat_color};">{threat_level}</div>
                <div class="label">威脅等級</div>
            </div>
            <div class="summary-card">
                <div class="value">{summary.get('total_events', 0)}</div>
                <div class="label">資安事件</div>
            </div>
            <div class="summary-card">
                <div class="value">{summary.get('total_vulnerabilities', 0)}</div>
                <div class="label">漏洞數量</div>
            </div>
        </div>

        {intro_html}<section>
            <h2>行動建議</h2>
            <div class="actions">
                <ul>
                    {actions_html if actions_html else '<li>本週無特別行動建議</li>'}
                </ul>
            </div>
        </section>

        <section>
            <h2>資安新聞 ({len(events)})</h2>
            {viewpoint_note}{events_html if events_html else '<p>本週無重要資安新聞</p>'}
        </section>

        <section>
            <h2>漏洞追蹤 ({len(vulnerabilities)})</h2>
            {f'''<table>
                <thead>
                    <tr><th>CVE ID</th><th>描述</th><th>嚴重性</th><th>CVSS</th></tr>
                </thead>
                <tbody>{vulns_html}</tbody>
            </table>''' if vulns_html else '<p>本週無重要漏洞</p>'}
        </section>

        {terms_html}

        {sources_html}<footer>
            <p>
                <a href="../feed.xml">訂閱 RSS</a> ·
                由 <a href="https://github.com/AstroicerS/security-weekly-mcp">security-weekly-mcp</a> 生成
            </p>
        </footer>
    </div>
</body>
</html>
"""


def generate_rss_xml(items: list[dict], build_date: datetime) -> str:
    """生成 RSS 2.0 XML"""
    feed_url = f"{SITE_URL}/feed.xml"

    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        f"    <title>{html.escape(FEED_TITLE)}</title>",
        f"    <link>{SITE_URL}/</link>",
        f"    <description>{html.escape(FEED_DESCRIPTION)}</description>",
        "    <language>zh-TW</language>",
        f'    <atom:link href="{feed_url}" rel="self" type="application/rss+xml"/>',
        f"    <lastBuildDate>{format_datetime(build_date)}</lastBuildDate>",
        "    <generator>security-weekly-mcp RSS Generator</generator>",
    ]

    for item in items:
        pub_date = parse_publish_date(item.get("publish_date", datetime.now(TIMEZONE).strftime("%Y-%m-%d")))
        description = format_description(item)
        report_id = item.get("report_id", "unknown")

        # 使用 report_id 作為 permalink
        item_link = f"{SITE_URL}/reports/{report_id}.html"

        xml_lines.extend([
            "    <item>",
            f"      <title>{html.escape(item.get('title', item.get('report_id', 'unknown')))}</title>",
            f"      <link>{item_link}</link>",
            f'      <guid isPermaLink="false">{report_id}</guid>',
            f"      <pubDate>{format_datetime(pub_date)}</pubDate>",
            f"      <description>{html.escape(description)}</description>",
            "    </item>",
        ])

    xml_lines.extend([
        "  </channel>",
        "</rss>",
    ])

    return "\n".join(xml_lines)


def normalize_report(data: dict, filename_stem: str) -> None:
    """防禦性正規化週報 JSON，補齊缺失的頂層欄位。

    直接修改傳入的 dict，不回傳值。
    """
    # --- report_id ---
    if "report_id" not in data:
        data["report_id"] = filename_stem  # e.g. "SEC-WEEKLY-2026-08"

    # --- title ---
    if "title" not in data:
        period = data.get("period", {})
        start = (period.get("start") or "")
        end = (period.get("end") or "")
        if start and end:
            data["title"] = f"資安週報 {start} - {end}"
        else:
            data["title"] = f"資安週報 {data['report_id']}"

    # --- period（支援 report_period 格式） ---
    if "period" not in data:
        rp = data.get("report_period", {})
        if rp:
            data["period"] = {
                "start": (rp.get("start_date") or ""),
                "end": (rp.get("end_date") or ""),
            }
        else:
            data["period"] = {"start": "", "end": ""}

    # --- publish_date ---
    if "publish_date" not in data:
        # fallback chain: report_metadata.generated_date → period.end → today
        meta_date = data.get("report_metadata", {}).get("generated_date", "")
        period_end = data.get("period", {}).get("end", "")
        rp_end = data.get("report_period", {}).get("end_date", "")
        data["publish_date"] = (
            meta_date or period_end or rp_end or datetime.now(TIMEZONE).strftime("%Y-%m-%d")
        )

    # --- summary.threat_level ---
    summary = data.get("summary", {})
    if "threat_level" not in summary:
        summary["threat_level"] = "normal"
        data["summary"] = summary

    # --- summary.total_events / total_vulnerabilities ---
    if "total_events" not in summary:
        summary["total_events"] = len(data.get("events", []))
    if "total_vulnerabilities" not in summary:
        # support alternate key name
        summary["total_vulnerabilities"] = summary.get(
            "critical_vulnerabilities", len(data.get("vulnerabilities", []))
        )

    # --- terms / references ---
    if "terms" not in data:
        data["terms"] = []
    if "references" not in data:
        data["references"] = []

    # --- normalize vulnerability field names (cve → cve_id, cvss_score → cvss) ---
    for vuln in data.get("vulnerabilities", []):
        if "cve_id" not in vuln and "cve" in vuln:
            vuln["cve_id"] = vuln["cve"]
        if "cvss" not in vuln and "cvss_score" in vuln:
            vuln["cvss"] = vuln["cvss_score"]

    # --- normalize action_items (priority mapping, action field) ---
    priority_map = {"critical": "high", "high": "high", "medium": "medium", "low": "low"}
    for item in data.get("action_items", []):
        if "action" not in item:
            item["action"] = (item.get("title") or "") or (item.get("description") or "")
        item["priority"] = priority_map.get(item.get("priority", "low"), item.get("priority", "low"))

    # --- normalize events (summary field) ---
    for event in data.get("events", []):
        if "summary" not in event:
            event["summary"] = (event.get("description") or "")
        if "source" not in event:
            event["source"] = ""
        if "url" not in event:
            event["url"] = "#"


def main():
    parser = argparse.ArgumentParser(description="Generate RSS feed from weekly reports")
    parser.add_argument("--output-dir", type=str, default="docs", help="Output directory")
    parser.add_argument("--max-items", type=int, default=20, help="Maximum items in feed")
    parser.add_argument(
        "--reports-dir", type=str, default="output/reports", help="Reports directory"
    )
    args = parser.parse_args()

    reports_dir = Path(args.reports_dir)
    output_dir = Path(args.output_dir)

    # 掃描週報 JSON 檔案
    report_files = sorted(reports_dir.glob("SEC-WEEKLY-*.json"), reverse=True)

    if not report_files:
        print(f"找不到週報檔案: {reports_dir}/SEC-WEEKLY-*.json")
        return 1

    print("=== RSS Feed 與週報頁面生成 ===")
    print(f"找到 {len(report_files)} 份週報")

    # 讀取並解析報告（加上防禦性正規化）
    items = []
    for report_file in report_files:
        with open(report_file, encoding="utf-8") as f:
            data = json.load(f)
            normalize_report(data, report_file.stem)
            items.append(data)

    # 按發布日期排序（最新在前）
    items.sort(key=lambda x: (x.get("publish_date") or ""), reverse=True)

    # 確保輸出目錄存在
    output_dir.mkdir(parents=True, exist_ok=True)
    reports_output_dir = output_dir / "reports"
    reports_output_dir.mkdir(parents=True, exist_ok=True)

    # 生成每篇週報的 HTML 頁面
    print("\n生成週報 HTML 頁面...")
    for item in items:
        report_id = item.get("report_id", "unknown")
        report_html = generate_report_html(item)
        report_path = reports_output_dir / f"{report_id}.html"
        report_path.write_text(report_html, encoding="utf-8")
        print(f"  - {report_path.name}")

    # 取最新 N 篇納入 RSS
    rss_items = items[: args.max_items]
    print(f"\n納入 RSS: {len(rss_items)} 篇")

    # 生成 RSS XML
    build_date = datetime.now(TIMEZONE)
    rss_xml = generate_rss_xml(rss_items, build_date)

    # 寫入 feed.xml
    feed_path = output_dir / "feed.xml"
    feed_path.write_text(rss_xml, encoding="utf-8")

    print("\n已生成:")
    print(f"  - {feed_path} ({feed_path.stat().st_size / 1024:.1f} KB)")
    print(f"  - {len(items)} 個週報 HTML 頁面")

    return 0


if __name__ == "__main__":
    exit(main())
