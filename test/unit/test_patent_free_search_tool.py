"""patent_free_search paging and total-count behavior (issue #10).

History: the API layer used to send ``pageNo``/``numOfRows``, which the
``freeSearchInfo`` endpoint ignores, so KIPRIS always answered with a fixed
batch of 30 rows. The tool compensated by slicing that batch client-side and
told users they could not page past it. Live probing showed the endpoint
actually takes ``docsStart``/``docsCount`` and reports the real total in
``response.body.items.TotalSearchCount``. The tool now passes those straight
through and reports the real total.
"""

import asyncio

import pandas as pd
import pytest

from mcp_kipris.kipris.tools.korean.patent_free_search_tool import PatentFreeSearchTool

pytestmark = pytest.mark.unit


def _mock_response(row_count=1, total=None, first_index=0, reported=True):
    rows = [
        {
            "ApplicationNumber": f"1020230{first_index + i:06d}",
            "ApplicationDate": "20230101",
            "InventionName": "테스트 발명",
            "Applicant": "삼성전자",
        }
        for i in range(row_count)
    ]
    frame = pd.DataFrame(rows)
    frame.attrs["total_count"] = row_count if total is None else total
    frame.attrs["total_count_is_reported"] = reported
    return frame


def test_run_tool_passes_docs_start_and_docs_count_straight_to_the_api(monkeypatch):
    tool = PatentFreeSearchTool()
    captured = {}

    def _fake_sync_search(**kwargs):
        captured.update(kwargs)
        return _mock_response()

    monkeypatch.setattr(tool.api, "sync_search", _fake_sync_search)

    tool.run_tool({"word": "반도체", "docs_count": 5, "docs_start": 6})

    assert captured["docs_start"] == 6
    assert captured["docs_count"] == 5
    assert "page_no" not in captured
    assert "num_of_rows" not in captured


def test_run_tool_does_not_slice_the_page_client_side(monkeypatch):
    # KIPRIS already returned the requested page (docs_start=6, 5 rows). The old
    # client-side slice would have dropped all of it (offset 5 into 5 rows).
    tool = PatentFreeSearchTool()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _mock_response(5, total=405487, first_index=5))

    text = tool.run_tool({"word": "반도체", "docs_count": 5, "docs_start": 6})[0].text

    for index in range(5, 10):
        assert f"1020230{index:06d}" in text


def test_run_tool_reports_the_real_total_and_page_position(monkeypatch):
    tool = PatentFreeSearchTool()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _mock_response(5, total=405487))

    text = tool.run_tool({"word": "반도체", "docs_count": 5, "docs_start": 6})[0].text

    assert "총 검색결과: 405487건" in text
    assert "표시: 5건" in text
    assert "시작 위치: 6" in text
    # The obsolete "fixed batch" disclaimer must be gone.
    assert "고정된 배치" not in text
    assert "조회할 수 없습니다" not in text


def test_run_tool_reports_total_when_the_page_is_empty(monkeypatch):
    # e.g. docs_start beyond the last match: no rows, but the total is still known.
    tool = PatentFreeSearchTool()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _mock_response(0, total=42))

    text = tool.run_tool({"word": "반도체", "docs_start": 100})[0].text

    assert "there is no result" in text
    assert "총 검색결과: 42건" in text


def test_run_tool_async_uses_the_same_parameters(monkeypatch):
    tool = PatentFreeSearchTool()
    captured = {}

    async def _fake_async_search(**kwargs):
        captured.update(kwargs)
        return _mock_response(5, total=99)

    monkeypatch.setattr(tool.api, "async_search", _fake_async_search)

    text = asyncio.run(tool.run_tool_async({"word": "반도체", "docs_count": 5, "docs_start": 11}))[0].text

    assert captured["docs_start"] == 11
    assert captured["docs_count"] == 5
    assert "page_no" not in captured
    assert "총 검색결과: 99건" in text


def test_filters_are_still_forwarded(monkeypatch):
    tool = PatentFreeSearchTool()
    captured = {}

    def _fake_sync_search(**kwargs):
        captured.update(kwargs)
        return _mock_response()

    monkeypatch.setattr(tool.api, "sync_search", _fake_sync_search)

    tool.run_tool({"word": "반도체", "applicant": "삼성전자", "open_date": "20260701~20260731"})

    assert captured["applicant"] == "삼성전자"
    assert captured["open_date"] == "20260701~20260731"


def test_run_tool_never_fabricates_a_total_when_kipris_sent_none(monkeypatch):
    tool = PatentFreeSearchTool()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _mock_response(3, reported=False))

    text = tool.run_tool({"word": "반도체"})[0].text

    assert "총 검색결과" not in text
    assert "전체 검색결과 수는 확인할 수 없습니다" in text
