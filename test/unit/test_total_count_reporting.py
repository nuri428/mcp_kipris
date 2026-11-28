"""Total-match-count reporting for the legacy ``patUtiModInfoSearchSevice`` tools (issue #10).

Live probing showed these endpoints DO report a total, at
``response.body.items.TotalSearchCount`` (not at ``response.count`` like the
getAdvancedSearch family), so applicant / righter / application-number search
can say how many patents matched instead of claiming no total exists.

The "no total" note stays as the fallback for a response that carries no
count, so the tools never present ``len(rows)`` as a fabricated total.
"""

import asyncio

import pandas as pd
import pytest

from mcp_kipris.kipris.api.abs_class import ABSKiprisAPI
from mcp_kipris.kipris.tools.korean.applicant_search_tool import PatentApplicantSearchTool
from mcp_kipris.kipris.tools.korean.application_number_search_tool import PatentApplicationNumberSearchTool
from mcp_kipris.kipris.tools.korean.righter_search_tool import PatentRighterSearchTool

pytestmark = pytest.mark.unit

NO_TOTAL_NOTE = "totalCount를 제공하지 않아"

TOOLS = [
    pytest.param(PatentApplicantSearchTool, {"applicant": "삼성전자", "docs_count": 1}, id="applicant"),
    pytest.param(PatentRighterSearchTool, {"righter_name": "삼성전자", "docs_count": 1}, id="righter"),
    pytest.param(PatentApplicationNumberSearchTool, {"application_number": "1020230000001"}, id="application_number"),
]


def _frame(rows=1, total=None, reported=True):
    frame = pd.DataFrame(
        [
            {
                "ApplicationNumber": f"1020230{i:06d}",
                "ApplicationDate": "20230101",
                "InventionName": "테스트 발명",
                "Applicant": "삼성전자",
                "RegistrationStatus": "등록",
            }
            for i in range(rows)
        ]
    )
    if total is not None:
        frame.attrs["total_count"] = total
        frame.attrs["total_count_is_reported"] = reported
    return frame


@pytest.mark.parametrize("tool_class, args", TOOLS)
def test_reported_total_is_shown_and_the_no_total_note_is_dropped(monkeypatch, tool_class, args):
    tool = tool_class()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _frame(1, total=327245))

    text = tool.run_tool(args)[0].text

    assert "총 검색결과: 327245건" in text
    assert NO_TOTAL_NOTE not in text


@pytest.mark.parametrize("tool_class, args", TOOLS)
def test_async_path_shows_the_reported_total(monkeypatch, tool_class, args):
    tool = tool_class()

    async def _fake_async_search(**kwargs):
        return _frame(1, total=172449)

    monkeypatch.setattr(tool.api, "async_search", _fake_async_search)

    text = asyncio.run(tool.run_tool_async(args))[0].text

    assert "총 검색결과: 172449건" in text


@pytest.mark.parametrize("tool_class, args", TOOLS)
def test_empty_page_still_reports_the_reported_total(monkeypatch, tool_class, args):
    tool = tool_class()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _frame(0, total=42))

    text = tool.run_tool(args)[0].text

    assert "총 검색결과: 42건" in text


@pytest.mark.parametrize("tool_class, args", TOOLS)
def test_unreported_total_is_never_fabricated_from_the_row_count(monkeypatch, tool_class, args):
    """When KIPRIS sent no count, `total_count` is only the row-count fallback."""
    tool = tool_class()
    monkeypatch.setattr(tool.api, "sync_search", lambda **kwargs: _frame(1, total=1, reported=False))

    text = tool.run_tool(args)[0].text

    assert "총 검색결과" not in text
    assert NO_TOTAL_NOTE in text


class _Api(ABSKiprisAPI):
    def __init__(self):
        super().__init__(api_key="test-key")
        self.KEY_STRING = "response.body.items.item"


def _response(**extra):
    response = {
        "response": {
            "header": {"resultCode": "00", "resultMsg": ""},
            "body": {"items": {"item": [{"a": 1}, {"a": 2}]}},
        }
    }
    return {**response, **extra}


def test_base_parser_marks_a_count_block_total_as_reported():
    response = _response(count={"totalCount": "250"})
    response["response"]["count"] = {"totalCount": "250"}

    frame = _Api().parse_response(response)

    assert frame.attrs["total_count"] == 250
    assert frame.attrs["total_count_is_reported"] is True


def test_base_parser_falls_back_to_the_items_total():
    response = _response()
    response["response"]["body"]["items"]["TotalSearchCount"] = "99"

    frame = _Api().parse_response(response)

    assert frame.attrs["total_count"] == 99
    assert frame.attrs["total_count_is_reported"] is True


def test_base_parser_marks_a_missing_total_as_unreported():
    frame = _Api().parse_response(_response())

    assert frame.attrs["total_count"] == 2  # row-count fallback
    assert frame.attrs["total_count_is_reported"] is False


def test_a_garbled_total_is_unreported_not_a_crash():
    response = _response()
    response["response"]["body"]["items"]["TotalSearchCount"] = "n/a"

    frame = _Api().parse_response(response)

    assert frame.attrs["total_count_is_reported"] is False
