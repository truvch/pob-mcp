# pob-mcp

**Theorycraft Path of Exile 2 builds by talking to your AI assistant, with the math done by Path of
Building.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

![Asking an AI assistant for the best upgrade to a build](docs/images/hero.gif)

AI assistants, such as Claude, ChatGPT, or Gemini are happy to talk about builds, but on their own they mostly guess at the numbers. pob-mcp
connects yours to a real copy of
[Path of Building (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) running in
the background. Ask a question in plain English, and it tries the change in PoB before telling you the answer.

[Get started](#get-started) · [Things to ask](#things-to-ask) · [Walkthroughs](#walkthroughs) ·
[What it can do](#what-it-can-do) · [What it can't do](#what-it-cant-do) · [For devs](#for-devs) ·
[Reference](docs/reference.md)

## Get started

You need **Windows**, a current [Path of Building (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases)
install, and an AI app that supports MCP, such as Claude Desktop, Claude Code or Cursor.

### The easy way

Just paste this to your AI agent:

> Install this for me: https://github.com/truvch/pob-mcp

That's it. Approve the steps it asks about, restart your AI app when it's done, then
[say hi](#say-hi).

### The manual way

**1. Install [uv](https://docs.astral.sh/uv/) and [Git](https://git-scm.com/downloads/win).**

**2. Download pob-mcp.** In a terminal:

```bash
git clone https://github.com/truvch/pob-mcp
cd pob-mcp
uv sync
```

**3. Connect your AI app.**

<details>
<summary><b>Claude Desktop</b></summary>

1. Open **Settings > Developer > Edit Config**.
2. Add this to `claude_desktop_config.json`:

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

3. Quit Claude Desktop completely and open it again.

</details>

<details>
<summary><b>Claude Code</b></summary>

Run this in a terminal, then start a new session:

```powershell
claude mcp add --scope user pob-mcp -- uv --directory "C:\path\to\pob-mcp" run pob-mcp
```

Type `/mcp` to check that it's connected.

</details>

<details>
<summary><b>Codex</b></summary>

The Codex CLI, the IDE extension and the ChatGPT desktop app share this setup, so you only do it once.

1. Open `%USERPROFILE%\.codex\config.toml`, or create it if it isn't there.
2. Add this at the end:

```toml
[mcp_servers.pob-mcp]
command = "uv"
args = ["--directory", 'C:\path\to\pob-mcp', "run", "pob-mcp"]
startup_timeout_sec = 60
tool_timeout_sec = 180
```

3. Restart Codex, then type `/mcp` to check that it's connected.

Keep the two timeout lines. Codex normally stops waiting after 60 seconds, and the optimizer can take
longer than that.

</details>

<details>
<summary><b>Antigravity</b></summary>

1. Open `%USERPROFILE%\.gemini\config\mcp_config.json`, or create it if it isn't there. In the
   Antigravity IDE, you can also get to it from **... > MCP Servers > Manage MCP Servers > View raw
   config** in the agent panel.
2. Add this:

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

3. Restart Antigravity. pob-mcp should now be in your list of MCP servers: under **Plugins >
   Installed** in the app, **... > MCP Servers** in the IDE, or `/mcp` in the CLI.

</details>

<details>
<summary><b>Cursor</b></summary>

1. Open `%USERPROFILE%\.cursor\mcp.json`, or create it if it isn't there.
2. Add this:

```json
{
  "mcpServers": {
    "pob-mcp": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\pob-mcp", "run", "pob-mcp"]
    }
  }
}
```

3. Restart Cursor, then check that pob-mcp is switched on under **Customize**.

</details>

Replace `path\to\pob-mcp` with the folder you cloned. In the JSON files, keep the double backslashes. If
a JSON file already has an `mcpServers` section, add only the `"pob-mcp": { ... }` part inside it.

### Say hi

Start a new chat and ask:

> List my Path of Building builds.

If your saved builds show up, you're ready. An empty list is fine too if you haven't saved any. If PoB
or your builds can't be found, point pob-mcp at them with the [settings](docs/reference.md#settings).

## Things to ask

Load a build first. Paste a PoB code or a pobb.in, Maxroll, poe2db.tw, Pastebin or Rentry link, or
name one you've saved in PoB. After that, just talk.

**Get a second opinion**

> Here's my build: [link]. What's wrong with it?

> Explain how this build works like I've never played the class.

> Compare my build with this guide: [link]. What accounts for most of the damage gap?

**Find upgrades**

> Which unique ring would help me most for under 5 divines?

> I have 6 passive points left. Where should they go for survivability?

> Make me a trade search for better boots, up to 50 exalted.

**Theorycraft**

> What if I dropped this keystone and took the notables near it instead?

> Swap each of my support gems for something else and show me which swaps gain damage.

> What would a realistic, well-rolled rare amulet look like for this build?

**Hand over the wheel**

> Optimize my tree and support gems for damage. Don't touch my gear, and show me a preview first.

## Walkthroughs

### Tune up a build you're playing

![Finding and fixing problems in a build](docs/images/tune-up.gif)

1. **Load it.** "Load my build called *Monk mapping*."
2. **Check the basics.** "Any problems? Check resistances and requirements."
3. **Set the scene.** "Use the PoB config for fighting a pinnacle boss, and tell me what you're
   assuming." DPS depends heavily on config, so this step is worth it.
4. **Look for improvements.** "What are my three best upgrades, balancing damage and defence?"
5. **Take it back to PoB.** "Apply the first two and give me a build code." Import the code in PoB.

### Settle a "which is better?" argument

<img src="docs/images/what-if.png" width="800" alt="A side-by-side comparison of two items">

1. **Load the build.**
2. **Paste both items.** Hover an item in game, press Ctrl+C, and paste the text into the chat.
3. **Ask.** "Which of these is better for me, and what do I give up?"

This is a what-if, so your loaded build stays as it was. You can compare passives, gems and config
the same way, or mix them: "What if I use the second ring *and* refund that resistance node?"

### Plan while you edit in PoB

![Saving in PoB while the assistant picks up the change](docs/images/live-edit.gif)

1. **Open your build in PoB** next to your AI app.
2. **Ask it to watch.** "Watch my builds folder, and tell me what changed when I save."
3. **Edit and save in PoB.** Your assistant loads the new version and compares it with the old one.

It watches for a short while at a time, so ask again if it stops.

### Get better answers

* **Say what you're after.** "More boss damage without losing life" beats "make it better".
* **Give limits.** Mention your budget, your level, and anything you refuse to change.
* **Ask what it assumed.** Shocked enemies and full charges can make any build look great.
* **Ask for a preview** before big changes. If you don't like a result, reload your build.

## What it can do

* **Answer "what if?"** Try any mix of passives, items, gems and config without changing your build.
  Each try takes milliseconds, so your assistant can test dozens in one go.
* **Optimize a build** for damage, defence or both, within the passive points you really have. It can
  refund weak passives, swap support gems, and equip uniques and jewels.
* **Rank your options:** the best passives to take, the ones you'd miss least, and the uniques that
  help most, with prices.
* **Design a rare** weapon, armour piece, jewellery or belt, using only mods that can roll on that base
  and item level.
* **Write trade searches** weighted by what each mod is worth to *your* build.
* **Spot problems,** such as uncapped resistances, unmet requirements and PoB's own warnings.
* **Compare two builds** stat by stat.
* **Edit almost everything:** tree, gear, gems, config, level, class, tree specs and item sets.
* **Work with your PoB app:** open saved builds, notice when you save one, and export a build code.

The [reference](docs/reference.md#tools) lists every tool.

## What it can't do

* **It doesn't touch the game.** It won't trade for you either: you get a trade site link to open
  yourself.
* **It can't see live trade listings,** so it can't price a rare. Unique prices come from poe.ninja.
* **It can't log in to fetch your character.** Import your character in PoB, save it, and load that
  build.
* **poe.ninja build links don't work**, because
  [their API rules](https://poe.ninja/docs/api) don't allow it. Click **Copy PoB code** on the
  profile page and paste that instead.
* **The optimizer finds good builds, not perfect ones.** It can't try every combination, and it won't
  swap your skills for different ones.
* **Suggested rares are targets**, not recipes. They say nothing about crafting odds or cost.
* **If PoB doesn't model a mechanic, pob-mcp can't either.** The numbers are PoB's.
* **Windows and PoE2 only.** Linux and macOS might work with
  [some extra setup](docs/reference.md#linux-and-macos), but nobody has tested it.

Two more things worth knowing:

* **Your saved builds stay as they are.** Changes happen in pob-mcp's own copy, and you bring them
  back with a build code. It only writes a file when asked to export to one.
* **Your assistant can still misread a number**, so check big decisions in PoB.

## What's next

* **Sign in and import your characters** directly.
* **Compare live trade listings on your build**, one slot at a time and only when you ask.

Both need Grinding Gear Games to register pob-mcp as an application. Their
[developer docs](https://www.pathofexile.com/developer/docs) say they can't currently process new
applications, so there is no date for either. The trade feature also needs their agreement, since
they don't document a public trade search API.

## For devs

It's a Python MCP server that keeps a headless PoB running and talks to it through a small Lua bridge:

```
your AI app
    |  MCP over stdio
pob-mcp                 Python, src/pob_mcp/
    |  JSON-RPC over stdio
pob_bridge.lua          Lua, src/pob_mcp/lua/, running in PoB's own LuaJIT
    |
Path of Building        your installed copy, never modified
```

There's no reimplemented damage formula in here. If a number looks wrong, it's either PoB, the config,
or a bug in the bridge.

**Run the tests:**

```bash
uv sync
uv run pytest
```

They use your installed PoB. Without one, the tests that need it are skipped and tell you why.

**Add a tool:**

1. If it needs something new from PoB, add a method to `pob_bridge.lua` (loading and editing) or
   `pob_analysis.lua` (what-ifs and searches).
2. Add the tool to the `tools_*.py` file it fits in. The docstring is what the AI reads, so write it
   for the AI.
3. Add a test that runs against real PoB.

**Contributing:** PRs are welcome. For anything big, open an issue first. Features that automate
trading, snipe listings or play the game for you will be declined.

**More reading:**

* [Reference](docs/reference.md): settings, every tool, how the optimizer works, code layout and tests
* [Report a bug or suggest a feature](https://github.com/truvch/pob-mcp/issues/new/choose)

## Credits

This is an independent continuation of [Judd's pob-mcp](https://github.com/juddisjudd/pob-mcp),
which is archived.

* [Judd](https://github.com/juddisjudd) created the original project.
* [Maurice](https://github.com/momoathome) wrote the host for PoB's bundled LuaJIT.
* [Ashly Hunter](https://github.com/Ashpants) wrote the fixes for current PoB versions, the build
  code format and minion stats.
* [Path of Building Community](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) makes
  the engine that does the real work.
* Unique prices come from [poe.ninja](https://poe.ninja).
* [Claude](https://claude.ai) made the GIF animations.

MIT licensed; see [LICENSE.md](LICENSE.md). This product isn't affiliated with or endorsed by
Grinding Gear Games in any way, nor by Path of Building Community.
