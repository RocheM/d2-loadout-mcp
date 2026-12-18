"""Higher-level Destiny 2 operations: decode DIM links, search owned items by
perk/element/type, equip a loadout in-game, and bulk-move gear to the vault.
These build on d2lib (auth + raw API + profile/manifest caches)."""
import json, os, time, urllib.parse
import d2lib as L

DAMAGE = {1: "Kinetic", 2: "Arc", 3: "Solar", 4: "Void", 6: "Stasis", 7: "Strand"}
SLOTS = {1498876634: "Kinetic", 2465295065: "Energy", 953998645: "Power"}

def _full_defs():
    return L._manifest_defs()

def _profile():
    return L._load("profile.json")["Response"]

def _slim():
    return L._load("slim-defs.json")

def _owned_map(resp):
    """hash(str) -> list of {id, bucket}. Covers vault + all characters + equipped."""
    owned = {}
    def add(items):
        for it in items:
            if it.get("itemInstanceId"):
                owned.setdefault(str(it["itemHash"]), []).append(
                    {"id": it["itemInstanceId"], "bucket": it.get("bucketHash")})
    add(resp["profileInventory"]["data"]["items"])
    for cid, inv in resp.get("characterInventories", {}).get("data", {}).items():
        add(inv["items"])
    for cid, eq in resp.get("characterEquipment", {}).get("data", {}).items():
        add(eq["items"])
    return owned

def decode_dim_link(url):
    if "loadout=" in url:
        raw = urllib.parse.unquote(url.split("loadout=", 1)[1].split("&", 1)[0])
    elif url.lstrip().startswith("{"):
        raw = url
    else:
        raw = urllib.parse.unquote(url)
    lo = json.loads(raw)
    defs = _full_defs()
    resp = _profile()
    owned = _owned_map(resp)

    def name(h):
        d = defs.get(str(h))
        return f"{d['displayProperties']['name']} [{d.get('itemTypeDisplayName','')}]" if d else f"(unknown {h})"

    cls = {0: "Titan", 1: "Hunter", 2: "Warlock"}
    out = {"name": lo.get("name"), "class": cls.get(lo.get("classType")), "equipped": [], "mods": []}
    for e in lo.get("equipped", []):
        entry = {"item": name(e["hash"]), "hash": e["hash"],
                 "owned": str(e["hash"]) in owned}
        if str(e["hash"]) in owned:
            entry["your_instance"] = owned[str(e["hash"])][0]["id"]
        if e.get("socketOverrides"):
            entry["subclass_plugs"] = {k: name(v) for k, v in sorted(e["socketOverrides"].items(), key=lambda kv: int(kv[0]))}
        out["equipped"].append(entry)
    for m in lo.get("parameters", {}).get("mods", []):
        out["mods"].append(name(m))
    out["note"] = "Instance ids in the link are the sharer's; matched-by-hash items show your_instance."
    out["raw"] = lo
    return out

CLASS = {"titan": 0, "hunter": 1, "warlock": 2, "any": 3}
TIER = {"exotic": 6, "legendary": 5, "rare": 4}

def _type_matches(type_name, wanted):
    """Word-boundary suffix match so 'Machine Gun' does NOT match 'Submachine Gun'."""
    tt = (type_name or "").lower().split()
    qt = wanted.lower().split()
    return len(qt) <= len(tt) and tt[-len(qt):] == qt

