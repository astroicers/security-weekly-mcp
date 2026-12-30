#!/usr/bin/env python3
"""出刊前檢查單期週報 JSON

用法：
    uv run --package security-weekly-mcp-server python scripts/check_report.py \
        output/reports/SEC-WEEKLY-2026-52.json

「錯誤」會讓結束碼為 1，必須修好才能開 PR；「提醒」要逐項看過。
只檢查機器判斷得了的事：格式、期數、日期、長度、用詞、頁面產得出來。
內容對不對、有沒有照抄來源，仍要人工逐條對照。
"""

import argparse
import functools
import importlib.util
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

import yaml

PROJECT_ROOT = Path(__file__).parent.parent
STYLE_GUIDE = PROJECT_ROOT / "packages" / "glossary" / "meta" / "style_guide.yaml"
ALLOWED_SOURCES = PROJECT_ROOT / "config" / "allowed_sources.yaml"
# 從 2026-12-28 這一週（2027-01-04 出刊）起，每一期都要用新的寫法
NEW_STYLE_FROM = date(2026, 12, 28)

REQUIRED = (
    "title",
    "report_id",
    "period",
    "publish_date",
    "summary",
    "events",
    "vulnerabilities",
    "threat_trends",
    "action_items",
    "terms",
    "references",
)
THREAT_LEVELS = {"normal", "elevated", "high", "critical"}
SEVERITIES = {"critical", "high", "medium", "low"}
PRIORITIES = {"high", "medium", "low"}
CVE = re.compile(r"CVE-\d{4}-\d{4,}")

# 上限來自 generate_rss.py：超過的部分在頁面上會被切掉
MAX_EVENT_SUMMARY = 200
MAX_VIEWPOINT = 200
MAX_VULN_TITLE = 100
MAX_VULNS = 10

# 一般語境也會用到的詞，只提醒不擋
CONTEXTUAL_TERMS = {"病毒", "數據", "認證", "代碼", "信息"}


