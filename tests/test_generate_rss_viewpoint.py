"""事件底下的「我們的觀點」和頁尾的資料來源（都是選填欄位）。"""

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_rss.py"


def _load():
    spec = importlib.util.spec_from_file_location("generate_rss", _PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _page(event=None, **extra):
    return _load().generate_report_html(
        {
            "title": "測試週報",
            "report_id": "SEC-WEEKLY-TEST",
            "publish_date": "2027-01-04",
            "summary": {"total_events": 1, "total_vulnerabilities": 0, "threat_level": "normal"},
            "events": [{"title": "事件", "summary": "公告的事實。", **(event or {})}],
            **extra,
        }
    )


def test_viewpoint_is_a_separate_labelled_paragraph():
    page = _page({"viewpoint": "先 <b>確認</b>。"})
    assert "<p>公告的事實。</p>" in page
    assert '<p class="viewpoint"><strong>我們的觀點：</strong>先 確認 。</p>' in page
    assert "是坤安科技根據這些事實做的判斷和建議" in page


def test_page_without_viewpoint_or_notes_is_unchanged():
    page = _page()
    assert "viewpoint" not in page
    assert "資料來源" not in page


def test_sources_are_listed_with_credit():
    page = _page(
        references=[{"title": "來源 <1>", "url": "https://nvd.nist.gov/a?b=1&c=2"}],
        source_notes=["授權 & 標示"],
    )
    assert "<h2>資料來源</h2>" in page
    assert '<a href="https://nvd.nist.gov/a?b=1&amp;c=2"' in page
    assert "來源 &lt;1&gt;" in page
    assert "授權 &amp; 標示" in page


def test_page_keeps_one_style_block():
    """新站會把頁面裡唯一的 style 整段換掉。"""
    assert _page({"viewpoint": "觀點"}).count("<style>") == 1
