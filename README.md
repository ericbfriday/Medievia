# Medievia

## Run the local game

On Linux with 32-bit GCC and libcrypt support, run `./tools/local_game.py run`
from this directory. Connect to `127.0.0.1:4000` after the ready message in
`build/local/game.log`. Game data and saves are copied into `build/local/`
on first launch. Use `./tools/local_game.py mcp` for a stdio MCP server
pointing at those copies.

See [build, start, stop and test instructions](docs/local-game.md) and
[the MCP tools](mcp/README.md).

## Zone mapping

Tools and documentation for exploring the historical world database in this
checkout. The current export contains 55 zones and 7,859 rooms.

## Browse the interactive atlas

Run from the repository root with Python 3:

```sh
python tools/zone_maps.py
python tools/build_zone_viewer.py
```

Open [build/maps/viewer.html](build/maps/viewer.html) in your browser (on Linux,
`xdg-open build/maps/viewer.html`). It is a self-contained offline file; no server
or package installation is required.

- Search and select zones, then find rooms by name or ID.
- Click a room to inspect its description, extra descriptions, exits, and metadata.
- Follow exit buttons to other rooms, including rooms in other zones.
- Drag the background to pan, scroll or use +/− to zoom, and use **Fit** or
  **Center room** to restore your view.

Maps are schematics: follow direction labels rather than inferred geometry.
Unresolved destinations remain visible in the inspector but cannot be followed.

## Documentation and source

- [Mapping guide](docs/maps/README.md): viewer instructions, file formats,
  static-map generation, research sources, and known limitations.
- [Zone inventory](docs/maps/zones.md): historical locations and matched modern
  solo level recommendations.
- [Modern level data](docs/maps/current-levels.json): recommendations with sources.
- [Viewer template](viewer/index.html) and [bundler](tools/build_zone_viewer.py):
  edit the template and rebuild; open the generated HTML, not the template.

After changing world files, rerun both quick-start commands to refresh the viewer.
Historical repository notes remain in `MEDIEVIA.README` and `README.MedThievia`.
