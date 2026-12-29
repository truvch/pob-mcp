# Reference

The details behind the [README](../README.md): settings, tools, the optimizer, and how the code fits
together.

## Settings

A normally installed PoB is found automatically, so most people need none of these. They are
environment variables, usually set in the `env` block of your AI app's config:

```json
{
  "mcpServers": {
    "pob-mcp": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\pob-mcp", "run", "pob-mcp"],
      "env": { "POB_MCP_BUILDS_DIR": "D:\\PoB\\Builds" }
    }
  }
}
```

| Variable | What it does |
|---|---|
| `POB_MCP_INSTALL_DIR` | Root folder of an installed PoB, usually `%APPDATA%\Path of Building Community (PoE2)` |
| `POB_MCP_SOURCE_DIR` | A PathOfBuilding-PoE2 git checkout (its root or `src/`) |
| `POB_MCP_BUILDS_DIR` | Your PoB Builds folder, if it isn't in the usual place |
| `POB_MCP_LUAJIT` | A LuaJIT executable with PoB's patches, for systems where PoB's bundled one can't run |
| `POB_MCP_ZLIB_PATH` | Where to load zlib from, if it isn't found (needed for build codes) |
| `POB_MCP_CONTACT` | Contact details to include in requests to poe.ninja. Nothing is sent if unset |
| `POB_MCP_LOG_LEVEL` | Log level (default `INFO`; `DEBUG` includes PoB's own output) |

### Installing with pip

If you'd rather not use uv, you need Python 3.12 or newer:

```bash
python -m venv .venv
.venv\Scripts\pip install -e .
```

Then set `command` to `C:\\path\\to\\pob-mcp\\.venv\\Scripts\\pob-mcp.exe` and drop `args`.

### Linux and macOS

PoB relies on its own patched LuaJIT, which it ships only for Windows. Elsewhere you would need to
build it yourself, then set `POB_MCP_LUAJIT` to the executable and, if zlib isn't found,
`POB_MCP_ZLIB_PATH`. This is untested.

## Tools

Your MCP client shows each tool's full description. Tools that change the build report the main
stats that moved; `get_stats` has all the others. Gems and classes are identified by internal ids:
look them up with `list_gems` and `list_classes`.

**Load and save**

| Tool | What it does |
|---|---|
| `load_build` | Load a PoB code, a pobb.in / Maxroll / poe2db.tw / Pastebin / Rentry link, an `.xml` file, or raw XML |
| `import_character` | Load a character from the JSON that the [game's character API](https://www.pathofexile.com/developer/docs/reference#characters-get) returns |
| `new_build` | Start a blank build |
| `export_build` | Export as XML or a shareable code |
| `list_local_builds`, `wait_for_build_change` | List your PoB Builds folder, or wait until something in it changes |

**Find improvements**

| Tool | What it does |
|---|---|
| `what_if` | Compare any number of hypothetical changes without touching the build |
| `optimize_build` | Search for the best combination of changes (see below) |
| `rank_nodes` | Rank passives to take, and allocated ones to refund, by their effect on a stat |
| `find_unique_upgrades` | Rank uniques or unique jewels for a slot, with prices and an optional price limit |
| `craft_rare` | Design a strong rare for a slot, base and item level |
| `create_trade_search` | Make a trade site link that weights each mod by its worth to this build |
| `price_uniques` | Look up unique prices on poe.ninja |
| `sanity_check` | List problems: uncapped resistances, unmet requirements, PoB's own warnings |
| `compare_builds` | Compare two builds, leaving the loaded one alone |

**Inspect**: `get_stats`, `list_stat_keys`, `get_character`, `get_point_budget`, `get_tree_state`,
`node_info`, `node_path_cost`, `search_tree`, `get_items`, `list_jewel_sockets`, `get_skills`,
`get_config`

**Look up**: `list_classes`, `list_gems`, `list_valid_supports`, `list_uniques`, `list_item_bases`,
`list_config_options`

**Change**: `set_level`, `select_class`, `alloc_node`, `dealloc_node`, `equip_item_raw`,
`unequip_item`, `add_socket_group`, `set_socket_group`, `set_main_skill`, `add_gem`, `set_gem`,
`remove_gem`, `set_config`

**Tree specs and gear sets**: `list_`, `select_`, `create_`, `copy_`, `rename_` and `delete_`, each
followed by `spec` or `item_set` (`list_specs` and `list_item_sets` for listing)

## How the optimizer works

Each round it tries every candidate in its `scope` with PoB's calculator, applies the best one, and
checks that the real result improved. It stays within the passive points available at the
character's level, and never makes attribute or spirit requirements harder to meet.

| Scope | What it may change |
|---|---|
| `tree` | Allocate notables, keystones and jewel sockets, judged by gain per point |
| `respec` | Refund a weak branch and spend the points elsewhere in one move |
| `gems` | Swap support gems. Skills are never swapped |
| `items`, `jewels` | Equip uniques, or socket unique jewels. `max_price_divine` skips expensive ones |
| `rares` | Craft a rare for each filled slot. Off by default, because the result still has to be made or bought |
| `config` | Change only the options you name in `config_options`. Off by default: these are assumptions about the fight, not upgrades |

Damage is scored on Full DPS if any skill is ticked for it (`set_socket_group`), otherwise on the
main skill and its minions. Use `apply=False` for a preview.

## Code layout

| Path in `src/pob_mcp/` | What's there |
|---|---|
| `server.py`, `app_context.py` | The MCP server and the state shared between tools |
| `tools_*.py` | The tools, grouped by what they do |
| `optimizer/` | Candidate moves, scoring goals, the search loop and rare crafting |
| `bridge.py`, `pob_lua_host.py` | Start PoB's LuaJIT in its own process and talk to it |
| `lua/pob_bridge.lua` | Loading, inspecting and editing builds inside PoB |
| `lua/pob_analysis.lua` | What-ifs, candidate lists, crafting and trade searches, using the same calculator as PoB's item tooltips |
| `locate.py` | Finds PoB and your Builds folder |
| `importers.py`, `sites.py` | Turn a code, link or file into a loaded build |
| `economy.py` | Unique prices from poe.ninja, cached for an hour |

## Tests

```bash
uv run pytest
```

The tests use your installed PoB. To use a
[PathOfBuilding-PoE2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) git checkout
instead, set `POB_MCP_SOURCE_DIR` to it. Without either, the tests that need PoB are skipped and say
why.

On GitHub, the full suite runs against the latest PoB release for pull requests and pushes to `main`.
A weekly job checks new PoB releases and opens an issue when one breaks something.
