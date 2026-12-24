"""新聞來源的摘要只能以純文字進到週報頁面。"""

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "generate_rss.py"
_SPEC = importlib.util.spec_from_file_location("generate_rss", _PATH)
rss = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rss)


def _page(**event):
    return rss.generate_report_html(
        {
            "title": "測試週報",
            "report_id": "SEC-WEEKLY-TEST",
            "publish_date": "2026-12-28",
            "events": [{"title": "事件", "source": "來源", "date": "2026-12-28", **event}],
        }
    )


def test_source_markup_is_removed():
    page = _page(summary='<p>Phishing at 5 &lt; 6.</p>\n<p>The post <a href="https://x.example/https')
    assert 'x.example' not in page
    assert "5 &lt; 6." in page
    assert '<a href="<a' not in page


def test_source_script_never_reaches_the_page():
    page = _page(summary="A<script>alert(1)</script>B<img src=x onerror=alert(2)>C &lt;script&gt;alert(3)")
    assert "alert(1)" not in page and "onerror" not in page
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(3)" in page


def test_only_web_links_are_kept():
    assert 'href="#"' in _page(url="javascript:alert(1)")
    assert 'href="https://x.example/a?b=1&amp;c=2"' in _page(url="https://x.example/a?b=1&c=2")
    assert 'href="&quot;' not in _page(url='https://x.example/"onclick="x')


def test_terms_are_still_linked_and_the_rest_escaped():
    out, _, terms = rss.add_term_links_html("MFA <b> & 釣魚", set())
    assert terms and 'class="term-link"' in out
    assert "&lt;b&gt; &amp;" in out
