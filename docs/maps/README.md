# Mapping Medievia's historical world

This checkout has a Medievia-specific Diku-style text database, not a standard
CircleMUD world format. The authoritative interpretation is the code in
`src/files.c` (`boot_world`, `setup_dir`, `boot_zones`), with constants in
`src/structs.h`. Do not infer the schema from generic MUD parsers.

## Interactive offline viewer

Run from the repository root with Python 3 (standard library only):

```sh
python tools/zone_maps.py
python tools/build_zone_viewer.py
```

Open [the generated viewer](../../build/maps/viewer.html) in a browser.
On Linux, you can run `xdg-open build/maps/viewer.html`. No web server, network connection, or
JavaScript packages are needed. The HTML embeds the world data, so it can be
copied and opened on another computer. SVG generation is optional: the viewer
draws its own interactive maps from `world.json`.

The editable template is [viewer/index.html](../../viewer/index.html);
[build_zone_viewer.py](../../tools/build_zone_viewer.py) bundles it with
`build/maps/world.json`. Open the generated HTML, not the template. Rebuild
after editing the template; rerun both commands after changing world files.
The builder uses the fixed `build/maps/world.json` path, so exports made with
a custom `--out` directory must be copied there before bundling.

Search zones, select a zone, then search its rooms by name or ID. Select rooms
on the map or through the room list. The inspector shows full descriptions,
extra descriptions, raw metadata, door codes, keys, and exit messages. Exit
buttons navigate directly to their destination, including other zones;
unresolved or negative destinations remain visible but cannot be followed.
Drag the map background to pan, scroll or use +/− to zoom, Fit to see the zone,
and Center room to find the selection. The URL fragment records the selected
room, so reopening a `#room=ID` link restores that selection. Keyboard users can
use the zone selector, room list, inspector exit buttons, and zoom controls.
The same schematic-layout limitations described below apply to this viewer.
Only connections between rooms in the selected zone are drawn; use the
inspector to follow exits into other zones. A diamond beside an edge label
indicates a nonzero door code. Raw restrictions and flags are engine values,
not level recommendations. Modern level recommendations remain in
[zones.md](zones.md); they are not displayed in the viewer.

If the viewer reports that it needs to be built, you opened the template. If
rooms appear out of view, use **Fit** or **Center room**. Missing destinations
are recorded in `build/maps/validation.json`; disabled exit buttons do not
necessarily mean that an exit is impassable in the running game.

## Generate maps

From the repository root, using Python 3 (no packages required):

```sh
python tools/zone_maps.py
python tools/render_zone_svg.py build/maps/world.json
# Or render one exact historical zone name:
python tools/render_zone_svg.py build/maps/world.json --zone 'The Goblin Castle'
```

Outputs in `build/maps/`: one directed Graphviz `.dot` and schematic `.svg`
per zone, `world.json` with all parsed fields, and `validation.json`.
SVG tooltips contain room descriptions and external exits. Edge labels define
movement: coordinates are only a layout aid. Up/down use diagonals; collisions
are shifted. Large zones can have overlapping lines and truncated labels.
These are an initial topology atlas, not hand-drawn, geometrically faithful maps.
DOT includes dashed external/unresolved nodes; SVG external exits are in tooltips.
For a more sophisticated graph layout, install Graphviz separately and run:

```sh
neato -Tsvg build/maps/The_Goblin_Castle.dot -o build/maps/goblin-graphviz.svg
```

The default input is this checkout's `lib`; `--lib` and `--out` override paths.
Only zone-table-referenced files are loaded, as in the game. Backup, temporary,
and unreferenced files are deliberately excluded. Parser errors exit nonzero;
missing files and dangling references are reported separately. Check the report
before treating an export as complete.

## Room file grammar

Whitespace separates integers; `~` terminates strings, including multiline and
empty strings. Files are read as Latin-1 to preserve historical bytes. Exported
strings have surrounding whitespace stripped; this is not a byte-exact editor.

```text
#<room ID>
<name>~
<description>~
<zone> <room_flags> <sector_type> <extra_flags>
<class_restriction> <level_restriction> <align_restriction> <mount_restriction>
<move_mod> <pressure_mod> <temperature_mod>
[zero or more D/E sections]
S
...
#<dummy ID>
$~
```

The `$` name ends the file: the preceding dummy ID is not a room. Room IDs are
global and need not be contiguous or fall within a zone-number-derived range.
The 11 integers are precisely the fields assigned by `boot_world`. Restriction
values are raw engine data, **not recommended XP levels**. Room and extra flags
are retained numerically; consult the constants and consumers before decoding.

Exit sections:

```text
D<direction 0..5>
<general_description>~
<keyword>~
<exit_message>~
<entrance_message>~
<door_code> <key object ID> <destination room ID>
```

