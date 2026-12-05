"""Independent Art Ducko indexed PNG / ASCII / ANSI exporter; Python stdlib only.

Input: {kind:pixel,width,height,palette:[#RRGGBB],pixels:[[index]],transparent:null|index}
or {kind:terminal,width,height,profile:ascii|ansi16,cells:[[[glyph,fg,bg]]]}
Output directory must not exist. Source is never modified. No network or image API.
"""
import argparse
import binascii
import hashlib
import json
from pathlib import Path
import struct
import zlib


def check(ok, message):
    if not ok:
        raise ValueError(message)


def number(n, lo, hi):
    return type(n) is int and lo <= n <= hi


def validate(p):
    check(type(p) is dict, 'project object required')
    w,h=p.get('width'),p.get('height')
    check(number(w,1,1024) and number(h,1,1024) and w*h<=262144, 'dimensions must be 1..1024 and at most 262144 cells')
    if p.get('kind')=='pixel':
        check(set(p)=={'kind','width','height','palette','pixels','transparent'},'pixel fields')
        palette=p['palette']
        check(type(palette) is list and 1<=len(palette)<=256,'palette size')
        import re
        check(all(type(c) is str and re.fullmatch('#[0-9a-fA-F]{6}',c) for c in palette),'palette colors')
        check(len(set(c.lower() for c in palette))==len(palette),'duplicate colors')
        check(p['transparent'] is None or number(p['transparent'],0,len(palette)-1),'transparency index')
        rows=p['pixels']
        check(type(rows) is list and len(rows)==h,'pixel rows')
        check(all(type(row) is list and len(row)==w and all(number(i,0,len(palette)-1) for i in row) for row in rows),'pixel grid')
    elif p.get('kind')=='terminal':
        check(set(p)=={'kind','width','height','profile','cells'},'terminal fields')
        check(p['profile'] in ('ascii','ansi16'),'profile')
        rows=p['cells'];check(type(rows) is list and len(rows)==h,'cell rows')
        for row in rows:
            check(type(row) is list and len(row)==w,'cell columns')
            for cell in row:
                check(type(cell) is list and len(cell)==3,'cell fields')
                glyph,fg,bg=cell
                check(type(glyph) is str and len(glyph)==1 and 32<=ord(glyph)<=126,'printable ASCII only')
                check(number(fg,0,15) and number(bg,0,15),'color numbers')
                check(p['profile']!='ascii' or (fg,bg)==(7,0),'plain ASCII colors')
    else:
        raise ValueError('unknown art kind')
    return p


def chunk(kind, data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',binascii.crc32(kind+data)&0xffffffff)


def render(p):
    validate(p)
    if p['kind']=='pixel':
        data=b'\x89PNG\r\n\x1a\n'
        data+=chunk(b'IHDR',struct.pack('>IIBBBBB',p['width'],p['height'],8,3,0,0,0))
        data+=chunk(b'PLTE',b''.join(bytes.fromhex(c[1:]) for c in p['palette']))
        if p['transparent'] is not None:
            alpha=bytearray([255]*len(p['palette']));alpha[p['transparent']]=0
            data+=chunk(b'tRNS',bytes(alpha))
        scan=b''.join(b'\0'+bytes(row) for row in p['pixels'])
        data+=chunk(b'IDAT',zlib.compress(scan))+chunk(b'IEND',b'')
        return {'art.png':data}
    plain='\n'.join(''.join(c[0] for c in row) for row in p['cells'])+'\n'
    result={'art.txt':plain.encode('ascii')}
    if p['profile']=='ansi16':
        out=[]
        for row in p['cells']:
            for glyph,fg,bg in row:
                f=(30+fg) if fg<8 else (90+fg-8)
                b=(40+bg) if bg<8 else (100+bg-8)
                out.append(f'\x1b[{f};{b}m{glyph}')
            out.append('\x1b[0m\n')
        result['art.ans']=''.join(out).encode('ascii')
    return result


def export(p, output):
    files=render(p)
    files['project.json']=(json.dumps(p,indent=2)+'\n').encode()
    files['receipt.json']=(json.dumps({'format':'art-ducko/discrete-receipt/1',
        'files':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()},
        'artistic_acceptance':'not_assessed'},indent=2)+'\n').encode()
    destination=Path(output);destination.mkdir(parents=False,exist_ok=False)
    for name,data in files.items():
        (destination/name).write_bytes(data)
    return sorted(files)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source');parser.add_argument('output');args=parser.parse_args()
    print(json.dumps(export(json.loads(Path(args.source).read_text()),args.output)))
