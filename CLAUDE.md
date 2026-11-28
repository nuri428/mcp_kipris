# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

MCP KIPRIS is a Model Context Protocol (MCP) server that wraps the Korean Intellectual Property Rights Information Service (KIPRIS) API, enabling AI assistants like Claude to search Korean and foreign patents.

## Environment Setup

```bash
# Required environment variable
export KIPRIS_API_KEY="your_api_key"

# Install dependencies
uv sync
```

Python 3.11+ required. Uses `uv` for dependencies and `ruff` for formatting/linting.

## Running the Server

```bash
# stdio mode (for MCP clients like Claude Desktop)
uv run python -m mcp_kipris.server

# HTTP/SSE mode
uv run python -m mcp_kipris.sse_server --http --port 6274 --host 0.0.0.0

# Via mcpo proxy (stdio → HTTP bridge)
uvx mcpo --port 6274 -- uv run python -m mcp_kipris.server

# Docker SSE server
bash sse_server_build.sh
```

## Running Tests

`test/unit/` is fully mocked (no network access, no `KIPRIS_API_KEY` required). The rest of `test/` makes live API calls and requires a valid `KIPRIS_API_KEY`.

```bash
# Mocked unit tests only — no API key needed
pytest test/unit -v

# Everything except live-API integration tests (what CI's `unit` job runs)
pytest test/ -m "not integration" -v

# Live-API tests only (what CI's `integration` job runs — needs a real KIPRIS_API_KEY)
pytest test/ -m integration -v
```

Any test outside `test/unit/` that calls the live API must carry `@pytest.mark.integration`; `test_marker_partition.py` fails otherwise. Most `test/test_*.py` files at the top level are manual scripts with no `test_` functions, so pytest collects nothing from them.

## Linting and Formatting

```bash
ruff check src/ test/
ruff format src/ test/
```

## CI/CD

- `.github/workflows/test.yml`: the `unit` job (Python 3.11 and 3.12) runs ruff on `src/` and `test/` plus the mocked tests, with no secrets, so it also works on fork PRs. The `integration` job runs the live-API tests with `secrets.KIPRIS_API_KEY`, on Python 3.12 only, and is skipped for fork PRs.
- `package-smoke` job (same file): builds the sdist and wheel like the release does, installs the wheel with plain pip into a fresh venv (ignoring `uv.lock`) and runs `scripts/smoke_installed.py`. It exists because `mcp` 2.x broke every fresh install while CI, which installs from `uv.lock`, stayed green; keep `mcp[cli]` bounded below 2 until the server is ported (`test_dependency_bounds.py` enforces it). Releases run this job too.
- `.github/workflows/publish.yml`: pushing a `v*.*.*` tag runs the `unit` job first (`skip-integration: true`), and only then builds and publishes to PyPI and creates the GitHub release.
- `.github/workflows/release.yml`: manual release (`workflow_dispatch` with `version` and `dry-run`). It validates the version and that `unit` passed on the commit, tags `main` with `GITHUB_TOKEN`, then starts `publish.yml` on the tag via `gh workflow run`. No PAT is used or needed: a tag pushed with `GITHUB_TOKEN` does not trigger other workflows, but `workflow_dispatch` is allowed. `publish.yml` refuses to run for anything but a `vX.Y.Z` tag.
- Never store a token as a repository secret *name*; put it in the value field. Secret names are visible to collaborators.
- Rotating the API key means updating the `KIPRIS_API_KEY` repository secret as well.

## Architecture

### Layers

Each tool is split into an API layer and a tool layer, with shared utilities alongside:

1. **API layer** (`src/mcp_kipris/kipris/api/`): Calls the KIPRIS HTTP API and parses XML responses into `pd.DataFrame`. All API classes extend `ABSKiprisAPI` which handles URL construction, `accessKey` injection, and async/sync call dispatch. Params are auto-converted to camelCase via `stringcase`.

2. **Tool layer** (`src/mcp_kipris/kipris/tools/`): Wraps the API layer as MCP tools. Each tool extends `ToolHandler` (`kipris/abc.py`) and must implement:
   - `get_tool_description()` → returns `mcp.types.Tool` with name, description, inputSchema, and metadata
   - `run_tool(args)` → sync execution, returns `Sequence[TextContent | ...]`
   - `run_tool_async(args)` → optional async execution using `asyncio.to_thread()`, tried first by `call_tool`. `ToolHandler` does not declare it, so it is called via duck typing, falling back to `run_tool` on `AttributeError`/`NotImplementedError`.

