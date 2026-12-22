"""出刊前檢查（scripts/check_report.py）與既有週報都產得出頁面。"""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORTS = sorted((ROOT / "output" / "reports").glob("SEC-WEEKLY-*.json"))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("check_report")

GOOD = {
    "title": "資安週報 2026/12/28 - 2027/01/03",
    "report_id": "SEC-WEEKLY-2026-53",
    "period": {"start": "2026-12-28", "end": "2027-01-03"},
    "publish_date": "2027-01-04",
    "summary": {"total_events": 1, "total_vulnerabilities": 1, "threat_level": "high"},
    "events": [
        {
            "title": "測試事件",
            "severity": "high",
            "event_type": "資料外洩",
            "summary": "測試摘要。",
            "source": "測試來源",
            "url": "https://news.test/article/1",
            "date": "2026-12-30",
        }
    ],
    "vulnerabilities": [
        {"cve_id": "CVE-2026-12345", "title": "測試漏洞", "cvss": 9.8, "severity": "critical"}
    ],
    "threat_trends": {"summary": "測試"},
    "action_items": [{"priority": "high", "action": "更新系統"}],
    "terms": [],
    "references": [{"title": "測試", "url": "https://news.test/article/1"}],
}


def _errors(change=None, stem="SEC-WEEKLY-2026-53"):
    report = copy.deepcopy(GOOD)
    if change:
        change(report)
    return checker.check(report, stem)[0]


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_every_report_renders(path):
    """W30 到 W33 曾因 null 欄位在合併後才部署失敗，這裡在 PR 階段就擋下。"""
    assert checker._render_problem(json.loads(path.read_text(encoding="utf-8")), path.stem) is None


def test_good_report_passes():
    """跨年週：起始日 2026-12-28 屬於 ISO 2026 年第 53 週。"""
    assert checker.check(copy.deepcopy(GOOD), "SEC-WEEKLY-2026-53") == ([], [])


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda r: r["vulnerabilities"][0].update(cve_id=None), "null"),
        (lambda r: r.update(report_id="SEC-WEEKLY-2027-01"), "ISO 週"),
        (lambda r: r["period"].update(start="2026-12-29"), "週一到週日"),
        (lambda r: r.update(publish_date="2027-01-03"), "早於"),
        (lambda r: r["summary"].update(total_events=2), "total_events"),
        (lambda r: r["events"][0].update(summary="字" * 201), "201 字"),
        (lambda r: r["events"][0].update(url="https://example.com/a"), "範例網址"),
        (lambda r: r["events"][0].update(url="https://news.test/"), "首頁"),
        (lambda r: r["vulnerabilities"][0].update(cve_id="CVE-待確認"), "cve_id"),
        (lambda r: r["vulnerabilities"][0].update(cvss="9.8"), "cvss"),
        (lambda r: r["events"][0].update(summary="黑客入侵。"), "黑客"),
        (lambda r: r.pop("references"), "references"),
    ],
)
def test_problem_is_reported(change, expected):
    assert any(expected in message for message in _errors(change))


def test_filename_must_match():
    assert any("檔名" in message for message in _errors(stem="SEC-WEEKLY-2026-52"))


def test_full_term_containing_banned_word_is_allowed():
    def change(report):
        report["events"][0]["summary"] = "攻擊者植入特洛伊木馬程式。"

    assert _errors(change) == []
