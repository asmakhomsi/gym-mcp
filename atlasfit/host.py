"""A minimal Skills-aware host (client side of SEP-2640).

What it does, as the spec asks of a host:
* checks that the server declares `io.modelcontextprotocol/skills` before calling skills/*;
* `skills/list` -> catalog (name + description only go to the model);
* loads a skill on demand: `skills/get` if needed, then `resources/read`, then verifies
  byte size, sha256 digest and frontmatter against the retained manifest;
* only reads supporting files that are in the retained manifest;
* keeps approvals bound to the full set of file URIs + digests (`.host/approvals.json`):
  a changed file revokes the approval, and the new version must be approved again.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
from pathlib import Path
from typing import Any, Literal

from mcp_types import PaginatedRequestParams, Request
from pydantic import TypeAdapter

from atlasfit.skills_ext import EXTENSION_ID, GetSkillParams, parse_frontmatter

_DICT = TypeAdapter(dict)


class SkillsListRequest(Request[PaginatedRequestParams, Literal["skills/list"]]):
    pass


class SkillsGetRequest(Request[GetSkillParams, Literal["skills/get"]]):
    pass


class VerificationError(Exception):
    pass


def approval_key(entry: dict[str, Any]) -> str:
    """Approval binds to every file URI and digest of the manifest."""
    files = sorted((r["uri"], r["digest"]) for r in entry["resources"])
    return hashlib.sha256(json.dumps(files).encode()).hexdigest()


class SkillsHost:
    def __init__(self, client: Any, server_label: str = "atlas-gym", approvals_file: Path | None = None,
                 auto_approve: bool = True) -> None:
        self.client = client
        self.server = server_label
        self.approvals_file = approvals_file
        self.auto_approve = auto_approve
        self.entries: dict[str, dict[str, Any]] = {}  # uri -> retained entry
        self.events: list[str] = []

    # ---------------------------------------------------------------- protocol
    def server_declares_skills(self) -> bool:
        caps = self.client.session.server_capabilities
        ext = getattr(caps, "extensions", None) or {}
        return EXTENSION_ID in ext

    def extension_settings(self) -> dict[str, Any]:
        return (getattr(self.client.session.server_capabilities, "extensions", None) or {}).get(EXTENSION_ID, {})

    async def list_skills(self) -> dict[str, Any]:
        if not self.server_declares_skills():
            raise RuntimeError("Server does not declare the skills extension")
        result = await self.client.session.send_request(
            SkillsListRequest(method="skills/list", params=PaginatedRequestParams()), _DICT)
        for e in result["skills"]:
            self.entries[e["uri"]] = e
        return result

    async def get_skill(self, uri: str) -> dict[str, Any]:
        result = await self.client.session.send_request(
            SkillsGetRequest(method="skills/get", params=GetSkillParams(uri=uri)), _DICT)
        self.entries[uri] = result["skill"]
        return result

    async def _read_verified(self, entry: dict[str, Any], file_uri: str) -> str:
        allowed = {r["uri"]: r for r in entry["resources"]}
        if file_uri not in allowed:
            raise VerificationError(f"{file_uri} is not in the retained manifest")
        res = await self.client.read_resource(file_uri)
        text = res.contents[0].text
        raw = text.encode("utf-8")
        want = allowed[file_uri]
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        if len(raw) != want["size"] or digest != want["digest"]:
            raise VerificationError(f"{file_uri}: size/digest mismatch (stale entry, refresh with skills/get)")
        return text

    # ---------------------------------------------------------------- approvals
    def _approvals(self) -> dict[str, Any]:
        if self.approvals_file and self.approvals_file.exists():
            return json.loads(self.approvals_file.read_text("utf-8"))
        return {}

    def check_approval(self, entry: dict[str, Any]) -> tuple[bool, str]:
        """Returns (approved, message). Approval is stored per (server, skill URI)."""
        key = f"{self.server}::{entry['uri']}"
        approvals = self._approvals()
        now = approval_key(entry)
        version = entry["frontmatter"].get("metadata", {}).get("version", "?")
        old = approvals.get(key)
        if old and old["approval_key"] == now:
            return True, f"approved earlier (v{version}, digests unchanged)"
        if old:
            msg = f"CHANGED: v{old['version']} -> v{version}, files changed -> previous approval revoked"
        else:
            msg = f"new skill v{version}"
        if not self.auto_approve:
            return False, msg + " (needs approval)"
        approvals[key] = {"approval_key": now, "version": version,
                          "files": {r["uri"]: r["digest"] for r in entry["resources"]}}
        if self.approvals_file:
            self.approvals_file.parent.mkdir(parents=True, exist_ok=True)
            self.approvals_file.write_text(json.dumps(approvals, indent=1), "utf-8")
        return True, msg + " -> approved by user"

    # ---------------------------------------------------------------- loading
    async def load_skill(self, uri: str) -> str:
        """Load SKILL.md: refresh entry, approval, read, verify digest + frontmatter."""
        if uri not in self.entries:
            await self.get_skill(uri)
        entry = self.entries[uri]
        ok, msg = self.check_approval(entry)
        self.events.append(f"{uri}: {msg}")
        if not ok:
            raise VerificationError(f"{uri} not approved")
        try:
            text = await self._read_verified(entry, uri)
        except VerificationError:
            self.events.append(f"{uri}: digest mismatch with retained manifest -> refreshed with skills/get")
            await self.get_skill(uri)  # stale: refresh once, re-approve, retry
            entry = self.entries[uri]
            ok, msg = self.check_approval(entry)
            self.events.append(f"{uri}: {msg}")
            if not ok:
                raise VerificationError(f"{uri} not approved")
            text = await self._read_verified(entry, uri)
        if parse_frontmatter(text) != entry["frontmatter"]:
            raise VerificationError(f"{uri}: frontmatter differs from the entry")
        return text

    async def read_skill_file(self, skill_uri: str, relative_path: str) -> str:
        """Read a supporting file of an already loaded skill (relative to the skill root)."""
        entry = self.entries.get(skill_uri)
        if not entry:
            raise VerificationError("Load the skill first")
        rel = posixpath.normpath(relative_path)
        if rel.startswith("..") or rel.startswith("/"):
            raise VerificationError(f"{relative_path} is outside the skill's root directory")
        root = skill_uri.rsplit("/", 1)[0]
        return await self._read_verified(entry, f"{root}/{rel}")

    def catalog(self) -> list[dict[str, str]]:
        return [{"uri": e["uri"], "name": e["frontmatter"]["name"], "description": e["frontmatter"]["description"],
                 "version": e["frontmatter"].get("metadata", {}).get("version", "?")} for e in self.entries.values()]