3. **Cross-cutting utilities** (`src/mcp_kipris/kipris/`): `rate_limiter.py` (token-bucket rate limiting for KIPRIS requests), `errors.py` (`KiprisApiError` / `KiprisErrorCode` structured exceptions), `logging_utils.py` (redacts sensitive data such as API keys from log output).

### Server Modes

- **`server.py`**: stdio-only MCP server using `mcp.server.stdio`
- **`sse_server.py`**: Starlette app supporting both SSE (`/sse`) and HTTP POST (`/messages/`) transports, plus a `/tools` JSON endpoint and `/.well-known/mcp` discovery endpoint. Uses uvicorn.

Both servers register all tool handlers at module level into a `tool_handlers` dict.

### Skill Resources (Skills over MCP, partial)

`kipris/skills.py` serves the bundled skill in `src/mcp_kipris/skills/<name>/` as plain MCP resources under `skill://<name>/<file>` (`resources/list` + `resources/read`), and `SKILL_INSTRUCTIONS` points at the entry URI from the server `instructions`. Both servers call `register_skill_resources(app)`.

The `io.modelcontextprotocol/skills` extension itself (`skills/list`, `skills/get`) is intentionally **not** declared: mcp 1.9.4 rejects unknown request methods during validation, and no released Python SDK (up to 2.3.0) implements it. Revisit once the SDK ships Skills support. When adding or renaming a tool, update `SKILL.md`; `test_skill_resources.py` fails if a registered tool is not mentioned there.

### Tool Organization

```
kipris/tools/
  korean/    # 11 tools: applicant, free, search (advanced + deprecated alias), righter,
             #   application_number, summary, detail, abstract, ipc, agent, trademark
  foreign/   # 5 tools: applicant, application_number, free, international_application_number, international_open_number
```

All tool classes are exported from `kipris/tools/__init__.py` with `Korean*` and `Foreign*` prefixes.

> `trademark_search` returns KIPRIS code 31 (`DEADLINE_EXPIRED`) for every query with this project's API key (likely not authorized for `trademarkInfoSearchService`), so its real output is unverified. See [issue #9](https://github.com/nuri428/mcp_kipris/issues/9).

### Adding a New Tool

1. Create an API class in `kipris/api/korean/` or `kipris/api/foreign/` extending `ABSKiprisAPI`
2. Create a tool class in `kipris/tools/korean/` or `kipris/tools/foreign/` extending `ToolHandler`
3. Export from `kipris/tools/__init__.py`
4. Register in both `server.py` and `sse_server.py` with `add_tool_handler()`

## Secrets

Never put a real `KIPRIS_API_KEY` in a tracked file: docs, tests, scripts, comments, fixtures or CI config. Keep it in the root `.env` (gitignored); use a placeholder like `<set in .env>` in documentation and `secrets.KIPRIS_API_KEY` in CI. `.dockerignore` keeps `.env` files out of image builds, because the Dockerfiles `COPY ./src/`. `test/unit/test_no_committed_secrets.py` fails if a key-like literal, or this machine's real key, appears in any tracked file; its messages print only paths, so run it before every commit. When scanning for secrets yourself, never echo a matched value or pass it through `sed`/`grep` output.

## Key Conventions

- All tool args are validated with Pydantic models (`BaseModel`) before use
- API responses are parsed into `pd.DataFrame`; tools render them with `ToolHandler.format_table()` (not raw `.to_markdown()`, which breaks on KIPRIS's literal `|` and newlines in fields) and pick summary columns with `ToolHandler.select_columns()` (KIPRIS omits fields instead of sending them empty)
- Python snake_case params are auto-converted to camelCase for KIPRIS (see API layer above)
- The `KIPRIS_API_KEY` env var is loaded via `python-dotenv` from a single `.env` at the **project root**. Do not create `src/.env`: `load_dotenv()` searches upward from the calling module, so `src/.env` would be found first and, with `override=True`, shadow the root file (a stale one once kept a revoked key alive). `test_no_committed_secrets.py` fails if it exists
