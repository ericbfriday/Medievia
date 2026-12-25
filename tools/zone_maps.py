#!/usr/bin/env python3
"""Read historical Medievia world files; emit auditable JSON and Graphviz maps."""
import argparse
import json
import re
from pathlib import Path

FIELDS = 'zone room_flags sector_type extra_flags class_restriction level_restriction align_restriction mount_restriction move_mod pressure_mod temperature_mod'.split()
DIRECTIONS = ['north', 'east', 'south', 'west', 'up', 'down']

class Reader:
    def __init__(self, path):
        self.path = path
        self.text = path.read_text(encoding='latin-1')
        self.pos = 0
    def fail(self, message):
        raise ValueError(f'{self.path}:{self.text.count(chr(10), 0, self.pos)+1}: {message}')
    def token(self):
        m = re.match(r'\s*(\S+)', self.text[self.pos:])
        if not m:
            self.fail('unexpected end of file')
        self.pos += m.end()
        return m[1]
    def string(self):
        end = self.text.find('~', self.pos)
        if end < 0:
            self.fail('unterminated string')
        result = self.text[self.pos:end].strip()
        self.pos = end + 1
        return result
    def ints(self, n):
        try:
            return [int(self.token()) for _ in range(n)]
        except ValueError:
            self.fail('expected integer')

def rooms(path):
    r = Reader(path)
    result = []
    seen = set()
    while True:
        marker = r.token()
        if not re.fullmatch(r'#\d+', marker):
            r.fail('expected #room-number')
        number = int(marker[1:])
        name = r.string()
        if name.startswith('$'):
            if r.text[r.pos:].strip():
                r.fail('data after terminator')
            return result
        if number in seen:
            r.fail(f'duplicate room {number}')
        seen.add(number)
        room = dict(id=number, name=name, description=r.string(), exits=[], extra_descriptions=[])
        room.update(zip(FIELDS, r.ints(11)))
        while True:
            tag = r.token()
            if tag == 'S':
                break
            if re.fullmatch(r'D[0-5]', tag):
                direction = DIRECTIONS[int(tag[1])]
                if any(e['direction'] == direction for e in room['exits']):
                    r.fail('duplicate exit direction')
                e = dict(direction=direction)
                e.update(zip(['description', 'keyword', 'exit_message', 'entrance_message'], [r.string() for _ in range(4)]))
                e.update(zip(['door_code', 'key', 'to_room'], r.ints(3)))
                room['exits'].append(e)
            elif tag == 'E':
                room['extra_descriptions'].append(dict(keyword=r.string(), description=r.string()))
            else:
                r.fail(f'unknown room section {tag!r}')
        result.append(room)

def zones(path):
    # Reset command bodies contain no tilde strings or # record headers.
    text = path.read_text(encoding='latin-1')
    result = []
    for m in re.finditer(r'^#(\d+)\s*\n([^~]*)~\s*\n([^\n]+)\n([^\n]+)', text, re.M):
        if m[2].startswith('$'):
            break
        values = [int(v) for v in (m[3]+' '+m[4]).split()]
        if len(values) != 7:
            raise ValueError(f'bad zone header {m[1]}')
        result.append(dict(id=int(m[1]), name=m[2].strip(), **dict(zip(['top','lifespan','reset_mode','social_restricted','x','y','recall_room'], values))))
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lib', type=Path, default=Path(__file__).resolve().parents[1]/'lib')
    p.add_argument('--out', type=Path, default=Path('build/maps'))
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    catalog = zones(args.lib/'medievia.zon')
    all_rooms = {}
    report = dict(errors=[], missing_files=[], unresolved_exits=[], zone_mismatches=[])
    for z in catalog:
        if z['reset_mode'] == -1:
            continue
        z['file'] = z['name'].replace(' ', '_')
        path = args.lib/'wld'/z['file']
        if not path.exists():
            report['missing_files'].append(str(path)); continue
        try:
            z['rooms'] = rooms(path)
        except ValueError as e:
            report['errors'].append(str(e)); continue
        for room in z['rooms']:
            if room['id'] in all_rooms:
                report['errors'].append(f"duplicate global room {room['id']}")
            all_rooms[room['id']] = room
            if room['zone'] != z['id']:
                report['zone_mismatches'].append([z['id'], room['id'], room['zone']])
    for z in catalog:
        if 'rooms' not in z:
            continue
        local = {r['id'] for r in z['rooms']}
        lines = ['digraph zone {', 'graph [overlap=false];', 'node [shape=box];']
        external = set()
        for r in z['rooms']:
            lines.append(f"r{r['id']} [label={json.dumps(str(r['id'])+' '+r['name'])}];")
            for e in r['exits']:
                target = e['to_room']
                if target < 0:
                    continue
                if target not in all_rooms:
                    report['unresolved_exits'].append([r['id'],e['direction'],target])
                if target not in local and target not in external:
                    external.add(target)
                    label = str(target)+' '+all_rooms.get(target, {}).get('name','UNRESOLVED')
                    lines.append(f'r{target} [label={json.dumps(label)},style=dashed];')
                label = e['direction'] + (f" door:{e['door_code']}" if e['door_code'] else '')
                lines.append(f"r{r['id']} -> r{target} [label={json.dumps(label)}];")
        lines.append('}')
        (args.out/(z['file']+'.dot')).write_text('\n'.join(lines)+'\n')
    (args.out/'world.json').write_text(json.dumps(catalog, indent=2)+'\n')
    (args.out/'validation.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(dict(zones=len(catalog),rooms=len(all_rooms), **{k:len(v) for k,v in report.items()})))
    if report['errors']:
        raise SystemExit(1)

if __name__ == '__main__':
    main()
