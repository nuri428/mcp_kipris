"""Serve the bundled KIPRIS skill as plain MCP resources under ``skill://``.

The Skills-over-MCP extension (``io.modelcontextprotocol/skills``) requires the
``skills/list`` and ``skills/get`` methods, which the pinned ``mcp`` SDK rejects
during request validation. This module therefore uses the fallback the spec
allows: skill files are ordinary resources and the server ``instructions``
point at the entry URI ("Pointer from Server Instructions"). The extension is
deliberately *not* declared in the server capabilities.

Lookups go through an enumerated URI -> file map rather than joining
client-supplied paths, so path traversal is impossible by construction.
"""

from __future__ import annotations

import mimetypes
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from mcp import types
from mcp.types import ErrorData
from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.shared.exceptions import McpError
from pydantic import AnyUrl

SKILLS_ROOT = Path(__file__).resolve().parent.parent / "skills"
SKILL_ENTRY_FILE = "SKILL.md"
RESOURCE_NOT_FOUND = -32002  # MCP spec: resource not found
SKILL_SCHEME = "skill://"
ENTRY_SKILL_URI = f"{SKILL_SCHEME}kipris-patent-search/{SKILL_ENTRY_FILE}"

SKILL_INSTRUCTIONS = (
    "KIPRIS patent search server. Before choosing among the search tools, read the usage "
    f"guide at the resource {ENTRY_SKILL_URI} (resources/read). It explains which tool to use "
    "for each kind of input and the known pagination and trademark-search limitations."
)

_MIME_OVERRIDES = {".md": "text/markdown"}


class SkillNotFound(ValueError):
    """Raised when a URI does not name a bundled skill file."""


def _canonical_uri(uri: str) -> str:
    """Normalize ``uri`` the way the MCP layer does, so list and read keys always agree.

    Percent-encodes unsafe characters (``ref notes.md`` -> ``ref%20notes.md``) and
    collapses ``..`` segments, so a listed URI can always be read back verbatim.
    """
    try:
        return str(AnyUrl(str(uri)))
    except ValueError as exc:
        raise SkillNotFound(f"Unknown resource: {uri}") from exc


@dataclass(frozen=True)
class SkillFile:
    uri: str
    path: Path
    mime_type: str
    name: str
    description: str | None


def _mime_type(path: Path) -> str:
    override = _MIME_OVERRIDES.get(path.suffix.lower())
    if override:
        return override
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def _frontmatter(text: str) -> dict[str, str]:
    """Parse the flat ``key: value`` YAML frontmatter used by SKILL.md files."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end == -1:
        return {}
    fields: dict[str, str] = {}
    for line in text[4:end].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            fields[key.strip()] = value.strip()
    return fields


def _entry_metadata(skill_md: Path) -> tuple[str, str | None]:
    fields = _frontmatter(skill_md.read_text(encoding="utf-8"))
    return fields.get("name", skill_md.parent.name), fields.get("description")


@lru_cache(maxsize=1)
def _discover_skill_files() -> Mapping[str, SkillFile]:
    """Map every file of every bundled skill to its ``skill://`` URI.

    Cached: the bundled skills are package data and do not change at runtime.
    File *content* is still read on every request. Tests that point ``SKILLS_ROOT``
    elsewhere must call ``_discover_skill_files.cache_clear()``.
    """
    if not SKILLS_ROOT.is_dir():
        return MappingProxyType({})

    files: dict[str, SkillFile] = {}
    for skill_dir in sorted(p for p in SKILLS_ROOT.iterdir() if (p / SKILL_ENTRY_FILE).is_file()):
        skill_name, skill_description = _entry_metadata(skill_dir / SKILL_ENTRY_FILE)
        for path in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
            relative = path.relative_to(skill_dir).as_posix()
            if any(part.startswith(".") for part in relative.split("/")):
                continue  # .DS_Store, editor droppings, etc. are not skill content
            uri = _canonical_uri(f"{SKILL_SCHEME}{skill_dir.name}/{relative}")
            is_entry = relative == SKILL_ENTRY_FILE
            files[uri] = SkillFile(
                uri=uri,
                path=path,
                mime_type=_mime_type(path),
                name=skill_name if is_entry else relative,
                description=skill_description if is_entry else None,
            )
    return MappingProxyType(files)


def list_skill_resources() -> list[types.Resource]:
    return [
        types.Resource(
            uri=AnyUrl(item.uri),
            name=item.name,
            description=item.description,
            mimeType=item.mime_type,
        )
        for item in _discover_skill_files().values()
    ]


def read_skill_resource(uri: str) -> ReadResourceContents:
    """Return a bundled skill file; raise ``SkillNotFound`` (a ``ValueError``) for anything else.

    Text types are returned as ``str``; every other type as raw ``bytes``.
    """
    item = _discover_skill_files().get(_canonical_uri(uri))
    if item is None:
        raise SkillNotFound(f"Unknown resource: {uri}")
    content: str | bytes = (
        item.path.read_text(encoding="utf-8") if item.mime_type.startswith("text/") else item.path.read_bytes()
    )
    return ReadResourceContents(content=content, mime_type=item.mime_type)


def register_skill_resources(server: Server) -> None:
    """Attach ``resources/list`` and ``resources/read`` for the bundled skills to ``server``."""

    @server.list_resources()
    async def _list_resources() -> list[types.Resource]:
        return list_skill_resources()

    @server.read_resource()
    async def _read_resource(uri: AnyUrl) -> list[ReadResourceContents]:
        try:
            return [read_skill_resource(str(uri))]
        except SkillNotFound as exc:
            raise McpError(ErrorData(code=RESOURCE_NOT_FOUND, message=str(exc), data={"uri": str(uri)})) from exc
