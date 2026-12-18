"""Download + cache the FULL DestinyInventoryItemDefinition (by version) and extract
small auxiliary maps the MCP server needs:
  - archetype-plugs.json : {plugHash: name} for plugCategoryHash 778194869 (armor archetypes)
  - mod-plugs.json       : {plugHash: {name, pch, type}} for armor mods (for mod application)
These small maps let search_items / equip_loadout work without loading the 150 MB file at runtime.
"""
import json, os, urllib.request
import d2lib as L

ARCH_PCH = 778194869
CACHE = L.CACHE_DIR

def _download_full():
    man = L._request(f"{L.BUNGIE}/Destiny2/Manifest/", headers={"X-API-Key": L.load_config()["bungie_api_key"]})
    ver = man["Response"]["version"]
    full_path = os.path.join(CACHE, "itemdefs-full.json")
    ver_path = os.path.join(CACHE, "manifest-full-version.txt")
    have = os.path.exists(full_path) and os.path.exists(ver_path) and open(ver_path).read().strip() == ver
    if not have:
        path = man["Response"]["jsonWorldComponentContentPaths"]["en"]["DestinyInventoryItemDefinition"]
        print(f"Downloading FULL manifest for {ver} (~150 MB)...")
        urllib.request.urlretrieve(f"https://www.bungie.net{path}", full_path)
        open(ver_path, "w").write(ver)
    else:
        print(f"Full manifest cached ({ver}).")
    sz = os.path.getsize(full_path) / 1e6
    print(f"itemdefs-full.json = {sz:.0f} MB")
    return full_path

def build():
    full_path = _download_full()
    print("Loading full defs (slow)...")
    with open(full_path, "r", encoding="utf-8") as f:
        defs = json.load(f)
    arche, mods = {}, {}
    for h, d in defs.items():
        plug = d.get("plug")
        if not plug:
            continue
        pch = plug.get("plugCategoryHash")
        name = d.get("displayProperties", {}).get("name", "")
        if pch == ARCH_PCH and name:
            arche[h] = name
        # armor mods: itemTypeDisplayName ending in "Armor Mod" and a real name
        itd = d.get("itemTypeDisplayName", "") or ""
        if name and itd.endswith("Armor Mod"):
            mods[h] = {"name": name, "pch": pch, "type": itd}
    json.dump(arche, open(os.path.join(CACHE, "archetype-plugs.json"), "w"))
    json.dump(mods, open(os.path.join(CACHE, "mod-plugs.json"), "w"))
    print(f"archetype-plugs.json: {len(arche)} plugs")
    print("  distinct archetype names:", sorted(set(arche.values())))
    print(f"mod-plugs.json: {len(mods)} armor-mod plugs")

if __name__ == "__main__":
    build()
