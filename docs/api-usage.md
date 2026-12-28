# Intended use and API scope

What pob-mcp does with Path of Exile data, what it will never do, and what access the planned
features would need. Anything marked *planned* does not exist yet.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Purpose

pob-mcp helps players understand and improve their own Path of Exile 2 builds. It runs Path of
Building's calculation engine on the player's computer and lets an AI assistant ask it questions,
such as "which ring would help this character most?". It is free, open source and non-commercial.

## What it does

* Calculates build stats, and compares hypothetical changes to a build.
* Suggests passives, gems and items for that build.
* Looks up unique item prices through poe.ninja's public economy API, cached for an hour.
* Creates trade site links that the player opens in their own browser.
* *Planned:* imports the player's own characters, after they sign in on pathofexile.com and approve it.
* *Planned, only with GGG's permission:* searches trade listings for one item slot at a time, when
  the player asks, to compare those items on their build.

## What it doesn't do

* **No interaction with the game.** It never reads game memory, files, logs or the screen, sends
  input, or changes anything in the game.
* **No botting or automated trading.** It never buys, sells, lists or reserves items, whispers
  sellers, or travels to a hideout. The player makes every trade themselves.
* **No sniping.** No live search, no background or scheduled searches, no alerts for new or
  underpriced listings.
* **No price manipulation or flipping tools.** It ranks items by what they do for a build, not by
  resale profit.
* **No bulk collection.** It doesn't scrape, archive or republish listings or player data.
* **No borrowed access.** It never asks for a password or session cookie, and never uses another
  application's client ID or saved login.

Requests that would add any of these will be declined. The code is open source, so a modified copy
could behave differently; such copies must not use this project's client ID.

## Access needed

pob-mcp runs on the player's computer, so it would be a **public OAuth client**: Authorization Code
with PKCE and a local redirect address, with no client secret.

| Scope | Why | Status |
|---|---|---|
| `account:characters` | Import the player's own character: gear, skills and passive tree | Listed in GGG's public documentation |
| Trade search | Compare listed items on the player's build | No public scope is documented. It will only be built if GGG agrees |

No other scopes are needed: no stashes, guild data or item filters.

## Commitments for the planned features

* Every request follows an explicit action by the player. Nothing runs in the background.
* Rate limit headers and `Retry-After` are obeyed, and failed requests aren't retried in a loop.
* Requests identify themselves with the `User-Agent` format GGG asks for.
* Login tokens stay on the player's computer, are never shown to the AI assistant or written to
  logs, and can be deleted at any time. Players can also revoke access on pathofexile.com.
* The player's AI assistant sees the build and item data it is asked about. The sign-in step will
  say so before the player approves.
* If GGG asks for a change or withdraws access, the feature is changed or removed.