Directions: 0 north, 1 east, 2 south, 3 west, 4 up, 5 down.
Door codes are enums, not bitmasks: 0 ordinary, 1 door, 2 pickproof door,
3 secret door, 4 hidden door, 5 illusion door. The loader also promotes code 0
with a non-null keyword to a door. Reset commands may subsequently close or lock
it. Negative destinations are retained in JSON but omitted from graph edges.
An exit is directed: do not manufacture its reverse or merge distinct exits.

Extra descriptions are `E`, then `<keyword>~`, then `<description>~`.
`S` ends the room. The parser rejects unknown sections, invalid directions,
duplicate directions/IDs, truncated strings, and trailing data after `$~`.

Sector values 0–14: inside, city, field, forest, hills, mountain, swimmable
water, non-swimmable water, desert, underwater, air, swamp, jungle, arctic, mana.

## Zone table and world placement

`lib/medievia.zon` contains `#<zone ID>`, `<name>~`, then:

```text
<top> <lifespan> <reset_mode> <social_restricted>
<X> <Y> <recall_room>
<reset commands and * comments>
S
```

The exporter reads header metadata, not reset commands. `boot_world` turns spaces
in the zone name into underscores to find its world file. Reset mode -1 disables
loading. Lifespan is reset timing, not difficulty. Local LISTZONE help
(`lib/help_key.txt:1625`) describes lifespan, room count, and kills, not levels.

`lib/medievia.hololinks` records `X Y direction roomID`; `x` ends the records.
`src/holocode.c:744` creates wilderness links using those cardinal directions.
These provide actual wilderness entry anchors, while zone headers provide
historical zone coordinates. Neither supplies coordinates for every interior
room. Runtime-generated wilderness rooms and special procedures can add links
absent from static files. The exporter does not simulate those systems.

The official [world map index](https://www.medievia.com/areamaps.html) and
[combined grid map](https://www.medievia.com/MedMapAllGrid.html) locate modern
zones, towns, and trade posts. Do not project historical coordinates onto that
image without verifying scale, origin, version, and anchor correspondences.
No modern map-image coordinates have been digitized here.

## Levels and historical identity

[zones.md](zones.md) inventories all local zones, room counts, and historical
coordinates. [current-levels.json](current-levels.json) contains 152 modern solo
recommendations extracted from the official
[zone list](https://www.medievia.com/zoneinfo.html) on 2026-12-21, with individual
zone-page URLs. The inventory joins by normalized name only; unmatched names
remain blank. Modern numeric IDs are not assumed to match historical IDs.

The official [SUGGESTED-ZONES help](https://www.medievia.com/help/SUGGESTED-ZONES.html)
distinguishes solo singles from formations, and recommends City of Medievia for
solo levels 1–6. The broad zone directory instead places it in 1–10. These sources
serve different purposes; neither proves historical difficulty. Multiclass advice
is separate in [SUGGESTED_MULTI](https://www.medievia.com/help/SUGGESTED_MULTI.html).
[ZONEINFO help](https://www.medievia.com/help/ZONEINFO.html) describes current
level/class filters. Preserve source and play mode when adding narrower ranges.

## Fan maps and remaining validation

The surviving [Vengeance zone index](https://www.oocities.org/v88wd/zones.html)
links ASCII maps and hints. Its labels suggest historical rename candidates:
Thalos → Ulhazzen, Drow City → Ulhazzen Mines, and Keep of Mahn Tor → Citadel of
NaeraMae. These are research leads, not automatic equivalences in the inventory.
Individual Goblin Castle and Medievia Graveyard map requests failed through the
research tool, so no room-by-room fan-map comparison is claimed.

[Knights Templar's references](https://templar6.weebly.com/links.html) identify
Gersidi, Dark Nomads, Lafay, and Vengeance resources. The linked
[Lafay site](https://medievia.winterdale.com/) and
[Wayback Floxa snapshot](https://web.archive.org/web/20060412141424/http%3A/www.floxa.com/aqsearch.php)
were inaccessible during this pass. The Floxa link is an autoquest resource, not
a verified zone map. [Medievia.info](https://medievia.info/zones/) is another
modern zone-name index. Availability and age vary; retain original authorship,
snapshot date, and exact map URL when adding future comparisons.

Validation on this checkout: 55 referenced zones, 7,859 rooms, zero parser
errors, missing files, duplicate IDs, or zone mismatches; 99 exit records target
rooms absent from the loaded set. Those may reflect dynamic rooms or stale
links and are not silently repaired. Next work is to classify those references,
add wilderness entry anchors to the atlas, and manually verify representative
layouts against accessible fan maps before refining directional geometry.
