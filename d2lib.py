"""Core library for the Destiny 2 loadout MCP server.

Handles config, self-refreshing Bungie OAuth (your own registered app), and the
Bungie Platform + DIM Sync operations. HTTP is done with stdlib urllib so the only
third-party dependency is the MCP SDK itself.

Token model:
  - Bungie access token (~1h) is refreshed automatically from the stored refresh
    token (~90d) using your app's client_id/secret. After the one-time `auth.py login`
    you never paste a Bungie token again.
  - DIM Sync token (~30d) has no self-serve refresh; you paste it into config ~monthly.
"""
import json, os, time, urllib.parse, urllib.request, urllib.error, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
TOKENS_PATH = os.path.join(HERE, "tokens.json")
CACHE_DIR = os.path.join(HERE, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

BUNGIE = "https://www.bungie.net/Platform"
DIM = "https://api.destinyitemmanager.com"
VAULT_BUCKET = 138197802
POSTMASTER_BUCKET = 215593132

# ---------- config / tokens ----------

def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def _read_tokens():
    if not os.path.exists(TOKENS_PATH):
        return {}
    with open(TOKENS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def _write_tokens(tok):
    with open(TOKENS_PATH, "w", encoding="utf-8") as f:
        json.dump(tok, f, indent=2)

# ---------- low-level HTTP ----------

def _request(url, method="GET", headers=None, data=None, form=False):
    headers = dict(headers or {})
    # DIM's API sits behind Cloudflare, which blocks the default "Python-urllib" UA
    # (error 1010). A normal browser-like UA passes.
    headers.setdefault("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) d2-mcp/1.0")
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {e.code} {method} {url}: {detail[:400]}") from None

# ---------- Bungie OAuth ----------

def exchange_code(code):
    """One-time: trade an authorization code for tokens (used by auth.py login)."""
    cfg = load_config()
    resp = _request(
        f"{BUNGIE}/App/OAuth/Token/", method="POST", form=True,
        data={"grant_type": "authorization_code", "code": code,
              "client_id": cfg["oauth_client_id"], "client_secret": cfg["oauth_client_secret"]},
    )
    _store_token_response(resp)
    return resp.get("membership_id")

def _store_token_response(resp):
    now = time.time()
    tok = _read_tokens()
    tok["access_token"] = resp["access_token"]
    tok["access_expires_at"] = now + int(resp["expires_in"])
    if resp.get("refresh_token"):
        tok["refresh_token"] = resp["refresh_token"]
        tok["refresh_expires_at"] = now + int(resp.get("refresh_expires_in", 7776000))
    if resp.get("membership_id"):
        tok["bungie_membership_id"] = resp["membership_id"]
    _write_tokens(tok)

def _refresh():
    cfg = load_config()
    tok = _read_tokens()
    rt = tok.get("refresh_token")
    if not rt:
        raise RuntimeError("No refresh token. Run `py auth.py login` once to authorize the app.")
    if tok.get("refresh_expires_at", 0) < time.time():
        raise RuntimeError("Refresh token expired (>90 days). Run `py auth.py login` again.")
    resp = _request(
        f"{BUNGIE}/App/OAuth/Token/", method="POST", form=True,
        data={"grant_type": "refresh_token", "refresh_token": rt,
              "client_id": cfg["oauth_client_id"], "client_secret": cfg["oauth_client_secret"]},
    )
    _store_token_response(resp)

def access_token():
    """Return a valid Bungie access token, refreshing automatically if needed."""
    tok = _read_tokens()
    if not tok.get("access_token") or tok.get("access_expires_at", 0) - 60 < time.time():
        _refresh()
        tok = _read_tokens()
    return tok["access_token"]

def _bungie_headers():
    cfg = load_config()
    return {"X-API-Key": cfg["bungie_api_key"], "Authorization": f"Bearer {access_token()}"}

# ---------- Bungie API ----------

def bungie_get(path, params=None):
    qs = ("?" + urllib.parse.urlencode(params)) if params else ""
    return _request(f"{BUNGIE}{path}{qs}", headers=_bungie_headers())

def bungie_action(action_path, body):
    resp = _request(f"{BUNGIE}/Destiny2/Actions/{action_path}", method="POST",
                    headers=_bungie_headers(), data=body)
    return resp  # caller checks ErrorCode == 1

def get_membership():
    cfg = load_config()
    if cfg.get("membership_id") and cfg.get("membership_type"):
        return int(cfg["membership_type"]), str(cfg["membership_id"])
    r = bungie_get("/User/GetMembershipsForCurrentUser/")
    dms = r["Response"]["destinyMemberships"]
    dm = next((d for d in dms if d.get("crossSaveOverride") == d.get("membershipType")), dms[0])
    return dm["membershipType"], dm["membershipId"]

# ---------- manifest / slim defs ----------

_DEFS_CACHE = None  # parsed manifest defs, memoized per process so repeated searches are fast

def _manifest_defs():
    """Download (cache by version) the lite item definitions; return the dict.
    Memoized in-process: the first call loads ~58 MB, later calls reuse it."""
    global _DEFS_CACHE
    if _DEFS_CACHE is not None:
        return _DEFS_CACHE
    man = _request(f"{BUNGIE}/Destiny2/Manifest/", headers={"X-API-Key": load_config()["bungie_api_key"]})
    ver = man["Response"]["version"]
    defs_path = os.path.join(CACHE_DIR, "itemdefs.json")
    ver_path = os.path.join(CACHE_DIR, "manifest-version.txt")
    have = os.path.exists(defs_path) and os.path.exists(ver_path) and open(ver_path).read().strip() == ver
    if not have:
        path = man["Response"]["jsonWorldComponentContentPaths"]["en"]["DestinyInventoryItemLiteDefinition"]
        urllib.request.urlretrieve(f"https://www.bungie.net{path}", defs_path)
        open(ver_path, "w").write(ver)
    with open(defs_path, "r", encoding="utf-8") as f:
        _DEFS_CACHE = json.load(f)
    return _DEFS_CACHE

def refresh_profile():
    """Fetch a fresh profile + build slim-defs.json. Returns a short summary."""
    mtype, mid = get_membership()
    comps = "102,200,201,204,205,300,304,305,309"
    r = bungie_get(f"/Destiny2/{mtype}/Profile/{mid}/", {"components": comps})
    with open(os.path.join(CACHE_DIR, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(r, f)
    defs = _manifest_defs()
    resp = r["Response"]
    hashes = set()
    for it in resp["profileInventory"]["data"]["items"]:
        hashes.add(it["itemHash"])
    for cid, inv in resp.get("characterInventories", {}).get("data", {}).items():
        for it in inv["items"]:
            hashes.add(it["itemHash"])
    for cid, eq in resp.get("characterEquipment", {}).get("data", {}).items():
        for it in eq["items"]:
            hashes.add(it["itemHash"])
    slim = {}
    for h in hashes:
        d = defs.get(str(h))
        if not d:
            continue
        inv = d.get("inventory", {})
        slim[str(h)] = {
            "name": d.get("displayProperties", {}).get("name"),
            "itemType": d.get("itemType"), "subType": d.get("itemSubType"),
            "typeName": d.get("itemTypeDisplayName"), "tier": inv.get("tierType"),
            "tierName": inv.get("tierTypeName"), "classType": d.get("classType"),
            "damageType": d.get("defaultDamageType"), "bucket": inv.get("bucketTypeHash"),
        }
    with open(os.path.join(CACHE_DIR, "slim-defs.json"), "w", encoding="utf-8") as f:
        json.dump(slim, f)
    vault = sum(1 for it in resp["profileInventory"]["data"]["items"] if it.get("bucketHash") == VAULT_BUCKET)
    return {"vault_items": vault, "characters": len(resp.get("characters", {}).get("data", {})),
            "slim_defs": len(slim)}

def _load(name):
    with open(os.path.join(CACHE_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)

_AUX = {}
def aux_map(name):
    """Load a small auxiliary map built by build_aux.py (archetype-plugs.json, mod-plugs.json),
    memoized per process. Returns {} if not built yet."""
    if name not in _AUX:
        p = os.path.join(CACHE_DIR, name)
        _AUX[name] = json.load(open(p, "r", encoding="utf-8")) if os.path.exists(p) else {}
    return _AUX[name]

# ---------- DIM Sync ----------

def _dim_headers():
    cfg = load_config()
    return {"X-API-Key": cfg["dim_api_key"], "Authorization": f"Bearer {cfg['dim_api_token']}"}

def _platform_id():
    _, mid = get_membership()
    return str(mid)

def dim_get(components="loadouts,tags"):
    url = f"{DIM}/profile?platformMembershipId={_platform_id()}&destinyVersion=2&components={components}"
    return _request(url, headers=_dim_headers())

def dim_update(updates):
    body = {"platformMembershipId": _platform_id(), "destinyVersion": 2, "updates": updates}
    return _request(f"{DIM}/profile", method="POST", headers={**_dim_headers(), "Content-Type": "application/json"}, data=body)

def list_loadouts():
    los = dim_get("loadouts").get("loadouts", [])
    cls = {0: "Titan", 1: "Hunter", 2: "Warlock"}
    return [{"id": l["id"], "name": l["name"], "class": cls.get(l.get("classType"), "?"),
             "equipped": len(l.get("equipped", [])), "benched": len(l.get("unequipped", []))} for l in los]

def upsert_loadout(spec):
    """spec: {id?, name, classType, equipped:[{id,hash,socketOverrides?}], unequipped?, mods?, notes?}.
    Verifies past DIM's read-after-write cache lag."""
    lid = spec.get("id") or str(uuid.uuid4())
    now_ms = int(time.time() * 1000)
    created = now_ms
    try:  # preserve createdAt on update; tolerate a slow/failed lookup
        existing = next((l for l in dim_get("loadouts").get("loadouts", []) if l["id"] == lid), None)
        if existing and existing.get("createdAt"):
            created = existing["createdAt"]
    except Exception:
        pass
    loadout = {
        "id": lid, "name": spec["name"], "classType": int(spec["classType"]),
        "equipped": spec["equipped"], "unequipped": spec.get("unequipped", []),
        "parameters": {"mods": spec.get("mods", [])}, "notes": spec.get("notes", ""),
        "createdAt": created, "lastUpdatedAt": now_ms,
    }
    # The POST response is the authoritative write confirmation; don't block on a long
    # read poll (DIM's cache lags ~1 min and the MCP client times out before then).
    r = dim_update([{"action": "loadout", "payload": loadout}])
    statuses = [x.get("status") for x in r.get("results", [])]
    return {"id": lid, "written": "Success" in statuses, "status": (statuses or ["unknown"])[0],
            "note": "Write confirmed by the POST result. The loadout list may take ~1 min to reflect it on reads."}

def delete_loadout(loadout_id):
    dim_update([{"action": "delete_loadout", "payload": loadout_id}])
    return {"deleted": loadout_id}

def tag_items(instance_ids, tag):
    updates = [{"action": "tag", "payload": {"id": i, "tag": tag}} for i in instance_ids]
    r = dim_update(updates)
    ok = sum(1 for x in r.get("results", []) if x.get("status") == "Success")
    return {"tagged": ok, "of": len(updates), "tag": tag}
