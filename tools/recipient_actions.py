"""Render a recipient workflow and build its declared targets on GitHub Actions."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def workflow(repository_id):
    if not re.fullmatch(r'[1-9][0-9]*', repository_id) or repository_id == '1468925489':
        raise ValueError('Supply the verified numeric ID of the recipient repository')
    source = (ROOT / 'adapters/github/recipient-build.yml').read_text(encoding='utf-8')
    if source.count('__RECIPIENT_ID__') != 1:
        raise ValueError('Expected one recipient repository ID binding')
    return source.replace('__RECIPIENT_ID__', repository_id)


def targets():
    entries = []
    for kind, pattern in [('project', 'projects/*/manifest.json'), ('app', 'apps/*/app.json')]:
        for path in sorted(ROOT.glob(pattern)):
            identity = path.parent.name
            if json.loads(path.read_bytes())['id'] != identity:
                raise ValueError(f'{path}: manifest ID differs from directory name')
            entries.append({'kind': kind, 'id': identity})
    if not entries:
        raise ValueError('No project or app manifests found')
    return {'include': entries}


def package(kind, identity, output):
    if output.exists():
        raise ValueError('Choose a fresh build directory')
    command = [sys.executable, ROOT / 'tools/build.py', f'--{kind}={identity}', '--output', output]
    subprocess.run(command, check=True)
    subprocess.run([*command, '--check'], check=True)
    receipt = json.loads((output / 'RELEASES.json').read_bytes())
    archive, = output.glob('*.zip')
    if receipt['project_id'] != identity or receipt['archive']['file'] != archive.name:
        raise ValueError('Built archive differs from requested target')
    subprocess.run([sys.executable, ROOT / 'tools/loader.py', archive, 'boot'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('workflow').add_argument('repository_id')
    commands.add_parser('targets')
    build = commands.add_parser('package')
    build.add_argument('kind', choices=['project', 'app'])
    build.add_argument('identity')
    build.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.action == 'workflow':
        sys.stdout.write(workflow(args.repository_id))
    elif args.action == 'targets':
        print('targets=' + json.dumps(targets(), separators=(',', ':')))
    else:
        package(args.kind, args.identity, args.output)
