"""網頁標題、簡介和轉貼設定要看得出當期重點。"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("generate_rss", ROOT / "scripts" / "generate_rss.py")
rss = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rss)


def _report(*titles, **extra):
    return {
        "title": "資安週報 2026/12/21 - 2026/12/27",
        "report_id": "SEC-WEEKLY-TEST",
        "summary": {"total_events": len(titles), "total_vulnerabilities": 2},
        "events": [{"title": t, "summary": ""} for t in titles],
        **extra,
    }


def test_title_leads_with_the_first_event():
    title, description = rss.share_text(_report("甲公司遭入侵", "乙銀行暫停網銀"))
    assert title == "甲公司遭入侵｜資安週報 2026/12/21 - 12/27"
    assert description == "本期重點：甲公司遭入侵；乙銀行暫停網銀。"


def test_year_is_kept_when_the_issue_crosses_new_year():
    report = _report("甲公司遭入侵", title="資安週報 2026/12/28 - 2027/01/03")
    assert rss.share_text(report)[0].endswith("資安週報 2026/12/28 - 2027/01/03")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("甲公司遭入侵", "甲公司遭入侵"),
        ("甲平台（CVE-2026-1，CVSS 9.8）遭積極利用", "甲平台遭積極利用"),
        ("Fairlife（飲料品牌）Nutanix 系統遭加密", "Fairlife Nutanix 系統遭加密"),
        (
            "一週內至少9家上市櫃公司公告資安事件，有員工、會員或經銷商資料遭存取",
            "一週內至少9家上市櫃公司公告資安事件",
        ),
    ],
)
def test_clip_only_removes_from_the_original(title, expected):
    assert rss.clip_headline(title) == expected


def test_clip_does_not_leave_only_a_product_name():
    clipped = rss.clip_headline("Contoso Gateway CVE-2026-1：未經驗證的攻擊者可取得完整的系統管理權限並長期潛伏")
    assert "未經驗證" in clipped and clipped.endswith("…")


def test_untitled_events_fall_back_to_the_issue_dates():
    title, description = rss.share_text(_report("", None))
    assert title == "資安週報 2026/12/21 - 12/27"
    assert "2 則資安事件" in description


def test_share_tags_are_escaped():
    page = rss.generate_report_html(_report('甲"公司<b>遭入侵'))
    assert '<meta property="og:title" content="甲&quot;公司&lt;b&gt;遭入侵｜' in page
    assert 'content="https://glossary.astroicers.link/assets/og-weekly.png"' in page
    assert "/weekly/reports/SEC-WEEKLY-TEST.html" in page


def test_every_published_issue_has_its_own_title_and_description():
    texts = []
    for path in sorted((ROOT / "output" / "reports").glob("SEC-WEEKLY-*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        rss.normalize_report(report, path.stem)
        texts.append(rss.share_text(report))
    titles, descriptions = zip(*texts, strict=True)
    assert len(set(titles)) == len(set(descriptions)) == len(texts)
    assert all(rss.text_width(t.split("｜")[0]) <= 30 for t in titles)
