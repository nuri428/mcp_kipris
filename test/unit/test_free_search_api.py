"""PatentFreeSearchAPI request parameters and total-count parsing (issue #10)."""

import asyncio

import pytest

from mcp_kipris.kipris.api.korean.free_search_api import PatentFreeSearchAPI

pytestmark = pytest.mark.unit

_ITEMS = [{"ApplicationNumber": "1020230000001"}, {"ApplicationNumber": "1020230000002"}]


def _live_shaped_response(total="405487", items=None):
    """Shape observed live: the total sits beside the items, not at response.count."""
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": ""},
            "body": {"items": {"PatentUtilityInfo": _ITEMS if items is None else items, "TotalSearchCount": total}},
        }
    }


def test_sync_search_sends_docs_start_and_docs_count(monkeypatch):
    api = PatentFreeSearchAPI(api_key="test-key")
    captured = {}

    def _fake_sync_call(**params):
        captured.update(params)
        return _live_shaped_response()

    monkeypatch.setattr(api, "sync_call", _fake_sync_call)

    api.sync_search(word="배터리", docs_start=6, docs_count=5)

    assert captured["docs_start"] == "6"
    assert captured["docs_count"] == "5"
    # pageNo / numOfRows are ignored by freeSearchInfo and must not be sent.
    assert "page_no" not in captured
    assert "num_of_rows" not in captured


def test_async_search_sends_docs_start_and_docs_count(monkeypatch):
    api = PatentFreeSearchAPI(api_key="test-key")
    captured = {}

    async def _fake_async_call(**params):
        captured.update(params)
        return _live_shaped_response()

    monkeypatch.setattr(api, "async_call", _fake_async_call)

    asyncio.run(api.async_search(word="배터리", docs_start=11, docs_count=10))

    assert captured["docs_start"] == "11"
    assert captured["docs_count"] == "10"
    assert "page_no" not in captured
    assert "num_of_rows" not in captured


def test_total_count_is_read_from_the_items_block():
    api = PatentFreeSearchAPI(api_key="test-key")

    frame = api.parse_response(_live_shaped_response(total="405487"))

    assert len(frame) == 2
    assert frame.attrs["total_count"] == 405487
    assert frame.attrs["total_count_is_reported"] is True


def test_total_count_falls_back_to_row_count_when_missing():
    api = PatentFreeSearchAPI(api_key="test-key")
    response = _live_shaped_response()
    del response["response"]["body"]["items"]["TotalSearchCount"]

    frame = api.parse_response(response)

    assert frame.attrs["total_count"] == 2
    assert frame.attrs["total_count_is_reported"] is False


def test_single_item_response_is_wrapped_into_one_row():
    api = PatentFreeSearchAPI(api_key="test-key")

    frame = api.parse_response(_live_shaped_response(total="1", items={"ApplicationNumber": "1020230000009"}))

    assert len(frame) == 1
    assert frame.attrs["total_count"] == 1
