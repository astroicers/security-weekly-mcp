"""週報頁面只在文字真的被截斷時才顯示省略號。"""

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_rss.py"


@pytest.fixture(scope="module")
def generator():
    spec = importlib.util.spec_from_file_location("generate_rss", _PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _page(generator, summary, title):
    return generator.generate_report_html(
        {
            "events": [{"title": "事件", "summary": summary, "url": "https://news.test/1"}],
            "vulnerabilities": [{"cve_id": "CVE-2026-12345", "title": title, "cvss": 9.8}],
        }
    )


def test_short_text_has_no_ellipsis(generator):
    page = _page(generator, "甲" * 200, "乙" * 100)
    assert f"<p>{'甲' * 200}</p>" in page
    assert f"<td>{'乙' * 100}</td>" in page


def test_long_text_is_cut_with_ellipsis(generator):
    page = _page(generator, "甲" * 201, "乙" * 101)
    assert f"<p>{'甲' * 200}…</p>" in page
    assert f"<td>{'乙' * 100}…</td>" in page
