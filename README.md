# pob-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

pob-mcp is an MCP server that lets an LLM load, inspect, change and improve
[Path of Exile 2](https://www.pathofexile.com/) builds. It runs a real, headless copy of
[Path of Building Community (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
in the background, so every stat is a number PoB itself calculated.

It can:

* answer "what if?" about any mix of passives, items, gems and config, in milliseconds
* optimize a build within its real point budget, including refunding weak passives
* rank passives, uniques and jewels by what they do for *this* build
* design a strong rare for a slot from the affixes that can really roll on it
* build trade site searches weighted for the build, and look up unique prices
* import a character from the game's API, and notice when you save a build in PoB

This is an independent continuation of [Judd's pob-mcp](https://github.com/juddisjudd/pob-mcp),
which is archived. See [Credits](#credits).

## Requirements

* **Python 3.12+**, with [uv](https://docs.astral.sh/uv/) or plain `pip`.
* **Path of Building - PoE2**, a current release: an installed copy or a git checkout. Tested with
  v0.28.0. pob-mcp only reads from it, so you can keep using the app at the same time.
* **Windows.** PoB relies on its own patched LuaJIT, which it ships only for Windows; pob-mcp uses
  that copy, so there is nothing else to install. On Linux and macOS you would need to build PoB's
  patched LuaJIT yourself and set `POB_MCP_LUAJIT`. That is untested.

## Install

```bash
git clone https://github.com/truvch/pob-mcp
cd pob-mcp
uv sync
```

With pip instead:

```bash
python -m venv .venv
.venv\Scripts\pip install -e .
```

Then add it to your MCP client (`claude_desktop_config.json` for Claude Desktop, `mcp.json` for
Cursor):

```json
{
  "mcpServers": {
    "pob-mcp": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\pob-mcp", "run", "pob-mcp"]
    }
  }
}
```

With pip, set `command` to `C:\\path\\to\\pob-mcp\\.venv\\Scripts\\pob-mcp.exe` and drop `args`.

A normally installed PoB is found automatically. Otherwise add an `env` block with one of the first
two variables:

| Variable | What it does |
|---|---|
| `POB_MCP_INSTALL_DIR` | Root folder of an installed PoB, usually `%APPDATA%\Path of Building Community (PoE2)` |
| `POB_MCP_SOURCE_DIR` | A PathOfBuilding-PoE2 git checkout (its root or `src/`) |
| `POB_MCP_BUILDS_DIR` | Your PoB Builds folder, if it isn't in the usual place |
| `POB_MCP_LUAJIT` | A LuaJIT executable with PoB's patches, for systems where PoB's bundled one can't run |
| `POB_MCP_ZLIB_PATH` | Where to load zlib from, if it isn't found (needed for build codes) |
| `POB_MCP_CONTACT` | Contact details to include in requests to poe.ninja. Nothing is sent if unset |
| `POB_MCP_LOG_LEVEL` | Log level (default `INFO`; `DEBUG` includes PoB's own output) |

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

### How the optimizer works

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

### Limits

* **poe.ninja build links can't be fetched.** You can still use a build from there: click
  **Copy PoB code** on the profile page and give that code to `load_build`. pob-mcp doesn't fetch
  profiles or share links itself because [poe.ninja's API rules](https://poe.ninja/docs/api) close
  those endpoints to third-party tools.
* **Characters aren't fetched from the game.** Signing in needs an application registered with
  Grinding Gear Games, so `import_character` takes the character JSON instead.
* **Trade listings aren't read.** That needs access granted by Grinding Gear Games, which pob-mcp
  doesn't have, so you get a link to open yourself. See [Planned features](#planned-features).
* **`craft_rare` gives a target**, not a recipe. It says nothing about odds or cost.
* **The optimizer can miss the best build.** Trying every combination isn't feasible, so it's a
  search that can settle on a good answer instead of the best one.

## Planned features

Both need Grinding Gear Games to register pob-mcp as an application first. Their
[developer docs](https://www.pathofexile.com/developer/docs) say they can't currently process new
applications, so there is no date for either.

* **Sign in and import your characters** directly, instead of supplying the JSON.
* **Compare live trade listings on your build**, one slot at a time and only when you ask. GGG
  doesn't document a public trade search API, so this also depends on them agreeing to it.

pob-mcp will not become a trading bot: no sniping, live search, automatic buying or whispering.
[Intended use and API scope](docs/api-usage.md) spells out what it will and won't do.

## How it works

```
MCP client (Claude Desktop, Cursor, ...)
        |  MCP over stdio
   pob-mcp (Python)              src/pob_mcp/
        |  JSON-RPC over stdio
   pob_bridge.lua                src/pob_mcp/lua/, running in PoB's own LuaJIT
        |
   Path of Building - PoE2       your installed copy
```

`pob_bridge.lua` handles loading, inspecting and editing. `pob_analysis.lua` handles what-ifs,
candidate lists, crafting and trade searches, using the same calculator as PoB's item tooltips.

## Tests

```bash
POB_MCP_SOURCE_DIR=/path/to/PathOfBuilding-PoE2 uv run pytest
```

Without a PoB install, the tests that need one are skipped and say why. CI runs all of them against
the latest PoB release, and a weekly job opens an issue when a new release breaks something.

## Credits

* [Judd](https://github.com/juddisjudd) created the original
  [pob-mcp](https://github.com/juddisjudd/pob-mcp), which this project builds on.
* [Maurice](https://github.com/momoathome) wrote the host for PoB's bundled LuaJIT.
* [Ashly Hunter](https://github.com/Ashpants) wrote the fixes for current PoB versions, the build
  code format and minion stats.
* [Path of Building Community](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) makes
  the engine that does the real work.
* Unique prices come from [poe.ninja](https://poe.ninja).

MIT licensed; see [LICENSE.md](LICENSE.md). This product isn't affiliated with or endorsed by
Grinding Gear Games in any way, nor by Path of Building Community.
