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
            "viewpoint": "測試觀點。",
            "source": "測試來源",
            "url": "https://moda.gov.tw/ACS/press/report/1",
            "date": "2026-12-30",
        }
    ],
    "vulnerabilities": [
        {"cve_id": "CVE-2026-12345", "title": "測試漏洞", "cvss": 9.8, "severity": "critical"}
    ],
    "threat_trends": {"summary": "測試"},
    "action_items": [{"priority": "high", "action": "更新系統"}],
    "terms": [],
    "references": [{"title": "測試", "url": "https://moda.gov.tw/ACS/press/report/1"}],
    "source_notes": ["測試標示。"],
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
        (lambda r: r["events"][0].update(url="https://moda.gov.tw/"), "首頁"),
        (lambda r: r["vulnerabilities"][0].update(cve_id="CVE-待確認"), "cve_id"),
        (lambda r: r["vulnerabilities"][0].update(cvss="9.8"), "cvss"),
        (lambda r: r["events"][0].update(summary="黑客入侵。"), "黑客"),
        (lambda r: r.pop("references"), "references"),
        (lambda r: r["events"][0].pop("viewpoint"), "缺 viewpoint"),
        (lambda r: r["events"][0].update(viewpoint="字" * 201), "觀點 201 字"),
        (lambda r: r.pop("source_notes"), "缺 source_notes"),
        (lambda r: r["events"][0].update(url="https://news.test/a/1"), "不在可用清單"),
        (lambda r: r["references"][0].update(url="https://news.test/a/1"), "不在可用清單"),
        (lambda r: r["events"][0].update(url="https://notmoda.gov.tw/a/1"), "不在可用清單"),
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


def _old(report):
    """第 52 週以前的寫法：沒有觀點，也沒有來源標示。"""
    report.pop("source_notes")
    report["events"][0].pop("viewpoint")
    report["events"][0]["url"] = "https://news.test/article/1"


def test_new_issue_cannot_use_the_old_style():
    assert any("缺 viewpoint" in message for message in _errors(_old))


def test_old_issue_is_not_checked_until_it_is_rewritten():
    def change(report):
        _old(report)
        report.update(
            title="資安週報 2026/12/21 - 2026/12/27",
            report_id="SEC-WEEKLY-2026-52",
            period={"start": "2026-12-21", "end": "2026-12-27"},
            publish_date="2026-12-28",
        )

    assert _errors(change, "SEC-WEEKLY-2026-52") == []


def test_events_may_share_one_nics_weekly():
    def change(report):
        url = "https://www.nics.nat.gov.tw/core_business/cybersecuritynews/example/"
        report["events"][0]["url"] = url
        report["events"].append(copy.deepcopy(report["events"][0]))
        report["summary"]["total_events"] = 2

    assert _errors(change) == []


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_rewritten_reports_only_use_allowed_sources(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    errors = []
    if "events" in report and "references" in report and report.get("source_notes"):
        checker._check_new_style(report, None, errors)
    assert errors == []
