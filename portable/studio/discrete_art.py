#!/usr/bin/env python3
"""Art Ducko data-only pixel/cell Brush, supplied by the installed Reference.

Pillow owns raster primitives/codecs; pyte independently decodes emitted terminal
streams. This release has no layers, animation or historical profiles.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

SCHEMA = "art-ducko.discrete-art/v1"
READABLE_SCHEMAS = (SCHEMA,)
PROFILES = ("ascii", "ansi16-ascii")
MAX_CELLS = 262144
MAX_OPERATIONS = 4096
# Preview theme only: ANSI color numbers do not standardize physical RGB values.
THEME = ["#000000", "#cd0000", "#00cd00", "#cdcd00", "#0000ee", "#cd00cd",
         "#00cdcd", "#e5e5e5", "#7f7f7f", "#ff0000", "#00ff00", "#ffff00",
         "#5c5cff", "#ff00ff", "#00ffff", "#ffffff"]
NAMES = ["black", "red", "green", "brown", "blue", "magenta", "cyan", "white"]
COLOR_NAMES = NAMES + ["bright" + name for name in NAMES]


class ArtError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ArtError(message)


def integer(value, low, high, name):
    require(type(value) is int and low <= value <= high,
            f"{name} must be an integer in [{low}, {high}]")
    return value


def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names),
            "expected fields: " + ", ".join(names))


def dimensions(width, height):
    integer(width, 1, 1024, "width")
    integer(height, 1, 1024, "height")
    require(width * height <= MAX_CELLS, "canvas exceeds prototype cell budget")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(project):
    return hashlib.sha256(canonical(project)).hexdigest()


def validate(project):
    common = ["schema", "kind", "width", "height", "revision", "parent_sha256"]
    require(type(project) is dict, "project must be an object")
    kind = project.get("kind")
    require(kind in ("pixel", "terminal"), "unknown project kind")
    fields(project, common + (["palette", "transparent_index", "pixels"] if kind == "pixel"
                              else ["profile", "cell_aspect", "cells"]))
    require(project["schema"] in READABLE_SCHEMAS, "unsupported schema")
    dimensions(project["width"], project["height"])
    integer(project["revision"], 0, 2**31 - 1, "revision")
    parent = project["parent_sha256"]
    require(parent is None or (type(parent) is str and re.fullmatch("[0-9a-f]{64}", parent)),
            "invalid parent digest")
    require((project["revision"] == 0) == (parent is None), "revision/parent mismatch")
    count = project["width"] * project["height"]
    if kind == "pixel":
        palette = project["palette"]
        require(type(palette) is list and 1 <= len(palette) <= 256, "palette size 1..256")
        require(all(type(c) is str and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in palette),
                "palette entries must be #RRGGBB")
        require(len({c.lower() for c in palette}) == len(palette), "duplicate palette colors")
        if project["transparent_index"] is not None:
            integer(project["transparent_index"], 0, len(palette) - 1, "transparent_index")
        values = project["pixels"]
        require(type(values) is list and len(values) == count, "pixel count mismatch")
        for value in values:
            integer(value, 0, len(palette) - 1, "pixel index")
    else:
        require(project["profile"] in PROFILES, "unsupported terminal profile")
        aspect = project["cell_aspect"]
        require(type(aspect) in (int, float) and math.isfinite(aspect) and .1 <= aspect <= 4,
                "cell_aspect is width/height in [0.1, 4]")
        cells = project["cells"]
        require(type(cells) is list and len(cells) == count, "cell count mismatch")
        for cell in cells:
            validate_cell(cell, project["profile"])
    return project


def validate_cell(cell, profile):
    require(type(cell) is list and len(cell) == 3, "cell must be [glyph, foreground, background]")
    glyph, fg, bg = cell
    require(type(glyph) is str and len(glyph) == 1 and 32 <= ord(glyph) <= 126,
            "this profile accepts printable 7-bit ASCII glyphs only")
    integer(fg, 0, 15, "foreground")
    integer(bg, 0, 15, "background")
    require(profile != "ascii" or (fg, bg) == (7, 0), "plain ASCII has no color attributes")


def create(spec):
    require(type(spec) is dict and spec.get("kind") in ("pixel", "terminal"), "invalid create spec")
    common = ["kind", "width", "height"]
    pixel = spec["kind"] == "pixel"
    fields(spec, common + (["palette", "transparent_index", "background"] if pixel
                           else ["profile", "cell_aspect"]))
    dimensions(spec["width"], spec["height"])
    p = {"schema": SCHEMA, **copy.deepcopy(spec), "revision": 0, "parent_sha256": None}
    count = p["width"] * p["height"]
    if pixel:
        p["pixels"] = [p.pop("background")] * count
    else:
        p["cells"] = [[" ", 7, 0] for _ in range(count)]
    return validate(p)


def point(p, x, y):
    return (integer(x, 0, p["width"] - 1, "x"), integer(y, 0, p["height"] - 1, "y"))


def box(p, value):
    require(type(value) is list and len(value) == 4, "box must be [left,top,right,bottom]")
    x0, y0 = point(p, *value[:2])
    x1, y1 = point(p, *value[2:])
    require(x0 <= x1 and y0 <= y1, "reversed inclusive box")
    return x0, y0, x1, y1


def pixel_image(p):
    image = Image.new("P", (p["width"], p["height"]))
    palette = [int(c[i:i+2], 16) for c in p["palette"] for i in (1, 3, 5)]
    image.putpalette(palette + [0] * (768 - len(palette)))
    image.putdata(p["pixels"])
    if p["transparent_index"] is not None:
        image.info["transparency"] = p["transparent_index"]
    return image


def apply(project, batch):
    """Pure all-or-nothing transaction. Caller retains prior project for undo/branching."""
    validate(project)
    fields(batch, ["base_sha256", "operations"])
    require(batch["base_sha256"] == digest(project), "stale base digest")
    ops = batch["operations"]
    require(type(ops) is list and 1 <= len(ops) <= MAX_OPERATIONS, "invalid operation count")
    p = copy.deepcopy(project)
    image = pixel_image(p) if p["kind"] == "pixel" else None
    for number, op in enumerate(ops):
        try:
            require(type(op) is dict and type(op.get("op")) is str, "invalid operation")
            name = op["op"]
            if image is not None:
                require(name in ("set_pixel", "line", "rectangle", "ellipse", "flood_fill",
                                 "replace_color", "flip", "set_palette"), "unsupported pixel operation")
                if name == "set_palette":
                    fields(op, ["op", "colors"])
                    candidate = {**p, "palette": copy.deepcopy(op["colors"]),
                                 "pixels": list(image.getdata())}
                    validate(candidate)
                    p["palette"] = candidate["palette"]
                    image = pixel_image(candidate)
                    continue
                if name == "flip":
                    fields(op, ["op", "axis"])
                    require(op["axis"] in ("horizontal", "vertical"), "invalid axis")
                    image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT if op["axis"] == "horizontal"
                                            else Image.Transpose.FLIP_TOP_BOTTOM)
                    continue
                index = integer(op.get("index"), 0, len(p["palette"]) - 1, "index")
                if name in ("set_pixel", "flood_fill"):
                    fields(op, ["op", "x", "y", "index"])
                    xy = point(p, op["x"], op["y"])
                    if name == "set_pixel":
                        image.putpixel(xy, index)
                    else:
                        ImageDraw.floodfill(image, xy, index, thresh=0)
                elif name in ("rectangle", "ellipse"):
                    fields(op, ["op", "box", "index", "filled"])
                    bounds = box(p, op["box"])
                    require(type(op["filled"]) is bool, "filled must be boolean")
                    getattr(ImageDraw.Draw(image), name)(bounds, fill=index if op["filled"] else None,
                                                        outline=index)
                elif name == "line":
                    fields(op, ["op", "points", "index"])
                    require(type(op["points"]) is list and 2 <= len(op["points"]) <= 1024,
                            "line needs 2..1024 points")
                    pts = []
                    for xy in op["points"]:
                        require(type(xy) is list and len(xy) == 2, "point needs x,y")
                        pts.append(point(p, *xy))
                    ImageDraw.Draw(image).line(pts, fill=index, width=1)
                elif name == "replace_color":
                    fields(op, ["op", "old_index", "index"])
                    old = integer(op["old_index"], 0, len(p["palette"]) - 1, "old_index")
                    image.putdata([index if v == old else v for v in image.getdata()])
            else:
                require(name in ("set_cell", "text", "fill_rect"), "unsupported cell operation")
                if name == "set_cell":
                    fields(op, ["op", "x", "y", "cell"])
                    x, y = point(p, op["x"], op["y"])
                    validate_cell(op["cell"], p["profile"])
                    p["cells"][y*p["width"]+x] = copy.deepcopy(op["cell"])
                elif name == "fill_rect":
                    fields(op, ["op", "box", "cell"])
                    x0, y0, x1, y1 = box(p, op["box"])
                    validate_cell(op["cell"], p["profile"])
                    for y in range(y0, y1+1):
                        for x in range(x0, x1+1):
                            p["cells"][y*p["width"]+x] = copy.deepcopy(op["cell"])
                else:
                    fields(op, ["op", "x", "y", "text", "fg", "bg"])
                    x, y = point(p, op["x"], op["y"])
                    require(type(op["text"]) is str and 1 <= len(op["text"]) <= p["width"]-x,
                            "text must fit one row")
                    for offset, char in enumerate(op["text"]):
                        cell = [char, op["fg"], op["bg"]]
                        validate_cell(cell, p["profile"])
                        p["cells"][y*p["width"]+x+offset] = cell
        except (ArtError, KeyError, TypeError) as exc:
            raise ArtError(f"operation {number}: {exc}") from exc
    if image is not None:
        p["pixels"] = list(image.getdata())
    p["schema"] = SCHEMA
    p["revision"] += 1
    p["parent_sha256"] = digest(project)
    return validate(p)


def convert_png(path, columns, profile="ascii", cell_aspect=.5, matte="#000000", ramp=" .:-=+*#%@"):
    """Baseline luminance conversion, not the existing contour-aware make-ascii procedure."""
    integer(columns, 1, 1024, "columns")
    require(type(cell_aspect) in (int, float) and math.isfinite(cell_aspect) and .1 <= cell_aspect <= 4,
            "invalid cell aspect")
    require(type(matte) is str and re.fullmatch(r"#[0-9a-fA-F]{6}", matte), "matte must be #RRGGBB")
    require(type(ramp) is str and 2 <= len(ramp) <= 95 and len(set(ramp)) == len(ramp), "invalid ramp")
    for c in ramp:
        validate_cell([c, 7, 0], "ascii")
    with Image.open(path) as source:
        require(source.format == "PNG" and getattr(source, "n_frames", 1) == 1,
                "prototype accepts single-frame PNG only; animation is not silently discarded")
        require(source.width*source.height <= 16_777_216, "input exceeds 16 megapixels")
        source = ImageOps.exif_transpose(source).convert("RGBA")
        rows = max(1, math.floor(source.height/source.width * columns * cell_aspect + .5))
        p = create(dict(kind="terminal", width=columns, height=rows, profile=profile,
                        cell_aspect=cell_aspect))
        backdrop = Image.new("RGBA", source.size, matte)
        rgb = Image.alpha_composite(backdrop, source).convert("RGB").resize(
            (columns, rows), Image.Resampling.BOX)
    # Luminance samples select printable glyph density; theme nearest color is baseline only.
    colors = [tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in THEME]
    for n, (r, g, b) in enumerate(rgb.getdata()):
        value = (299*r + 587*g + 114*b)/1000
        char = ramp[min(len(ramp)-1, int(value*(len(ramp)-1)/255 + .5))]
        fg = 7 if profile == "ascii" else min(range(16), key=lambda i:
                    sum((a-z)**2 for a,z in zip(colors[i], (r,g,b))))
        p["cells"][n] = [char, fg, 0]
    return validate(p)


def terminal_bytes(p):
    validate(p)
    require(p["kind"] == "terminal", "terminal project required")
    w, h = p["width"], p["height"]
    if p["profile"] == "ascii":
        return "\r\n".join("".join(c[0] for c in p["cells"][y*w:(y+1)*w]) for y in range(h)).encode("ascii")
    parts = ["\x1b[0m\x1b[2J"]
    for y in range(h):
        parts.append(f"\x1b[{y+1};1H")
        previous = None
        for char, fg, bg in p["cells"][y*w:(y+1)*w]:
            if (fg, bg) != previous:
                parts.append(f"\x1b[{30+fg if fg<8 else 90+fg-8};{40+bg if bg<8 else 100+bg-8}m")
                previous = (fg, bg)
            parts.append(char)
    return ("".join(parts)+"\x1b[0m").encode("ascii")


def decode_terminal(data, width, height, profile):
    """Strict profile screening, then independent pyte emulation of actual exported bytes."""
    import pyte
    dimensions(width, height)
    require(profile in PROFILES, "unsupported terminal profile")
    require(type(data) is bytes and len(data) <= MAX_CELLS*32, "invalid stream size")
    try:
        text = data.decode("ascii")
    except UnicodeError as exc:
        raise ArtError("non-ASCII stream") from exc
    if profile == "ascii":
        rows = text.split("\r\n")
        require(len(rows) == height and all(len(row) == width for row in rows), "text dimensions mismatch")
        require(all(32 <= ord(c) <= 126 for row in rows for c in row), "unsupported ASCII control")
    else:
        pos = 0
        while pos < len(text):
            if 32 <= ord(text[pos]) <= 126:
                pos += 1
                continue
            m = re.match(r"\x1b\[([0-9;]*)([HmJ])", text[pos:])
            require(m is not None, "unsupported terminal control")
            values, command = m.groups()
            require(all(v.isdigit() for v in values.split(";")), "invalid control arguments")
            args = [int(v) for v in values.split(";")]
            if command == "H":
                require(len(args) == 2 and 1 <= args[0] <= height and 1 <= args[1] <= width,
                        "cursor outside canvas")
            elif command == "J":
                require(args == [2], "only erase-display 2 supported")
            else:
                require(args == [0] or (len(args) == 2 and args[0] in list(range(30,38))+list(range(90,98))
                        and args[1] in list(range(40,48))+list(range(100,108))), "unsupported SGR")
            pos += m.end()
    screen = pyte.Screen(width, height)
    pyte.Stream(screen).feed(text)
    result = []
    for y in range(height):
        for x in range(width):
            c = screen.buffer[y][x]
            # pyte 0.8.2 BG_AIXTERM[105] spells this internal label incorrectly.
            # Normalize that label only; the independently decoded SGR number is 13.
            fg = 7 if c.fg == "default" else COLOR_NAMES.index(c.fg)
            bg_name = "brightmagenta" if c.bg == "bfightmagenta" else c.bg
            bg = 0 if bg_name == "default" else COLOR_NAMES.index(bg_name)
            require(not any((c.bold, c.italics, c.underscore, c.reverse, c.blink)), "unexpected attributes")
            result.append([c.data, fg, bg])
    return result


def inspect(project, region=None):
    validate(project)
    values = project["pixels"] if project["kind"] == "pixel" else project["cells"]
    result = {"kind": project["kind"], "width": project["width"], "height": project["height"],
            "revision": project["revision"], "sha256": digest(project),
            "used_indices" if project["kind"] == "pixel" else "used_glyphs":
                sorted(set(values if project["kind"] == "pixel" else (c[0] for c in values)))}
    if project["kind"] == "pixel":
        result.update(palette=project["palette"], transparent_index=project["transparent_index"])
    else:
        result.update(profile=project["profile"], cell_aspect=project["cell_aspect"])
    if region is not None:
        x0, y0, x1, y1 = box(project, region)
        require((x1-x0+1)*(y1-y0+1) <= 4096, "inspection region exceeds 4096 cells")
        result["region"] = {"box": region, "rows": [
            values[y*project["width"]+x0:y*project["width"]+x1+1] for y in range(y0,y1+1)]}
    return result


def compare(before, after):
    validate(before); validate(after)
    require((before["kind"], before["width"], before["height"]) ==
            (after["kind"], after["width"], after["height"]), "comparison requires matching kind/grid")
    field = "pixels" if before["kind"] == "pixel" else "cells"
    changed = [i for i,(a,b) in enumerate(zip(before[field],after[field])) if a != b]
    metadata = [key for key in before if key not in (field, "revision", "parent_sha256")
                and before[key] != after[key]]
    return {"before_sha256": digest(before), "after_sha256": digest(after),
            "changed_cells": len(changed), "unchanged_cells": len(before[field])-len(changed),
            "changed_metadata": metadata, "sample_truncated": len(changed)>128,
            "sample": [{"x": i%before["width"], "y": i//before["width"],
                        "before": before[field][i], "after": after[field][i]} for i in changed[:128]]}


def save(project, path):
    validate(project)
    data = canonical(project)+b"\n"
    with Path(path).open("xb") as handle:
        handle.write(data)


def _unique(pairs):
    d = {}
    for key, value in pairs:
        require(key not in d, "duplicate JSON key")
        d[key] = value
    return d


def read_json(path):
    require(Path(path).stat().st_size <= 16_777_216, "JSON exceeds 16 MiB")
    return json.loads(Path(path).read_text(), object_pairs_hook=_unique)


def open_project(source):
    """Resolve an explicit master, or an exported artifact with its exact local receipt.

    Never guess a master from a recent filename, arbitrary adjacent JSON or pixels.
    """
    source = Path(source).resolve()
    if source.suffix.lower() == ".json":
        return validate(read_json(source)), source
    require(source.name in ("preview.png", "art.png", "art.txt", "art.ans"),
            "select the editable project.json or an intact export bundle")
    receipt = read_json(source.parent/"report.json")
    require(type(receipt) is dict and type(receipt.get("files")) is dict,
            "missing export file inventory")
    files = receipt["files"]
    require(set(files) in ({"project.json", "preview.png", "art.png"},
                          {"project.json", "preview.png", "art.txt"},
                          {"project.json", "preview.png", "art.ans"}), "invalid export inventory")
    require(source.name in files, "selected artifact is not part of this export")
    for name, expected in files.items():
        actual = hashlib.sha256((source.parent/name).read_bytes()).hexdigest()
        require(actual == expected, "export file changed: " + name)
    master = source.parent/"project.json"
    project = validate(read_json(master))
    require(digest(project) == receipt.get("sha256"), "export project identity mismatch")
    return project, master


def doctor():
    """Exercise actual codecs/emulation, not just dependency imports."""
    from io import BytesIO
    import importlib.metadata
    versions = {name: importlib.metadata.version(name) for name in ("Pillow", "pyte", "wcwidth")}
    p = create(dict(kind="pixel", width=2, height=1, palette=["#000000", "#ffffff"],
                    transparent_index=0, background=0))
    p["pixels"][1] = 1
    buffer = BytesIO(); pixel_image(p).save(buffer, format="PNG"); buffer.seek(0)
    with Image.open(buffer) as actual:
        require(actual.mode == "P" and list(actual.getdata()) == [0,1]
                and actual.info["transparency"] == 0, "PNG preflight failed")
    t = create(dict(kind="terminal", width=16, height=16, profile="ansi16-ascii", cell_aspect=.5))
    t["cells"] = [["X", fg, bg] for bg in range(16) for fg in range(16)]
    require(decode_terminal(terminal_bytes(t),16,16,t["profile"]) == t["cells"], "ANSI preflight failed")
    return {"ready": True, "versions": versions, "png_roundtrip": "passed", "ansi_pairs": 256}


def export(project, destination, scale=8):
    import PIL
    import importlib.metadata
    validate(project)
    integer(scale, 1, 16, "scale")
    target = Path(destination)
    require(not target.exists(), "export destination already exists")
    require(target.parent.is_dir(), "export parent does not exist")
    stage = Path(tempfile.mkdtemp(prefix=".discrete-art-", dir=target.parent))
    try:
        save(project, stage/"project.json")
        report = {"schema": "art-ducko.discrete-art-export/v1", **inspect(project),
                  "pillow": PIL.__version__, "artistic_acceptance": "not_assessed"}
        if project["kind"] == "pixel":
            pixel_image(project).save(stage/"art.png", optimize=False)
            with Image.open(stage/"art.png") as actual:
                require(actual.mode == "P" and actual.size == (project["width"],project["height"]), "PNG grid mismatch")
                require(list(actual.getdata()) == project["pixels"], "PNG index mismatch")
                require(actual.info.get("transparency") == project["transparent_index"], "PNG alpha mismatch")
                expected = pixel_image(project).convert("RGBA")
                require(actual.convert("RGBA").tobytes() == expected.tobytes(), "PNG palette mismatch")
                actual.convert("RGBA").resize((actual.width*scale,actual.height*scale),
                                               Image.Resampling.NEAREST).save(stage/"preview.png")
            report["index_roundtrip"] = "passed"
        else:
            path = stage/("art.txt" if project["profile"] == "ascii" else "art.ans")
            path.write_bytes(terminal_bytes(project))
            cells = decode_terminal(path.read_bytes(),project["width"],project["height"],project["profile"])
            require(cells == project["cells"], "terminal emulator state differs from project")
            cell_h = 20
            cell_w = max(2, round(cell_h*project["cell_aspect"]))
            require(project["width"]*cell_w*project["height"]*cell_h <= 16_777_216, "preview exceeds pixel budget")
            preview = Image.new("RGB", (project["width"]*cell_w,project["height"]*cell_h))
            font = ImageFont.load_default(size=12)
            # Render each decoded cell into its own rectangle, clipping glyph overhang.
            for n,(glyph,fg,bg) in enumerate(cells):
                tile = Image.new("RGB", (cell_w,cell_h), THEME[bg])
                td = ImageDraw.Draw(tile)
                td.text((0,2),glyph,font=font,fill=THEME[fg])
                preview.paste(tile,((n%project["width"])*cell_w,(n//project["width"])*cell_h))
            preview.save(stage/"preview.png")
            report.update(emulator="pyte "+importlib.metadata.version("pyte"), cell_roundtrip="passed",
                          preview_theme=THEME, preview_cell_size=[cell_w,cell_h],
                          preview_font="Pillow default 12; no historical font claim")
        report["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(stage.iterdir())}
        (stage/"report.json").write_text(json.dumps(report,indent=2)+"\n")
        require(not target.exists(), "export destination appeared during export")
        stage.rename(target)
        return report
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command",required=True)
    sub.add_parser("doctor")
    c = sub.add_parser("compare"); c.add_argument("source"); c.add_argument("other")
    for name in ("new", "inspect", "edit", "export"):
        s = sub.add_parser(name);s.add_argument("source")
        if name == "edit":s.add_argument("batch")
        if name != "inspect":s.add_argument("output")
        else:s.add_argument("--box", type=int, nargs=4)
    s=sub.add_parser("convert-png");s.add_argument("source");s.add_argument("output")
    s.add_argument("--columns",type=int,required=True)
    s.add_argument("--profile",choices=PROFILES,default="ascii")
    s.add_argument("--cell-aspect",type=float,default=.5)
    args=parser.parse_args()
    try:
        if args.command == "doctor":
            print(json.dumps(doctor(),indent=2));return 0
        if args.command == "compare":
            print(json.dumps(compare(open_project(args.source)[0],open_project(args.other)[0]),indent=2));return 0
        if args.command == "convert-png":
            p=convert_png(args.source,args.columns,args.profile,args.cell_aspect);save(p,args.output)
        elif args.command == "new":
            p=create(read_json(args.source));save(p,args.output)
        else:
            p, master = open_project(args.source)
            if args.command == "inspect":
                print(json.dumps({**inspect(p,args.box),"editable_source":str(master)},indent=2));return 0
            if args.command == "edit":p=apply(p,read_json(args.batch));save(p,args.output)
            elif args.command == "export":
                print(json.dumps(export(p,args.output),indent=2));return 0
        print(json.dumps(inspect(p),indent=2));return 0
    except (ArtError, OSError, ValueError, ImportError) as exc:
        parser.exit(2,f"discrete-art: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
