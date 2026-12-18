# Destiny 2 Loadout MCP server

A local MCP server that lets Claude manage your Destiny 2 loadouts without you pasting a
Bungie token every hour. It uses **your own** registered Bungie OAuth app and refreshes the
access token automatically. DIM Sync (loadout storage) still uses a token you paste ~monthly.

## One-time setup

### 1. Register your own Bungie application (~5 min)
1. Go to <https://www.bungie.net/en/Application> → **Create New App**.
2. Fill in:
   - **Application Name**: anything (e.g. "My D2 Loadouts")
   - **Website**: `http://localhost` (anything)
   - **OAuth Client Type**: **Confidential** (this is what gives you a client secret)
   - **Redirect URL**: `https://localhost:7777/`  ← must match exactly
   - **Scope**: check **Move or equip Destiny gear** and **Read your Destiny vault, inventory, and character information** (and basic profile)
   - **Origin Header**: leave blank
3. Save. Copy the **API Key**, **OAuth client_id**, and **OAuth client_secret**.

### 2. Install and configure
Python 3.10+ and the MCP SDK (the only dependency; HTTP is stdlib `urllib`):
```
py -m pip install -r requirements.txt
copy config.example.json config.json
```
Edit `config.json`: paste your `bungie_api_key`, `oauth_client_id` and `oauth_client_secret`, plus
DIM Sync's `dim_api_key` and `dim_api_token` (from DIM's local storage while signed in at
app.destinyitemmanager.com; the token lasts ~30 days). Leave `membership_id` blank to look it up.

### 3. Authorize once
```
py auth.py login
```
A browser opens Bungie's consent page; approve it. (Your browser will warn about the
self-signed `localhost` certificate — click "proceed".) Tokens are stored in `tokens.json`
and **auto-refresh from here on**. Check anytime with `py auth.py status`.

### 4. Register the MCP server with Claude Code
Add to your MCP config (e.g. `.mcp.json`), then restart Claude Code:
```json
{
  "mcpServers": {
    "d2-loadouts": {
      "command": "py",
      "args": ["C:\\path\\to\\d2-loadout-mcp\\server.py"]
    }
  }
}
```

## Tools exposed
`status`, `refresh_profile`, `characters`, `decode_dim_link`, `search_items`,
`list_loadouts`, `save_loadout`, `delete_loadout`, `tag_items`, `equip_loadout`, `apply_mods`, `move_to_vault`.

The first search downloads and caches Bungie's item manifest in `cache/`. For armor-archetype filtering and
mod planning, run `py build_aux.py` once to build two small lookup maps from the full manifest.
`docs/NOTES.md` has reference notes on how DIM detects archetypes, set bonuses and mod rules.

## Maintenance
- **Bungie token**: hands-off. The ~90-day refresh token rolls forward on use; if it lapses, `py auth.py login` again.
- **DIM token**: paste a fresh `dim_api_token` into `config.json` ~monthly (no self-serve refresh exists).
- **Constraints**: equipping needs the game running, you on that character, not in a combat activity. Transfers/tags/loadout-writes work anytime.

## Security
`config.json` and `tokens.json` hold secrets. Both are gitignored: don't commit or share them.
