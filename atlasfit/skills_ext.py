"""Skills over MCP (SEP-2640, extension id `io.modelcontextprotocol/skills`).

Serves every folder under `skills/` that contains a SKILL.md:

* each file is exposed as a resource `skill://<skill-name>/<relative/path>`
  (read from disk on every request, so edits are picked up without a restart);
* `skills/list` returns every skill with its frontmatter and a full manifest
  (uri, sha256 digest, byte size of each file);
* `skills/get` returns one entry by URI, or JSON-RPC -32602 for an unknown URI.

The capability is advertised as
`capabilities.extensions["io.modelcontextprotocol/skills"] = {"directoryRead": false}`.
"""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from typing import Any

import yaml
from mcp.server.extension import Extension, MethodBinding, ResourceBinding
from mcp.server.mcpserver.resources.base import Resource
from mcp.shared.exceptions import MCPError
from mcp_types import PaginatedRequestParams, RequestParams

EXTENSION_ID = "io.modelcontextprotocol/skills"
SCHEME = "skill://"
TTL_MS = 0  # skills can change at any time (version bumps): clients must not serve a stale cache
INVALID_PARAMS = -32602


class GetSkillParams(RequestParams):
    uri: str


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Return the YAML frontmatter of a SKILL.md (must start with `---`)."""
    if not text.startswith("---"):
        raise ValueError("SKILL.md must begin with YAML frontmatter")
    end = text.find("\n---", 3)
    if end == -1:
        raise ValueError("unterminated frontmatter")
    data = yaml.safe_load(text[3:end]) or {}
    if not isinstance(data, dict) or "name" not in data or "description" not in data:
        raise ValueError("frontmatter needs name and description")
    return data


def _mime(path: Path) -> str:
    if path.suffix == ".md":
        return "text/markdown"
    return mimetypes.guess_type(path.name)[0] or "text/plain"


class SkillFileResource(Resource):
    """A skill file, read from disk at request time."""

    path: str

    async def read(self) -> str:
        return Path(self.path).read_bytes().decode("utf-8")


class SkillsExtension(Extension):
    identifier = EXTENSION_ID

    def __init__(self, skills_dir: str | Path) -> None:
        self.root = Path(skills_dir).resolve()

    # ------------------------------------------------------------------ discovery helpers
    def _skill_dirs(self) -> list[Path]:
        return sorted(p.parent for p in self.root.glob("*/SKILL.md"))

    def _files(self, skill_dir: Path) -> list[Path]:
        return sorted(p for p in skill_dir.rglob("*") if p.is_file() and not p.name.startswith("."))

    def _uri(self, skill_dir: Path, f: Path) -> str:
        return f"{SCHEME}{skill_dir.name}/{f.relative_to(skill_dir).as_posix()}"

    def entry(self, skill_dir: Path) -> dict[str, Any]:
        """One skills/list entry: uri, unchanged frontmatter, full manifest from the served bytes."""
        skill_md = skill_dir / "SKILL.md"
        fm = parse_frontmatter(skill_md.read_text("utf-8"))
        if fm["name"] != skill_dir.name:
            raise ValueError(f"folder {skill_dir.name!r} must match name {fm['name']!r}")
        manifest = []
        for f in self._files(skill_dir):
            data = f.read_bytes()
            manifest.append({"uri": self._uri(skill_dir, f),
                             "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                             "size": len(data)})
        return {"uri": self._uri(skill_dir, skill_md), "frontmatter": fm, "resources": manifest}

    # ------------------------------------------------------------------ extension surface
    def settings(self) -> dict[str, Any]:
        return {"directoryRead": False}

    def resources(self) -> list[ResourceBinding]:
        out = []
        for d in self._skill_dirs():
            for f in self._files(d):
                out.append(ResourceBinding(resource=SkillFileResource(
                    uri=self._uri(d, f), name=f.name, mime_type=_mime(f), path=str(f),
                    description=f"File of skill {d.name}")))
        return out

    def methods(self) -> list[MethodBinding]:
        return [MethodBinding("skills/list", PaginatedRequestParams, self._list),
                MethodBinding("skills/get", GetSkillParams, self._get)]

    async def _list(self, ctx: Any, params: PaginatedRequestParams) -> dict[str, Any]:
        return {"resultType": "complete", "skills": [self.entry(d) for d in self._skill_dirs()],
                "ttlMs": TTL_MS, "cacheScope": "public"}

    async def _get(self, ctx: Any, params: GetSkillParams) -> dict[str, Any]:
        for d in self._skill_dirs():
            if self._uri(d, d / "SKILL.md") == params.uri:
                return {"resultType": "complete", "skill": self.entry(d), "ttlMs": TTL_MS, "cacheScope": "public"}
        raise MCPError(INVALID_PARAMS, f"Unknown skill: {params.uri}")