def _find_nulls(value, path=""):
    if value is None:
        yield path
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _find_nulls(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _find_nulls(item, f"{path}[{index}]")


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key != "url":
                yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _url_problem(url) -> str | None:
    parts = urlparse(url if isinstance(url, str) else "")
    if parts.scheme != "https" or not parts.netloc:
        return "不是 https 網址"
    if parts.netloc.endswith(("example.com", "example.org")):
        return "是範例網址"
    if parts.path in ("", "/") and not parts.query:
        return "只有網站首頁，沒有指到文章"
    return None


def _check_dates(report: dict, stem: str, errors: list, warnings: list) -> tuple | None:
    try:
        start = date.fromisoformat(report["period"]["start"])
        end = date.fromisoformat(report["period"]["end"])
        published = date.fromisoformat(report["publish_date"])
    except (KeyError, TypeError, ValueError):
        errors.append("period.start、period.end、publish_date 必須是 YYYY-MM-DD")
        return None

    if start.weekday() != 0 or end != start + timedelta(days=6):
        errors.append(f"涵蓋期間必須是週一到週日，現在是 {start} 到 {end}")
    iso = start.isocalendar()
    expected = f"SEC-WEEKLY-{iso.year}-{iso.week:02d}"
    if report.get("report_id") != expected:
        errors.append(
            f"report_id 應該是 {expected}（起始日的 ISO 週），現在是 {report.get('report_id')}"
        )
    if stem != report.get("report_id"):
        errors.append(f"檔名 {stem} 和 report_id 不一致")
    title = f"資安週報 {start:%Y/%m/%d} - {end:%Y/%m/%d}"
    if report.get("title") != title:
        errors.append(f"title 應該是「{title}」")
    if published <= end:
        errors.append(f"publish_date {published} 早於期間結束的隔天")
    elif published != end + timedelta(days=1):
        warnings.append(f"publish_date {published} 不是期間結束的隔天，確認是不是延後出刊")
    return start, end


def _check_events(report: dict, period: tuple | None, errors: list, warnings: list) -> None:
    seen = set()
    for index, event in enumerate(report["events"], 1):
        label = f"事件 {index}"
        for key in ("title", "severity", "event_type", "summary", "source", "url", "date"):
            if not event.get(key):
                errors.append(f"{label} 缺 {key}")
        if event.get("severity") not in SEVERITIES:
            errors.append(f"{label} severity 不合法：{event.get('severity')}")
        length = len(event.get("summary") or "")
        if length > MAX_EVENT_SUMMARY:
            errors.append(
                f"{label} 摘要 {length} 字，超過 {MAX_EVENT_SUMMARY} 字的部分頁面不會顯示"
            )
        problem = _url_problem(event.get("url"))
        if problem:
            errors.append(f"{label} 連結{problem}：{event.get('url')}")
        # 公開資訊觀測站的單則公告沒有固定網址，幾則都只能連到同一個查詢頁
        if event.get("url") in seen and urlparse(event["url"]).netloc != "mops.twse.com.tw":
            errors.append(f"{label} 連結重複：{event.get('url')}")
        seen.add(event.get("url"))
        try:
            happened = date.fromisoformat(event.get("date") or "")
        except ValueError:
            errors.append(f"{label} date 必須是 YYYY-MM-DD")
            continue
        if period and not period[0] <= happened <= period[1]:
            warnings.append(f"{label} 日期 {happened} 不在本期，確認是不是本週才揭露或有新進展")


def _allowed_domains() -> list[str]:
    data = yaml.safe_load(ALLOWED_SOURCES.read_text(encoding="utf-8"))
    return [item["domain"] for item in data["sources"]]


def _check_new_style(report: dict, period: tuple | None, errors: list) -> None:
    """新寫法：每則事件都有我們的觀點，而且只連到條款允許的來源。

    舊的週報沒有用新寫法就不檢查，改寫成新寫法之後才檢查。
    """
    events = report["events"]
    rewritten = any(event.get("viewpoint") for event in events) or report.get("source_notes")
    if not rewritten and not (period and period[0] >= NEW_STYLE_FROM):
        return
    if not report.get("source_notes"):
        errors.append("缺 source_notes（資料來源和授權標示）")
    for index, event in enumerate(events, 1):
        viewpoint = event.get("viewpoint") or ""
        if not viewpoint:
            errors.append(f"事件 {index} 缺 viewpoint（我們的觀點）")
        elif len(viewpoint) > MAX_VIEWPOINT:
            errors.append(
                f"事件 {index} 觀點 {len(viewpoint)} 字，超過 {MAX_VIEWPOINT} 字的部分頁面不會顯示"
            )
    allowed = _allowed_domains()
    links = [(f"事件 {i}", e.get("url")) for i, e in enumerate(events, 1)]
    links += [(f"參考資料 {i}", r.get("url")) for i, r in enumerate(report["references"], 1)]
    for label, url in links:
        host = urlparse(url or "").hostname or ""
        if not any(host == domain or host.endswith(f".{domain}") for domain in allowed):
            errors.append(f"{label} 的來源不在可用清單（config/allowed_sources.yaml）：{host}")


def _check_vulnerabilities(report: dict, errors: list) -> None:
    vulns = report["vulnerabilities"]
    if len(vulns) > MAX_VULNS:
        errors.append(f"漏洞有 {len(vulns)} 個，頁面只顯示前 {MAX_VULNS} 個")
    seen = set()
    for index, vuln in enumerate(vulns, 1):
        label = f"漏洞 {index}"
        cve = vuln.get("cve_id") or ""
        if not CVE.fullmatch(cve):
            errors.append(f"{label} cve_id 不合法：{cve!r}")
        if cve in seen:
            errors.append(f"{label} {cve} 重複")
        seen.add(cve)
        if vuln.get("severity") not in SEVERITIES:
            errors.append(f"{label} severity 不合法：{vuln.get('severity')}")
        cvss = vuln.get("cvss")
        if isinstance(cvss, bool) or not isinstance(cvss, int | float) or not 0 < cvss <= 10:
            errors.append(f"{label} cvss 必須是 0 到 10 的數字：{cvss!r}")
        title = vuln.get("title") or ""
        if not title or len(title) > MAX_VULN_TITLE:
            errors.append(f"{label} title 必須是 1 到 {MAX_VULN_TITLE} 字，現在 {len(title)} 字")


def _check_wording(report: dict, errors: list, warnings: list) -> None:
    guide = yaml.safe_load(STYLE_GUIDE.read_text(encoding="utf-8"))
    text = "\n".join(_texts(report))
    for rule in guide.get("forbidden_terms", []):
        term, preferred = rule["term"], rule["preferred"]
        # 正確用詞本身含有禁用詞時（例如「特洛伊木馬程式」）先拿掉再找
        if term in text.replace(preferred, ""):
            target = warnings if term in CONTEXTUAL_TERMS else errors
            target.append(f"用詞「{term}」，標準用詞是「{preferred}」")


@functools.lru_cache(maxsize=1)
def _generator():
    """載入正式的頁面產生器（會讀整個術語庫，只載一次）。"""
    path = Path(__file__).parent / "generate_rss.py"
    spec = importlib.util.spec_from_file_location("generate_rss", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _render_problem(report: dict, stem: str) -> str | None:
    """用正式的產生器實際產一次頁面與 RSS 摘要。"""
    generator = _generator()
    try:
        data = json.loads(json.dumps(report))
        generator.normalize_report(data, stem)
        generator.generate_report_html(data)
        generator.format_description(data)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def check(report: dict, stem: str) -> tuple[list[str], list[str]]:
    """回傳（錯誤, 提醒）。"""
    errors: list[str] = []
    warnings: list[str] = []

    missing = [key for key in REQUIRED if key not in report]
    if missing:
        return [f"缺欄位：{', '.join(missing)}"], warnings
    nulls = list(_find_nulls(report))
    if nulls:
        return [f"欄位不可以是 null：{', '.join(nulls)}"], warnings

    period = _check_dates(report, stem, errors, warnings)
    summary = report["summary"]
    if summary.get("threat_level") not in THREAT_LEVELS:
        errors.append(f"threat_level 不合法：{summary.get('threat_level')}")
    for key, items in (("total_events", "events"), ("total_vulnerabilities", "vulnerabilities")):
        if summary.get(key) != len(report[items]):
            errors.append(f"summary.{key} 是 {summary.get(key)}，實際有 {len(report[items])} 筆")
    if not report["events"]:
        errors.append("沒有任何事件")

    _check_events(report, period, errors, warnings)
    _check_new_style(report, period, errors)
    _check_vulnerabilities(report, errors)
    for index, item in enumerate(report["action_items"], 1):
        if item.get("priority") not in PRIORITIES or not item.get("action"):
            errors.append(f"行動建議 {index} 需要 action 和合法的 priority")
    for index, item in enumerate(report["references"], 1):
        problem = _url_problem(item.get("url"))
        if problem:
            errors.append(f"參考資料 {index} 連結{problem}：{item.get('url')}")
    _check_wording(report, errors, warnings)

    problem = _render_problem(report, stem)
    if problem:
        errors.append(f"頁面產生失敗：{problem}")
    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="出刊前檢查單期週報 JSON")
    parser.add_argument("report", type=Path, help="週報 JSON 檔案路徑")
    path = parser.parse_args().report

    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"錯誤：讀不到週報 - {exc}", file=sys.stderr)
        return 1

    errors, warnings = check(report, path.stem)
    for message in errors:
        print(f"❌ {message}")
    for message in warnings:
        print(f"⚠️  {message}")
    print(f"{path.name}：{len(errors)} 個錯誤，{len(warnings)} 個提醒")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
