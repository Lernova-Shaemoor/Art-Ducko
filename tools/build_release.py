"""Build the complete set of Art Ducko release downloads from one checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

from build import ROOT, archive, build_core, construct
from loader import CORE, Reader, require


def build_release(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    require(not output.exists() and output.parent.is_dir(), 'choose a new output directory')
    config = json.loads((root / 'release.json').read_bytes())
    epoch = config['build_epoch']
    bundled = config.get('app_only_projects', [])
    require(isinstance(bundled, list) and all(isinstance(name, str) for name in bundled)
            and len(set(bundled)) == len(bundled), 'invalid app-only projects')
    require(isinstance(epoch, str) and len(epoch) == 19 and epoch.isascii()
            and epoch.isdigit() and epoch[0] != '0', 'expected a 19-digit build epoch')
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
                path = release / f'art_ducko_{kind}_{identity}_{epoch}.zip'
                built = construct(root, core=core, **{kind + '_id': identity})
                path.write_bytes(archive(built))
                Reader(path, expected_project=identity)
                with ZipFile(path) as contents:
                    require(contents.read(CORE) == core, f'{path.name}: inconsistent Core')
                packages += 1
        require(packages > 0, 'no declared project or app to release')
        sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n'
                for p in sorted(release.iterdir())]
        (release / 'SHA256SUMS').write_bytes(''.join(sums).encode('ascii'))
        release.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    build_release(ROOT, parser.parse_args().output)