def search_items(query=None, element=None, item_type=None, perk=None,
                 in_vault_only=True, class_type=None, tier=None, archetype=None):
    """Find owned weapons/armor with resolved perks.
    query=name substring; element=Void/Arc/Solar/Stasis/Strand/Kinetic;
    item_type matches the trailing words of the type name ('Machine Gun' excludes SMGs);
    perk=trait-name substring; class_type=Titan/Hunter/Warlock (armor only; weapons are class-agnostic);
    tier=Exotic/Legendary; archetype=Specialist/Skirmisher/Powerhouse/... (armor only).
    Armor results include their archetype (e.g. Specialist = Class/Weapons)."""
    resp = _profile()
    slim = _slim()
    sockets = resp.get("itemComponents", {}).get("sockets", {}).get("data", {})
    defs = _full_defs()  # memoized in d2lib; cheap after first call
    arche_map = L.aux_map("archetype-plugs.json")  # {plugHash: archetypeName}
    want_class = CLASS.get((class_type or "").lower()) if class_type else None
    want_tier = TIER.get((tier or "").lower()) if tier else None
    results = []
    items = list(resp["profileInventory"]["data"]["items"])
    if not in_vault_only:
        for cid, inv in resp.get("characterInventories", {}).get("data", {}).items():
            items += inv["items"]
        for cid, eq in resp.get("characterEquipment", {}).get("data", {}).items():
            items += eq["items"]  # include EQUIPPED gear (was previously missed)
    for it in items:
        if in_vault_only and it.get("bucketHash") != L.VAULT_BUCKET:
            continue
        iid = it.get("itemInstanceId")
        d = slim.get(str(it["itemHash"]))
        if not iid or not d or d["itemType"] not in (2, 3):
            continue
        if query and query.lower() not in (d["name"] or "").lower():
            continue
        if element and DAMAGE.get(d.get("damageType")) != element:
            continue
        if item_type and not _type_matches(d.get("typeName"), item_type):
            continue
        if want_tier is not None and d.get("tier") != want_tier:
            continue
        # class filter applies to armor; class_type 3 ("any", e.g. weapons) always passes
        if want_class is not None and d.get("itemType") == 2 and d.get("classType") not in (want_class, 3):
            continue
        perks = []
        arch = None
        if iid in sockets:
            for s in sockets[iid]["sockets"]:
                ph = s.get("plugHash")
                if not ph:
                    continue
                if str(ph) in arche_map:          # armor archetype intrinsic (Specialist/Powerhouse/...)
                    arch = arche_map[str(ph)]
                if str(ph) in defs:
                    pd = defs[str(ph)]
                    t = pd.get("itemTypeDisplayName", "") or ""
                    if any(k in t for k in ("Trait", "Frame", "Intrinsic")):
                        perks.append(pd["displayProperties"]["name"])
        if perk and not any(perk.lower() in p.lower() for p in perks):
            continue
        if archetype and (arch or "").lower() != archetype.lower():
            continue
        row = {"name": d["name"], "type": d.get("typeName"),
               "element": DAMAGE.get(d.get("damageType")), "slot": SLOTS.get(d.get("bucket")),
               "tier": d.get("tierName"), "id": iid, "hash": it["itemHash"], "perks": perks or None}
        if d.get("itemType") == 2:
            row["archetype"] = arch
        results.append(row)
    return results

def character_ids():
    resp = _profile()
    cls = {0: "Titan", 1: "Hunter", 2: "Warlock"}
    chars = resp.get("characters", {}).get("data", {})
    acts = resp.get("characterActivities", {}).get("data", {})
    return {cid: {"class": cls.get(c["classType"]), "light": c.get("light"),
                  "current_activity": acts.get(cid, {}).get("currentActivityHash", 0)}
            for cid, c in chars.items()}

def equip_loadout(spec, character_id):
    """Transfer any not-yet-present gear to the character, batch-equip, then set subclass plugs.
    Needs the game running + you on this character + not in a combat activity.
    Skips items already equipped on this character (can't transfer those) and skips the subclass
    in transfers (subclasses aren't transferable). Armor mods are NOT applied here -- Bungie forbids
    inserting armor mods via the API; use DIM 'Apply Loadout' or set them in-game."""
    mtype, _ = L.get_membership()
    resp = _profile()
    slim = _slim()
    equipped_now = {it.get("itemInstanceId")
                    for it in resp.get("characterEquipment", {}).get("data", {}).get(character_id, {}).get("items", [])
                    if it.get("itemInstanceId")}
    log = []

    def call(path, body, label):
        try:
            r = L.bungie_action(path, body)
            ok = r.get("ErrorCode") == 1
            log.append({label: ok} if ok else {label: f"code {r.get('ErrorCode')} {r.get('ErrorStatus')}"})
            return ok
        except Exception as ex:
            log.append({label: str(ex)[:90]}); return False

    # gear = weapons/armor only (not the subclass); transfer only what's not already equipped here
    gear = [e for e in spec["equipped"] if slim.get(str(e["hash"]), {}).get("itemType") in (2, 3)]
    to_equip = []
    for e in gear:
        if str(e["id"]) in equipped_now:
            log.append({f"skip {e['id']}": "already equipped"})
            continue
        call("Items/TransferItem/", {"itemReferenceHash": int(e["hash"]), "stackSize": 1,
             "transferToVault": False, "itemId": str(e["id"]), "characterId": character_id,
             "membershipType": mtype}, f"transfer {e['id']}")
        to_equip.append(str(e["id"]))
        time.sleep(0.13)
    if to_equip:
        call("Items/EquipItems/", {"itemIds": to_equip, "characterId": character_id, "membershipType": mtype}, "equip_items")

    # subclass aspects/fragments/abilities (these ARE API-insertable, unlike armor mods)
    sub = next((e for e in spec["equipped"] if e.get("socketOverrides")), None)
    if sub:
        for k, v in sorted(sub["socketOverrides"].items(), key=lambda kv: int(kv[0])):
            call("Items/InsertSocketPlugFree/", {"itemId": str(sub["id"]), "socketIndex": int(k),
                 "plug": {"plugItemHash": int(v)}, "characterId": character_id, "membershipType": mtype}, f"subclass socket {k}")
            time.sleep(0.15)
    return {"note": "Gear/subclass handled. Armor mods are NOT applied (API-forbidden) - use DIM 'Apply Loadout' or set in-game.",
            "log": log}

ARMOR_BUCKETS = {3448274439: "Helmet", 3551918588: "Gauntlets", 14239492: "Chest",
                 20886954: "Legs", 1585787867: "Class Item"}
