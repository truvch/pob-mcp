"""Run a Lua script with Path of Building's own bundled LuaJIT runtime (lua51.dll).

PoB ships a patched LuaJIT that accepts syntax stock LuaJIT rejects (compound
assignment like ``x += 1`` and optional chaining like ``a?.b``); PoB-PoE2 0.24.0+
uses both. Its lua51.dll does not export everything a stock ``luajit.exe`` needs,
so instead of swapping DLLs we host it directly via ctypes.

Usage: python pob_lua_host.py <path-to-lua51.dll> <script.lua>
stdin/stdout/stderr are inherited, so the Lua script talks JSON-RPC as usual.
"""

from __future__ import annotations

import ctypes
import sys


def main() -> int:
    dll_path, script = sys.argv[1], sys.argv[2]
    lua = ctypes.CDLL(dll_path)
    vp, ci, cs = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
    lua.luaL_newstate.restype = vp
    lua.luaL_openlibs.argtypes = [vp]
    lua.luaL_loadfile.argtypes = [vp, cs]
    lua.luaL_loadstring.argtypes = [vp, cs]
    lua.lua_pcall.argtypes = [vp, ci, ci, ci]
    lua.lua_tolstring.argtypes = [vp, ci, vp]
    lua.lua_tolstring.restype = cs

    state = lua.luaL_newstate()
    lua.luaL_openlibs(state)
    # Mirror the stock interpreter's global `arg` table (the bridge reads arg[0]).
    escaped = script.replace("\\", "\\\\").replace('"', '\\"')
    rc = lua.luaL_loadstring(state, f'arg = {{ [0] = "{escaped}" }}'.encode()) or lua.lua_pcall(state, 0, 0, 0)
    if not rc:
        rc = lua.luaL_loadfile(state, script.encode()) or lua.lua_pcall(state, 0, 0, 0)
    if rc:
        msg = lua.lua_tolstring(state, -1, None)
        sys.stderr.write(f"[pob-mcp] lua error: {msg.decode(errors='replace') if msg else rc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
