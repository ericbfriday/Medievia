#!/usr/bin/env python3
"""Bundle the viewer and parsed world into one offline HTML file."""
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
world = root / 'build/maps/world.json'
if not world.exists():
    raise SystemExit('Run python tools/zone_maps.py first')
data = json.dumps(json.loads(world.read_text()), ensure_ascii=True).replace('<', '\\u003c')
template = (root / 'viewer/index.html').read_text()
out = root / 'build/maps/viewer.html'
out.write_text(template.replace('/*WORLD_DATA*/[]', data))
print(out)
