# DIM / d2-additional-info — mined reference notes

Gathered from these upstream projects (clone them alongside if you want to dig in):
- [DIM](https://github.com/DestinyItemManager/DIM): the DIM web app source (TypeScript)
- [d2-additional-info](https://github.com/DestinyItemManager/d2-additional-info): DIM's generated data repo

## Armor archetype detection (Armor 3.0)
- Each armor piece has an **archetype intrinsic** plug whose `plug.plugCategoryHash == 778194869`
  (`PlugCategoryHashes.ArmorArchetypes`, identifier `armor_archetypes`). DIM logic:
  `src/app/utils/socket-utils.ts` → `getArmorArchetype` / `isArmorArchetypePlug`.
- The archetype plug only **names** the archetype (e.g. **"Powerhouse"**); the actual stat spread is on
  the armor's tier/stats, NOT the plug's `investmentStats` (which is empty).
- **Real archetype names come from the manifest, not web guides.** Articles listed
  Gunner/Specialist/Brawler/etc.; the live data shows names like "Powerhouse". Trust the manifest.
- **Limitation:** the **Lite** manifest (`DestinyInventoryItemLiteDefinition`, what the MCP server caches)
  does NOT carry `plug.plugCategoryHash`. To detect archetype by category you need either the **full**
  `DestinyInventoryItemDefinition` (bigger download) or per-plug single-entity lookups
  (`/Destiny2/Manifest/DestinyInventoryItemDefinition/{hash}/`). Determine a piece's archetype by reading
  the armor's actual stat spread (component 200 character stats, or 304 item stats) to see primary/secondary.

## Set bonuses
- `SocketCategoryHashes` / `PlugCategoryHashes` include `ItemSets = 2423200735`. Set-bonus definitions live
  in the manifest `DestinyEquipableItemSetDefinition`. DIM enums: `src/data/d2/generated-enums.ts`.

## Useful d2-additional-info data files (`d2-additional-info/output/`)
- `energy-mods.json`, `energy-mods-change.json` — armor mod energy costs (for full mod application)
- `mutually-exclusive-mods.json`, `unstackable-mods.json`, `deprecated-mods.json` — mod stacking rules
- `subclass-plug-category-hashes.json` — subclass socket categories (super/aspect/fragment) → confirms
  the socketOverrides index layout
- `craftable-hashes.json` — which items are craftable (e.g. Apex Predator, Hezen Vengeance)
- `watermark-to-season.json` — already used for season/sunset detection

## DIM source references
- `src/app/utils/socket-utils.ts` — archetype + intrinsic socket detection
- `src/data/d2/generated-enums.ts` — PlugCategoryHashes, SocketCategoryHashes, StatHashes, BucketHashes
- loadout apply / mod-energy logic (for implementing full mod application in `equip_loadout`):
  search `src/app/loadout*/` for the apply + mod-assignment code

