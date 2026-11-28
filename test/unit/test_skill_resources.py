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


@pytest.fixture
def isolated_skills_root(tmp_path, monkeypatch):
    """Point discovery at a temp tree and restore the cache afterwards."""
    monkeypatch.setattr(skills, "SKILLS_ROOT", tmp_path)
    skills._discover_skill_files.cache_clear()
    yield tmp_path
    skills._discover_skill_files.cache_clear()


def _write_skill(root, directory, text, extra=None):
    skill_dir = root / directory
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
    for relative, content in (extra or {}).items():
        target = skill_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def test_missing_skills_directory_yields_no_resources(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "SKILLS_ROOT", tmp_path / "does-not-exist")
    skills._discover_skill_files.cache_clear()
    try:
        assert skills.list_skill_resources() == []
    finally:
        skills._discover_skill_files.cache_clear()


def test_skill_without_frontmatter_falls_back_to_directory_name(isolated_skills_root):
    _write_skill(isolated_skills_root, "plain-skill", "# no frontmatter here\n")

    (entry,) = skills.list_skill_resources()

    assert str(entry.uri) == "skill://plain-skill/SKILL.md"
    assert entry.name == "plain-skill"
    assert entry.description is None


def test_unterminated_frontmatter_is_ignored(isolated_skills_root):
    _write_skill(isolated_skills_root, "broken-skill", "---\nname: x\ndescription: never closed\n")

    (entry,) = skills.list_skill_resources()

    assert entry.name == "broken-skill"
    assert entry.description is None


def test_nested_files_get_relative_uris_and_mime_types(isolated_skills_root):
    _write_skill(
        isolated_skills_root,
        "docs-skill",
        "---\nname: docs-skill\ndescription: d\n---\nbody\n",
        extra={"references/GUIDE.md": "guide", "data/table.csv": "a,b"},
    )

    by_uri = {str(r.uri): r for r in skills.list_skill_resources()}

    assert set(by_uri) == {
        "skill://docs-skill/SKILL.md",
        "skill://docs-skill/references/GUIDE.md",
        "skill://docs-skill/data/table.csv",
    }
    assert by_uri["skill://docs-skill/references/GUIDE.md"].name == "references/GUIDE.md"
    assert by_uri["skill://docs-skill/data/table.csv"].mimeType == "text/csv"
    assert skills.read_skill_resource("skill://docs-skill/references/GUIDE.md").content == "guide"


def test_directories_without_skill_md_are_not_skills(isolated_skills_root):
    (isolated_skills_root / "not-a-skill").mkdir()
    (isolated_skills_root / "not-a-skill" / "notes.md").write_text("x", encoding="utf-8")

    assert skills.list_skill_resources() == []


def test_listing_is_sorted_across_multiple_skills(isolated_skills_root):
    for name in ("zeta-skill", "alpha-skill", "mid-skill"):
        _write_skill(isolated_skills_root, name, f"---\nname: {name}\ndescription: d\n---\n")

    uris = [str(r.uri) for r in skills.list_skill_resources()]

    assert uris == [f"skill://{n}/SKILL.md" for n in ("alpha-skill", "mid-skill", "zeta-skill")]


def test_file_content_is_read_fresh_but_discovery_is_cached(isolated_skills_root):
    _write_skill(isolated_skills_root, "live-skill", "---\nname: live-skill\ndescription: d\n---\nv1\n")
    uri = "skill://live-skill/SKILL.md"
    assert "v1" in skills.read_skill_resource(uri).content

    (isolated_skills_root / "live-skill" / "SKILL.md").write_text(
        "---\nname: live-skill\ndescription: d\n---\nv2\n", encoding="utf-8"
    )
    assert "v2" in skills.read_skill_resource(uri).content  # content not cached

    (isolated_skills_root / "live-skill" / "late.md").write_text("late", encoding="utf-8")
    with pytest.raises(ValueError):  # discovery is cached, so a new file is not listed yet
        skills.read_skill_resource("skill://live-skill/late.md")
    skills._discover_skill_files.cache_clear()
    assert skills.read_skill_resource("skill://live-skill/late.md").content == "late"


def test_hidden_files_are_not_listed(isolated_skills_root):
    _write_skill(
        isolated_skills_root,
        "tidy-skill",
        "---\nname: tidy-skill\ndescription: d\n---\n",
        extra={".DS_Store": "\x00junk", "refs/.hidden.md": "x", "refs/ok.md": "ok"},
    )

    uris = {str(r.uri) for r in skills.list_skill_resources()}

    assert uris == {"skill://tidy-skill/SKILL.md", "skill://tidy-skill/refs/ok.md"}


def test_every_listed_uri_reads_back_even_when_it_needs_percent_encoding(isolated_skills_root):
    _write_skill(
        isolated_skills_root,
        "enc-skill",
        "---\nname: enc-skill\ndescription: d\n---\n",
        extra={"refs/ref notes.md": "spaced", "refs/\ud55c\uae00.md": "korean"},
    )

    listed = [str(r.uri) for r in skills.list_skill_resources()]

    assert any("ref%20notes.md" in uri for uri in listed)
    for uri in listed:
        assert skills.read_skill_resource(uri).content


def test_binary_files_are_returned_as_bytes(isolated_skills_root):
    _write_skill(isolated_skills_root, "bin-skill", "---\nname: bin-skill\ndescription: d\n---\n")
    (isolated_skills_root / "bin-skill" / "logo.png").write_bytes(b"\x89PNG\xff\xfe")

    contents = skills.read_skill_resource("skill://bin-skill/logo.png")

    assert contents.content == b"\x89PNG\xff\xfe"
    assert contents.mime_type == "image/png"


def test_unknown_resource_raises_the_dedicated_exception():
    with pytest.raises(skills.SkillNotFound):
        skills.read_skill_resource("skill://kipris-patent-search/missing.md")


@pytest.mark.parametrize("module_path", ["mcp_kipris.server", "mcp_kipris.sse_server"])
def test_skill_only_names_real_tools_and_parameters(module_path):
    """Every `snake_case` identifier in SKILL.md must be a tool or a schema property.

    Catches stale names after a tool or parameter is renamed or removed.
    """
    handlers = importlib.import_module(module_path).tool_handlers
    known = set(handlers)
    for handler in handlers.values():
        known.update(handler.get_tool_description().inputSchema.get("properties", {}))
    text = skills.read_skill_resource(SKILL_URI).content
    code_spans = re.findall(r"`([^`]+)`", text)
    identifiers = {m for span in code_spans for m in re.findall(r"[a-z]+(?:_[a-z]+)+", span)}

    assert sorted(identifiers - known) == []
