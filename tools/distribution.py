"""Prepare verified, independently publishable releases from qualified downloads."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from build import ROOT
from build_release import package_path
from launch_notes import notes
from loader import require


def prepare(source, downloads, output, repository, tag, commit, run, only_app=None):
    config = json.loads((source / 'release.json').read_bytes())
    apps = sorted(p.parent.name for p in (source / 'apps').glob('*/app.json'))
    require(not only_app or only_app in set(apps) - {'system-builder'}, 'unknown independent app')
    output.mkdir()
    links = []
    remaining = {p.name for p in downloads.iterdir()} - {'SHA256SUMS'}
    plan = []
    sums = {}
    for line in (downloads / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        require(name not in sums, 'duplicate checksum entry')
        sums[name] = digest
    require(remaining == set(sums), 'unexpected qualification inventory')

    def delivery(release_tag, names, selected, extra=''):
        folder = output / release_tag
        folder.mkdir()
        for name in sorted(names):
            path = downloads / name
            require(hashlib.sha256(path.read_bytes()).hexdigest() == sums[name], 'checksum mismatch')
            shutil.copyfile(path, folder / name)
        (folder / 'SHA256SUMS').write_text(''.join(f'{sums[n]}  {n}\n' for n in sorted(names)))
        body = notes(source, folder, repository, release_tag, commit, run, selected=selected)
        (output / (release_tag + '.md')).write_text(body + extra)
        plan.append(release_tag)

    for app in apps:
        if app == 'system-builder':
            continue
        path = package_path(downloads, 'app', app)
        name = path.name
        epoch = path.stem.rsplit('_', 1)[1]
        remaining.remove(name)
        tag_id = app.encode('ascii').hex()
        app_tag = f'art-ducko-app-{tag_id}-{epoch}-{sums[name]}'
        title = config.get('product_names', {}).get(app, app)
        links.append(f'- [{title}](https://github.com/{repository}/releases/tag/{app_tag})')
        if not only_app or only_app == app:
            delivery(app_tag, [name], {app})
    if not only_app:
        extra = '\n## Independent app downloads\n\n' + '\n'.join(links) + '\n' if links else ''
        delivery(tag, remaining, {'system-builder'}, extra)
    (output / 'publish-order').write_text('\n'.join(plan) + '\n')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('downloads', type=Path)
    cli.add_argument('output', type=Path)
    for key in ('repository', 'tag', 'commit', 'run'):
        cli.add_argument('--' + key, required=True)
    cli.add_argument('--app')
    args = cli.parse_args()
    prepare(ROOT, args.downloads, args.output, args.repository, args.tag, args.commit, args.run, args.app)
