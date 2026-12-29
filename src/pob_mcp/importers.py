"""Unifies every supported way to point pob-mcp at a build: a pasted PoB
export code, a pobb.in/maxroll/poe2db/pastebin/rentry link, a local
.xml file, or raw XML text -- resolving each down to a single bridge call.
"""

from __future__ import annotations

import re
from pathlib import Path

from .bridge import BridgeProcess
from .sites import fetch_code_for_url, is_supported_url

_URL_RE = re.compile(r"^https?://", re.IGNORECASE)
_POE_NINJA_RE = re.compile(r"^https?://(?:[\w-]+\.)*poe2?\.ninja(?:[/:?#]|$)", re.IGNORECASE)
_XML_RE = re.compile(r"^\s*<\?xml|^\s*<PathOfBuilding", re.IGNORECASE)


class ImportError_(ValueError):
    pass


async def load_build(bridge: BridgeProcess, source: str, name: str | None = None) -> dict:
    """Load a build into `bridge` from any supported source.

    `source` may be: raw XML text, a local filesystem path to a .xml build
    file, a supported build-site URL, or a raw pasted PoB export code.
    """
    source = source.strip()
    if not source:
        raise ImportError_("empty build source")

    if _XML_RE.search(source):
        return await bridge.call("load_build_xml", {"xml": source, "name": name or ""})

    maybe_path = Path(source)
    if maybe_path.is_file():
        if maybe_path.suffix.lower() != ".xml":
            raise ImportError_(f"expected a .xml build file, got: {maybe_path}")
        xml_text = maybe_path.read_text(encoding="utf-8")
        return await bridge.call("load_build_xml", {"xml": xml_text, "name": name or maybe_path.stem})

    if _URL_RE.search(source):
        if _POE_NINJA_RE.search(source):
            raise NotImplementedError(
                "poe.ninja links can't be fetched, because poe.ninja closes its profile and Path of Building "
                "endpoints to third-party tools. The build itself can still be loaded: ask the user to "
                "copy the PoB code from the page ('Copy PoB code' on a profile) and paste it, then pass "
                "it to load_build."
            )
        if not is_supported_url(source):
            raise ImportError_(
                f"unsupported URL: {source!r}. Supported sites: pobb.in, Maxroll, "
                "poe2db.tw, Pastebin.com, PastebinP.com, Rentry.co. For anything else, download the build "
                "as a .xml file or copy its PoB export code instead."
            )
        code = await fetch_code_for_url(source)
        return await bridge.call("load_build_code", {"code": code, "name": name or ""})

    # Otherwise assume it's a raw pasted PoB export code.
    return await bridge.call("load_build_code", {"code": source, "name": name or ""})
