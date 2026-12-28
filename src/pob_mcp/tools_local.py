"""Local PoB Builds folder: listing builds and waiting for changes.

wait_for_build_change polls rather than using OS file events: MCP clients act on
tool results, not pushes, and polling behaves the same on every platform.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer

from .app_context import get_manager
from .locate import locate_builds_dir


def _scan(builds_dir: Path) -> dict[Path, tuple[int, int]]:
    found = {}
    for path in builds_dir.rglob("*.xml"):
        try:
            stat = path.stat()
        except OSError:
            continue
        found[path] = (stat.st_mtime_ns, stat.st_size)
    return found


async def wait_for_change(builds_dir: Path, timeout: float, interval: float = 1.0) -> list[dict]:
    """Block until a build is added, modified or removed; [] on timeout."""
    before = await asyncio.to_thread(_scan, builds_dir)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await asyncio.sleep(interval)
        now = await asyncio.to_thread(_scan, builds_dir)
        if now == before:
            continue
        # PoB may still be writing: report only once the folder has settled.
        while True:
            await asyncio.sleep(interval / 2)
            settled = await asyncio.to_thread(_scan, builds_dir)
            if settled == now:
                break
            now = settled
        changes = [
            {"path": str(p), "change": "added" if p not in before else "modified"}
            for p in sorted(now)
            if before.get(p) != now[p]
        ]
        changes += [{"path": str(p), "change": "removed"} for p in sorted(before.keys() - now.keys())]
        if changes:
            return changes
    return []


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    async def wait_for_build_change(
        ctx: Context, timeout_seconds: float = 45, directory: str | None = None
    ) -> dict:
        """Wait until a build in the PoB Builds folder is saved, added or removed (e.g. while the user
        edits in the PoB app), then report which. Pass a changed path to load_build to pick it up.
        Returns no changes on timeout; call again to keep watching."""
        builds_dir = Path(directory).expanduser() if directory else locate_builds_dir(get_manager(ctx).pob)
        if builds_dir is None or not builds_dir.is_dir():
            raise ValueError("no Builds folder found; set POB_MCP_BUILDS_DIR or pass 'directory'")
        changes = await wait_for_change(builds_dir, min(max(timeout_seconds, 1), 300))
        return {"directory": str(builds_dir), "changes": changes}

    @mcp.tool()
    async def list_local_builds(ctx: Context, directory: str | None = None) -> dict:
        """List .xml build files in the user's local PoB Builds folder (or `directory`, if given).

        If no Builds folder can be found automatically, set the POB_MCP_BUILDS_DIR environment
        variable to point at one, or pass `directory` explicitly. Returned paths can be passed
        straight to load_build.
        """
        manager = get_manager(ctx)
        builds_dir = None
        if directory:
            builds_dir = Path(directory).expanduser()
        else:
            builds_dir = locate_builds_dir(manager.pob)

        if builds_dir is None or not builds_dir.is_dir():
            return {
                "directory": None,
                "builds": [],
                "note": (
                    "no Builds folder found automatically; set POB_MCP_BUILDS_DIR or pass "
                    "'directory' explicitly"
                ),
            }

        builds = []
        for path in sorted(builds_dir.rglob("*.xml")):
            try:
                stat = path.stat()
            except OSError:
                continue
            builds.append(
                {
                    "path": str(path),
                    "name": path.stem,
                    "sizeBytes": stat.st_size,
                    "modifiedAt": stat.st_mtime,
                }
            )
        return {"directory": str(builds_dir), "builds": builds}
