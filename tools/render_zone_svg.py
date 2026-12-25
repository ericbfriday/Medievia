#!/usr/bin/env python3
"""Dependency-free schematic renderer; edge labels, not positions, define movement."""
import html
import json
from collections import deque
from pathlib import Path
import argparse

def render(zone, path):
    rooms = {r['id']: r for r in zone['rooms']}
    positions = {}
    occupied = set()
    delta = dict(north=(0,-1),east=(1,0),south=(0,1),west=(-1,0),up=(1,-1),down=(-1,1))
    for root in rooms:
        if root in positions:
            continue
        origin = max((x for x,y in occupied), default=-3)+3
        positions[root] = (origin,0); occupied.add((origin,0))
        queue = deque([root])
        while queue:
            a = queue.popleft()
            x,y = positions[a]
            for e in rooms[a]['exits']:
                b = e['to_room']
                if b not in rooms or b in positions:
                    continue
                dx,dy = delta[e['direction']]; nx,ny = x+dx,y+dy
                while (nx,ny) in occupied:
                    nx += 1
                positions[b]=(nx,ny); occupied.add((nx,ny)); queue.append(b)
    minx = min(x for x,y in occupied); miny = min(y for x,y in occupied)
    points = {i:((x-minx)*210+100,(y-miny)*140+100) for i,(x,y) in positions.items()}
    width=max(x for x,y in points.values())+120; height=max(y for x,y in points.values())+90
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">', '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8" fill="#52657a"/></marker></defs>', '<rect width="100%" height="100%" fill="#f5f7fa"/>', f'<text x="12" y="22" font-family="sans-serif">{html.escape(zone["name"])} — schematic; follow edge labels. Up/down are diagonal.</text>']
    for a,r in rooms.items():
        x,y=points[a]
        for e in r['exits']:
            if e['to_room'] not in points: continue
            tx,ty=points[e['to_room']]
            # Terminate near the node; reciprocal edges retain their own labels.
            import math
            length=max(math.hypot(tx-x,ty-y),1)
            ex,ey=tx-(tx-x)*35/length,ty-(ty-y)*35/length
            out.append(f'<path d="M{x},{y} L{ex},{ey}" stroke="#52657a" fill="none" marker-end="url(#arrow)"/>')
            label=e['direction'] + (f" door {e['door_code']}" if e['door_code'] else '')
            out.append(f'<text x="{x+(tx-x)*.35}" y="{y+(ty-y)*.35-5}" font-size="11">{label}</text>')
    for a,r in rooms.items():
        x,y=points[a]
        external=', '.join(f"{e['direction']} → {e['to_room']}" for e in r['exits'] if e['to_room'] not in rooms)
        title=html.escape(r['name']+'\n'+r['description']+'\nExternal/unlinked: '+external)
        out.append(f'<g><title>{title}</title><rect x="{x-80}" y="{y-24}" width="160" height="48" rx="5" fill="white" stroke="#19354d"/><text x="{x}" y="{y-5}" text-anchor="middle" font-size="12">{a}</text><text x="{x}" y="{y+12}" text-anchor="middle" font-size="10">{html.escape(r["name"][:27])}</text></g>')
    out.append('</svg>'); path.write_text('\n'.join(out))

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('world', type=Path); p.add_argument('--zone', help='Exact local zone name; omit for all'); a=p.parse_args()
    for z in json.loads(a.world.read_text()):
        if z.get('rooms') and (a.zone is None or z['name']==a.zone): render(z,a.world.parent/(z['file']+'.svg'))
