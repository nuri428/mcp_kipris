"""Tests for serving the bundled KIPRIS skill as MCP resources.

The "Skills over MCP" extension (io.modelcontextprotocol/skills) needs
`skills/list` / `skills/get`, which the pinned `mcp` SDK cannot dispatch. We
therefore use the spec-sanctioned fallback: skill files are plain resources
under `skill://` and the server `instructions` point at the entry URI.
"""

import asyncio
import importlib
import re

import pytest

from mcp_kipris.kipris import skills

pytestmark = pytest.mark.unit

SKILL_URI = "skill://kipris-patent-search/SKILL.md"


def _frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def test_lists_the_skill_entry_resource():
    resources = skills.list_skill_resources()

    by_uri = {str(r.uri): r for r in resources}
    assert SKILL_URI in by_uri
    entry = by_uri[SKILL_URI]
    assert entry.mimeType == "text/markdown"
    assert entry.name == "kipris-patent-search"
    assert entry.description


def test_listing_is_deterministic_and_unique():
    uris = [str(r.uri) for r in skills.list_skill_resources()]

    assert uris == sorted(uris)
    assert len(uris) == len(set(uris))


def test_skill_md_frontmatter_matches_agent_skills_rules():
    content = skills.read_skill_resource(SKILL_URI).content
    fields = _frontmatter(content)

    # Spec: final URI path segment MUST equal frontmatter `name`.
    assert fields["name"] == "kipris-patent-search"
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fields["name"]) and len(fields["name"]) <= 64
    assert 0 < len(fields["description"]) <= 1024


def test_listed_description_comes_from_frontmatter():
    entry = next(r for r in skills.list_skill_resources() if str(r.uri) == SKILL_URI)

    # Hard-coded prefix on purpose: comparing against a second copy of the
    # parser would only test the parser against itself.
    assert entry.description.startswith("Choose and combine the mcp-kipris tools")
    assert not entry.description.startswith((">", "|", '"', "'"))


def test_frontmatter_is_flat_so_the_simple_parser_is_valid():
    lines = skills.read_skill_resource(SKILL_URI).content.split("---")[1].strip().splitlines()

    # The server parses frontmatter with a flat `key: value` reader; folded
    # (`>`), literal (`|`) or indented continuation lines would be mis-listed.
    assert all(re.match(r"^[a-z-]+: \S", line) for line in lines)


def test_every_listed_resource_is_readable():
    for resource in skills.list_skill_resources():
        contents = skills.read_skill_resource(str(resource.uri))
        assert contents.content
        assert contents.mime_type == resource.mimeType


@pytest.mark.parametrize("module_path", ["mcp_kipris.server", "mcp_kipris.sse_server"])
def test_skill_documents_every_registered_tool(module_path):
    handlers = importlib.import_module(module_path).tool_handlers
    text = skills.read_skill_resource(SKILL_URI).content

    # Backticked match: a bare substring would let `patent_free_search` be
    # satisfied by `foreign_patent_free_search`.
    undocumented = [name for name in handlers if f"`{name}`" not in text]
    assert undocumented == []


@pytest.mark.parametrize(
    "uri",
    [
        "skill://kipris-patent-search/../../server.py",
        "skill://kipris-patent-search/%2e%2e/server.py",
        "skill://kipris-patent-search/nope.md",
        "skill://other-skill/SKILL.md",
        "file:///etc/passwd",
        "skill://kipris-patent-search/SKILL.md?x=1",
        "",
    ],
)
def test_unknown_or_traversal_uris_are_rejected(uri):
    with pytest.raises(ValueError):
        skills.read_skill_resource(uri)


def test_instructions_point_at_the_entry_uri():
    assert SKILL_URI in skills.SKILL_INSTRUCTIONS


@pytest.mark.parametrize("module_path", ["mcp_kipris.server", "mcp_kipris.sse_server"])
def test_both_servers_expose_skill_resources(module_path):
    from mcp import types

    module = importlib.import_module(module_path)

    assert SKILL_URI in module.app.instructions
    assert types.ListResourcesRequest in module.app.request_handlers
    assert types.ReadResourceRequest in module.app.request_handlers

    listed = asyncio.run(module.app.request_handlers[types.ListResourcesRequest](None))
    assert SKILL_URI in {str(r.uri) for r in listed.root.resources}


def _read_through_server(module_path, uri):
    """Drive the real ReadResourceRequest -> AnyUrl -> handler path."""
    from mcp import types

    module = importlib.import_module(module_path)
    request = types.ReadResourceRequest(method="resources/read", params=types.ReadResourceRequestParams(uri=uri))
    return asyncio.run(module.app.request_handlers[types.ReadResourceRequest](request))


@pytest.mark.parametrize("module_path", ["mcp_kipris.server", "mcp_kipris.sse_server"])
def test_read_request_returns_markdown_through_the_server(module_path):
    result = _read_through_server(module_path, SKILL_URI)

    content = result.root.contents[0]
    assert content.mimeType == "text/markdown"
    assert "kipris-patent-search" in content.text


@pytest.mark.parametrize(
    "uri",
    [
        "skill://kipris-patent-search/../../server.py",
        "skill://kipris-patent-search/%2e%2e/server.py",
        "skill://kipris-patent-search/missing.md",
    ],
)
def test_unknown_resource_uses_the_mcp_not_found_code(uri):
    from mcp.shared.exceptions import McpError

    with pytest.raises(McpError) as excinfo:
        _read_through_server("mcp_kipris.server", uri)

    assert excinfo.value.error.code == -32002


def test_discovery_is_cached_but_content_is_not_stale_shaped():
    first = skills.list_skill_resources()
    second = skills.list_skill_resources()

    assert [str(r.uri) for r in first] == [str(r.uri) for r in second]
    assert skills._discover_skill_files() is skills._discover_skill_files()
