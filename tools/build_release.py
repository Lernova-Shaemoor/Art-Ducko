"""Build the complete set of Art Ducko release downloads from one checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time
import re
from zipfile import ZipFile

from build import ROOT, archive, build_core, construct, source_lock
from loader import CORE, Reader, require


def package_path(directory, kind, identity):
    prefix = f'art_ducko_{kind}_{identity}_'
    candidates = [p for p in directory.glob(prefix + '*.zip')
                  if re.fullmatch(r'[0-9]{10}(?:[0-9]{9})?', p.stem[len(prefix):])]
    require(len(candidates) == 1, 'expected exactly one dated ZIP for ' + identity)
    return candidates[0]


def package_epoch(history, digest, now):
    require(all(re.fullmatch(r'[0-9a-f]{64}', key) and isinstance(value, str)
                and re.fullmatch(r'[0-9]{10}(?:[0-9]{9})?', value)
                for key, value in history.items())
            and len(set(history.values())) == len(history), 'invalid package timestamps')
    if digest not in history:
        latest = max((int(value[:10]) for value in history.values()), default=0)
        history[digest] = str(max(now, latest + 1))
    return history[digest]


def build_release(root, output, *, record_timestamps=False):
    root = Path(root).resolve()
    with source_lock(root / 'BOOT.txt'):
        _build_release(root, Path(output).resolve(), record_timestamps)


def _build_release(root, output, record_timestamps):
    require(not output.exists() and output.parent.is_dir(), 'choose a new output directory')
    config = json.loads((root / 'release.json').read_bytes())
    histories = config.setdefault('package_timestamps', {})
    now = int(time.time())
    changed = False
    bundled = config.get('app_only_projects', [])
    require(isinstance(bundled, list) and all(isinstance(name, str) for name in bundled)
            and len(set(bundled)) == len(bundled), 'invalid app-only projects')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        release = Path(tmp) / 'release'
        release.mkdir()
        core = build_core(root)
        (release / CORE).write_bytes(core)
        for name in ('BOOT.txt', 'LICENSE.txt', 'NOTICE.txt'):
            shutil.copyfile(root / name, release / name)
        packages = 0
        for kind, pattern in [('project', 'projects/*/manifest.json'), ('app', 'apps/*/app.json')]:
            for manifest in sorted(root.glob(pattern)):
                identity = manifest.parent.name
                require(json.loads(manifest.read_bytes())['id'] == identity,
                        f'{manifest}: manifest ID differs from directory name')
                if kind == 'project' and identity in bundled:
                    continue
                built = construct(root, core=core, **{kind + '_id': identity})
                raw = archive(built)
                digest = hashlib.sha256(raw).hexdigest()
                prefix = f'art_ducko_{kind}_{identity}'
                history = histories.setdefault(prefix, {})
                if digest not in history:
                    require(record_timestamps, f'new ZIP bytes for {identity}; build with --record-timestamps and commit release.json')
                    changed = True
                epoch = package_epoch(history, digest, now)
                path = release / f'{prefix}_{epoch}.zip'
                path.write_bytes(raw)
                Reader(path, expected_project=identity)
                with ZipFile(path) as contents:
                    require(contents.read(CORE) == core, f'{path.name}: inconsistent Core')
                packages += 1
        require(packages > 0, 'no declared project or app to release')
        sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n'
                for p in sorted(release.iterdir())]
        (release / 'SHA256SUMS').write_bytes(''.join(sums).encode('ascii'))
        if changed:
            with tempfile.NamedTemporaryFile(dir=root, delete=False, mode='w') as file:
                json.dump(config, file, indent=2, ensure_ascii=False)
                file.write('\n')
            Path(file.name).replace(root / 'release.json')
        release.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--record-timestamps', action='store_true',
                        help='record previously unseen ZIP revisions in release.json')
    args = parser.parse_args()
    build_release(ROOT, args.output, record_timestamps=args.record_timestamps)
