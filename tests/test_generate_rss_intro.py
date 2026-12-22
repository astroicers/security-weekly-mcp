"""週報頁面的選填總覽欄位（intro）與摘要用語。"""

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_rss.py"


def _load():
    spec = importlib.util.spec_from_file_location("generate_rss", _PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(**extra):
    return {
        "title": "測試週報",
        "report_id": "SEC-WEEKLY-TEST",
        "publish_date": "2026-12-28",
        "summary": {"total_events": 0, "total_vulnerabilities": 0, "threat_level": "normal"},
        **extra,
    }


def test_intro_is_rendered_and_escaped():
    page = _load().generate_report_html(_report(intro="總覽 <b>測試</b>"))
    assert "本期總覽" in page
    assert "總覽 &lt;b&gt;測試&lt;/b&gt;" in page


def test_page_without_intro_has_no_overview():
    assert "本期總覽" not in _load().generate_report_html(_report())


def test_feed_description_says_this_issue():
    text = _load().format_description(_report())
    assert "本期收錄 0 則事件、0 個漏洞" in text