# mod itemTypeDisplayName prefix -> the bucket it belongs on ("General" goes anywhere)
MOD_CAT_BUCKET = {"Helmet": 3448274439, "Arms": 3551918588, "Chest": 14239492,
                  "Leg": 20886954, "Class Item": 1585787867}

def _mod_category(type_name):
    """'Helmet Armor Mod' -> 'Helmet'; 'General Armor Mod' -> 'General'; etc."""
    if not type_name or not type_name.endswith("Armor Mod"):
        return None
    return type_name[:-len(" Armor Mod")].strip()

def apply_mods(spec, character_id):
    """Plan the loadout's armor mods: match each mod to a socket whose accepted category matches
    (from live socket data + manifest itemTypeDisplayName). Piece-specific mods go on that piece;
    General mods fill general/tuning sockets. Returns the mod->socket plan + any unplaced mods.
    Insertion is NOT done here — Bungie forbids armor-mod inserts via the API (use DIM 'Apply')."""
    mtype, _ = L.get_membership()
    defs = _full_defs()
    resp = _profile()
    sockets = resp.get("itemComponents", {}).get("sockets", {}).get("data", {})
    slim = _slim()

    # armor instances in the loadout, by bucket
    pieces = {}
    for e in spec["equipped"]:
        d = slim.get(str(e["hash"]))
        if d and d.get("itemType") == 2 and d.get("bucket") in ARMOR_BUCKETS:
            pieces[d["bucket"]] = {"id": str(e["id"]), "name": d["name"]}

    # build available mod sockets per piece: [(socketIndex, accepted_category)]
    for b, p in pieces.items():
        avail = []
        for i, s in enumerate(sockets.get(p["id"], {}).get("sockets", [])):
            ph = s.get("plugHash")
            pd = defs.get(str(ph)) if ph else None
            cat = _mod_category(pd.get("itemTypeDisplayName", "")) if pd else None
            if cat:  # this socket currently holds an armor-mod-type plug (incl. "Empty ... Mod Socket")
                avail.append([i, cat])
        p["sockets"] = avail

    # plan: assign each loadout mod to a socket
    plan, unplaced = [], []
    for mh in spec.get("mods", []):
        md = defs.get(str(mh))
        if not md:
            unplaced.append({"hash": mh, "why": "unknown mod"}); continue
        cat = _mod_category(md.get("itemTypeDisplayName", ""))
        name = md["displayProperties"]["name"]
        target_b = MOD_CAT_BUCKET.get(cat)  # None for "General"
        candidates = [pieces[target_b]] if target_b in pieces else (
            list(pieces.values()) if cat in ("General", "Artifice") else [])
        placed = False
        for p in candidates:
            slot = next((s for s in p["sockets"] if s[1] == cat and len(s) == 2), None)
            if slot:
                slot.append(mh)  # mark used
                plan.append({"mod": name, "piece": p["name"], "socketIndex": slot[0], "category": cat})
                placed = True; break
        if not placed:
            unplaced.append({"mod": name, "category": cat, "why": "no matching free socket"})

    # Bungie forbids inserting ARMOR mods via the API (InsertSocketPlugFree returns 1663
    # "can only be done in-game"), so this is a planner: returns the intended mod->socket layout.
    # Apply the mods via DIM's "Apply Loadout" or in-game.
    return {"plan": plan, "unplaced": unplaced, "applied": False,
            "note": "Armor mods cannot be inserted via the Bungie API (in-game-only action, ErrorCode 1663). "
                    "This is the intended layout -- apply it with DIM 'Apply Loadout' or set it in-game."}

def move_to_vault(character_id, include_postmaster=True):
    """Move all weapons/armor from a character's backpack (and optionally postmaster) to the vault."""
    mtype, _ = L.get_membership()
    resp = _profile()
    slim = _slim()
    inv = resp["characterInventories"]["data"][character_id]["items"]
    moved, failed = 0, 0
    for it in inv:
        if not it.get("itemInstanceId"):
            continue
        d = slim.get(str(it["itemHash"]))
        if not d or d["itemType"] not in (2, 3):
            continue
        if it.get("bucketHash") == L.POSTMASTER_BUCKET:
            if not include_postmaster:
                continue
            L.bungie_action("Items/PullFromPostmaster/", {
                "itemReferenceHash": int(it["itemHash"]), "stackSize": 1,
                "itemId": str(it["itemInstanceId"]), "characterId": character_id, "membershipType": mtype})
            time.sleep(0.13)
        r = L.bungie_action("Items/TransferItem/", {
            "itemReferenceHash": int(it["itemHash"]), "stackSize": 1, "transferToVault": True,
            "itemId": str(it["itemInstanceId"]), "characterId": character_id, "membershipType": mtype})
        if r.get("ErrorCode") == 1:
            moved += 1
        else:
            failed += 1
        time.sleep(0.13)
    return {"moved": moved, "failed": failed}
