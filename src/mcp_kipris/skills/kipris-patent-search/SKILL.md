---
name: kipris-patent-search
description: Choose and combine the mcp-kipris tools to search Korean and foreign patents and utility models on KIPRIS, and avoid known pitfalls such as pagination limits, applicant vs. right-holder confusion, and the unauthorized trademark search.
---

# KIPRIS patent search

Guidance for using the tools served by this MCP server. All tools wrap the Korean
Intellectual Property Rights Information Service (KIPRIS) API.

## Pick the tool by what you already have

| You have | Use | Notes |
|---|---|---|
| Keywords | `patent_free_search` | Optional filters: `applicant`, `application_date`, `open_date`, `register_date` |
| Words inside the abstract | `abstract_search` | `astrt_cont` is the search text |
| An IPC code | `ipc_search` | `ipc_number`; same filters as free search |
| An applicant (출원인) | `patent_applicant_search` | Company or person who filed |
| A right holder (권리자) | `patent_righter_search` | Distinct from the applicant; ownership may have been transferred |
| An agent (대리인) | `agent_search` | `agent` is the agent name |
| An application number | `patent_application_number_search` | Basic bibliographic hit list |
| An application number, want a brief record | `patent_summary_search` | Summary for one application |
| An application number, want full detail | `patent_detail_search` | Optional `fields` limits the returned columns |
| An application number, advanced service | `patent_advanced_search` | `patent_search` is a deprecated alias of this tool; do not use it |

Foreign patents (US, EP, WO, JP, PJ, CP, CN, TW, RU, CO, SE, ES, IL):

| You have | Use |
|---|---|
| Keywords | `foreign_patent_free_search` |
| An applicant | `foreign_patent_applicant_search` |
| An application number | `foreign_patent_application_number_search` |
| A PCT international application number | `foreign_international_application_number_search` |
| A PCT international publication number | `foreign_international_open_number_search` |

Foreign tools paginate with `current_page`, not `docs_start`.

## Typical workflows

1. **Find, then drill down.** Start with `patent_free_search` or
   `patent_applicant_search`, take an application number from the result, then call
   `patent_summary_search` or `patent_detail_search` for that one record.
2. **Narrow a broad keyword.** Add `applicant` and a date range to
   `patent_free_search` instead of paging through a huge result.
3. **Ownership questions.** Search by applicant *and* by right holder. They can
   differ after an assignment.

## Dates

`application_date`, `open_date` and `register_date` accept a single date
(`YYYYMMDD`) or a range (`YYYYMMDD~YYYYMMDD`).

## Pagination limits (read before paging)

- `patent_free_search` receives a fixed batch from KIPRIS that ignores the requested
  row count. `docs_start` is a 1-based offset **inside that batch**, so you cannot
  page past the rows KIPRIS returned. The response header states how many rows came
  back. To see different results, change the query or add filters rather than
  increasing `docs_start`.
- The response does not include a true total match count for that tool. Do not
  report the returned count as the total number of matching patents.
- `ipc_search`, `abstract_search`, `agent_search` and `trademark_search` turn
  `docs_start` into a page number (`(docs_start - 1) // docs_count + 1`). Use
  `docs_start = 1 + k * docs_count` for page `k + 1`; any other value silently
  returns the page that contains it (for example `docs_start=5` with
  `docs_count=10` returns page 1).

## Input constraints

- `patent_detail_search`: `application_number` must be digits only, without
  hyphens (for example `1020230045678`).
- Foreign tools: `collection_values` selects the country collection and defaults
  to `US`. Pass `EP`, `WO`, `JP`, `CN` and so on to search other jurisdictions.

## Known limitation: trademark search

`trademark_search` currently fails with KIPRIS result code 31 (`DEADLINE_EXPIRED`)
for every query when the API key is not authorized for the trademark service.
Treat that error as an authorization problem, not as "no results", and do not retry
in a loop. See https://github.com/nuri428/mcp_kipris/issues/9.

## Reading results

- Results are markdown tables. KIPRIS separates multiple applicants or inventors
  with a literal `|`; the server rewrites it as `/` so the table stays aligned.
- A field KIPRIS did not send (for example `openDate` before publication) appears
  as an empty cell, not as an error.
