"""Destiny 2 loadout MCP server.

Exposes the Bungie + DIM operations as MCP tools so Claude can manage loadouts
without you ever pasting a Bungie token (it auto-refreshes from your own app's
OAuth credentials). Run via: py server.py  (configured as an MCP stdio server).
"""
from mcp.server.fastmcp import FastMCP
import json
import d2lib as L
import d2ops as O

mcp = FastMCP("d2-loadouts")


@mcp.tool()
def status() -> str:
    """Health check: Bungie token validity, membership, and DIM token presence."""
    tok = L._read_tokens()
    out = {"authorized": bool(tok.get("refresh_token"))}
    try:
        mt, mid = L.get_membership()
        out["membership"] = {"type": mt, "id": mid}
        out["bungie_token"] = "ok (auto-refreshed if needed)"
    except Exception as e:
        out["bungie_token"] = f"error: {e}"
    out["dim_token_configured"] = bool(L.load_config().get("dim_api_token"))
    return json.dumps(out, indent=2)


@mcp.tool()
def refresh_profile() -> str:
    """Pull a fresh inventory/character snapshot and rebuild the item lookup. Run before searches/decoding."""
    return json.dumps(L.refresh_profile(), indent=2)


@mcp.tool()
def characters() -> str:
    """List the user's characters with class, light, and current-activity status (0 = orbit, safe to equip)."""
    return json.dumps(O.character_ids(), indent=2)


@mcp.tool()
def decode_dim_link(url: str) -> str:
    """Decode a DIM share/loadout URL: resolves items, subclass aspects/fragments, mods, and flags which items the user owns."""
    return json.dumps(O.decode_dim_link(url), indent=2)


@mcp.tool()
def search_items(query: str = "", element: str = "", item_type: str = "", perk: str = "",
                 in_vault_only: bool = True, class_type: str = "", tier: str = "", archetype: str = "") -> str:
    """Find owned weapons/armor with resolved perks. element=Void/Arc/Solar/Stasis/Strand/Kinetic;
    item_type matches the trailing words of the type name so 'Machine Gun' excludes SMGs;
    perk matches a trait name (e.g. 'Demolitionist'); class_type=Titan/Hunter/Warlock filters armor;
    tier=Exotic/Legendary; archetype filters armor by its Armor 3.0 archetype
    (Specialist=Class/Weapons, Skirmisher=Melee/Weapons, Grenadier=Grenade/Super, Powerhouse, Gunner, etc.).
    Armor results include their archetype."""
    return json.dumps(O.search_items(query or None, element or None, item_type or None, perk or None,
                                     in_vault_only, class_type or None, tier or None, archetype or None), indent=2)


@mcp.tool()
def list_loadouts() -> str:
    """List the user's saved DIM loadouts."""
    return json.dumps(L.list_loadouts(), indent=2)


@mcp.tool()
def save_loadout(spec_json: str) -> str:
    """Create or update a DIM loadout. spec_json: {id?, name, classType, equipped:[{id,hash,socketOverrides?}], unequipped?, mods?, notes?}. Verifies past DIM's write cache lag."""
    return json.dumps(L.upsert_loadout(json.loads(spec_json)), indent=2)


@mcp.tool()
def delete_loadout(loadout_id: str) -> str:
    """Delete a DIM loadout by id."""
    return json.dumps(L.delete_loadout(loadout_id), indent=2)


@mcp.tool()
def tag_items(instance_ids_json: str, tag: str) -> str:
    """Tag items in DIM. tag = junk|keep|favorite|infuse|archive. instance_ids_json is a JSON array of item instance ids."""
    return json.dumps(L.tag_items(json.loads(instance_ids_json), tag), indent=2)


@mcp.tool()
def equip_loadout(spec_json: str, character_id: str) -> str:
    """Equip a loadout in-game (transfer + equip + subclass plugs). Requires the game running, on this character, not in a combat activity. Armor mods are left to DIM's Apply."""
    return json.dumps(O.equip_loadout(json.loads(spec_json), character_id), indent=2)


@mcp.tool()
def apply_mods(spec_json: str, character_id: str) -> str:
    """Plan a loadout's armor mods (mod->piece->socket layout). Bungie forbids inserting armor
    mods via the API, so this only plans — apply the mods via DIM's 'Apply Loadout' or in-game.
    Useful to validate that a loadout's mods all map to real sockets before saving."""
    return json.dumps(O.apply_mods(json.loads(spec_json), character_id), indent=2)


@mcp.tool()
def move_to_vault(character_id: str, include_postmaster: bool = True) -> str:
    """Move all weapons/armor from a character's backpack (and optionally postmaster) into the vault."""
    return json.dumps(O.move_to_vault(character_id, include_postmaster), indent=2)


if __name__ == "__main__":
    mcp.run()
