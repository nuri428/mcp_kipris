---
name: kipris-patent-search
description: Choose and combine the mcp-kipris tools to search Korean and foreign patents and utility models on KIPRIS, and avoid known pitfalls such as per-tool pagination and total-count differences, applicant vs. right-holder confusion, and the unauthorized trademark search.
---

# KIPRIS patent search

Guidance for using the tools served by this MCP server. All tools wrap the Korean
Intellectual Property Rights Information Service (KIPRIS) API. The notes below
describe what **these tools** do today, which is not always everything KIPRIS
itself can do.

## Pick the tool by what you already have

| You have | Use | Notes |
|---|---|---|
| Keywords | `patent_free_search` | Optional filters: `applicant`, `application_date`, `open_date`, `register_date` |
| Words inside the abstract | `abstract_search` | `astrt_cont` is the search text; same four filters |
| An IPC code | `ipc_search` | `ipc_number`; same four filters |
| An applicant (출원인) | `patent_applicant_search` | `applicant` is the name of whoever filed |
| A right holder (권리자) | `patent_righter_search` | `righter_name`; distinct from the applicant, ownership may have been transferred |
| An agent (대리인) | `agent_search` | `agent` is the agent name; same four filters |
| An application number | `patent_application_number_search` | Basic bibliographic hit list; hyphens are stripped for you |
| An application number, want status, dates and numbers | `patent_summary_search` | Returns every column KIPRIS sends (dates, publication/registration numbers, status, claim count, examiner). It does **not** return the applicant; hyphens are stripped for you |
| An application number, want the content | `patent_detail_search` | Returns only six columns by default (number, date, title, applicant, status, IPC). Pass `fields` to get more, such as abstract, claims, inventors or legal status; the schema lists the allowed names. Hyphens are stripped for you |
| An application number, advanced service | `patent_advanced_search` | Same four columns as `patent_application_number_search`. `patent_search` is a deprecated alias of this tool; do not use it |

Foreign patents:

| You have | Use | Argument |
|---|---|---|
| Keywords | `foreign_patent_free_search` | `word` |
| An applicant | `foreign_patent_applicant_search` | `applicant` |
| An application number | `foreign_patent_application_number_search` | `application_number` |
| A PCT international application number | `foreign_international_application_number_search` | `international_application_number` |
| A PCT international publication number | `foreign_international_open_number_search` | `international_open_number` |

Foreign tools paginate with `current_page`, not `docs_start`. Pick the jurisdiction
with `collection_values` (default `US`): `US`, `EP`, `WO`, `JP`, `PJ` (Japanese
English abstracts), `CP` (China), `CN` (English abstracts of Chinese patents), `TW`
(Taiwanese English abstracts), `RU`, `CO`, `SE`, `ES`, `IL`. For Chinese patents
use `CP`; `CN` only holds English abstracts.

## Typical workflows

1. **Find, then drill down.** Start with `patent_free_search` or
   `patent_applicant_search`, take an application number from the result, then call
   `patent_summary_search` or `patent_detail_search` for that one record.
2. **Narrow a broad keyword.** Add `applicant` and a date range to
   `patent_free_search` instead of paging through a huge result.
3. **"How many" questions.** Use `ipc_search`, `abstract_search` or `agent_search`
   with the date filters. They print the total match count; the other tools do not
   (see below).
4. **Ownership questions.** Search by applicant *and* by right holder. They can
   differ after an assignment.

## Dates

`application_date`, `open_date` and `register_date` accept a single date
(`YYYYMMDD`) or a range (`YYYYMMDD~YYYYMMDD`). They exist on `patent_free_search`,
`abstract_search`, `ipc_search` and `agent_search` only.

## Pagination and totals differ per tool

- Every Korean search tool except `patent_detail_search`, `patent_summary_search`,
  `patent_advanced_search` and its alias `patent_search` prints the total match count ("총 검색결과") when
  KIPRIS reports one. Use it to answer "how many patents match" questions, ideally
  with date or applicant filters to narrow the query. If a response has no such
  line, KIPRIS sent no count; never report the number of rows shown as the total.
- `patent_free_search`: `docs_start` is a 1-based record offset and `docs_count` the
  page size, so the next page is `docs_start + docs_count`.
- `ipc_search`, `abstract_search`, `agent_search`: `docs_start` is turned into a page
  number (`(docs_start - 1) // docs_count + 1`). Use `docs_start = 1 + k * docs_count`
  for page `k + 1`; any other value silently returns the page that contains it (for
  example `docs_start=5` with `docs_count=10` returns page 1).
- `patent_applicant_search`, `patent_righter_search`,
  `patent_application_number_search`: `docs_start` is passed to KIPRIS unchanged as
  the start position.
- Foreign tools (`current_page`) show **no** total count.
- `trademark_search` uses the same page-number conversion as `ipc_search`, but it has
  never been confirmed against a successful response (see below).

## Input constraints

- `patent_advanced_search` takes `application_number` as given, so pass digits only
  (for example `1020230045678`). The other application-number tools strip hyphens
  for you.

## Known limitation: trademark search

`trademark_search` currently fails for every query with KIPRIS result code 31 when
the API key is not authorized for the trademark service. The error text looks like
`KIPRIS API 오류: [31] ...`; match on `[31]`. Treat it as an authorization problem,
not as "no results", and do not retry in a loop. See
https://github.com/nuri428/mcp_kipris/issues/9.

## Reading results

- Results are markdown tables. KIPRIS separates multiple applicants or inventors
  with a literal `|`; the server rewrites it as `/` so the table stays aligned.
- For `patent_free_search`, `patent_applicant_search`, `abstract_search`,
  `ipc_search` and `agent_search`, a field KIPRIS did not send (for example
  `openDate` before publication) appears as an empty cell. Other tools may report an
  error instead, so an error on a record that is not yet published or registered
  does not necessarily mean the application number is wrong.
