"""Inspect or extract a pinned Art Ducko source tree alongside a development workspace."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile


def git(*args):
    return subprocess.run(['git', '--no-replace-objects', *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def tree_id(ref):
    if not ref or ref.startswith('-'):
        raise ValueError('expected a Git tree reference')
    return git('rev-parse', '--verify', '--end-of-options', ref + '^{tree}').decode().strip()


def entries(tree):
    result = {}
    for raw in git('ls-tree', '-r', '-z', tree).split(b'\0'):
        if raw:
            metadata, name = raw.split(b'\t', 1)
            mode, _, oid = metadata.decode().split()
            result[os.fsdecode(name)] = (mode, oid)
    return result


def components(records, directory):
    leaf = {'apps': 'app.json', 'projects': 'manifest.json'}[directory]
    return sorted(parts[1] for path in records
                  if len(parts := path.split('/')) == 3 and parts[0] == directory and parts[2] == leaf)


def selected_items(files):
    items, workspaces = [], set()
    for path in files:
        ledger = json.loads(path.read_bytes())
        if ledger.get('format') != 'ads/workspace-collections/1':
            raise ValueError('unsupported workspace inventory format')
        scope = (ledger['owner'], ledger['project'])
        if not all(isinstance(v, str) and v for v in scope) or scope in workspaces:
            raise ValueError('invalid or duplicate workspace inventory scope')
        workspaces.add(scope)
        for identity, revision in ledger['selected'].items():
            row = ledger['revisions'][identity][revision]
            canonical = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            if row['id'] != identity or hashlib.sha256(canonical.encode()).hexdigest() != revision:
                raise ValueError('workspace item revision differs from inventory')
            items.append(dict(owner=scope[0], project=scope[1], kind=row['kind'], id=identity, revision=revision))
    return {'provided': bool(files), 'selected': items}


def compare(baseline, candidate, workspace, inventories):
    approved = entries(baseline)
    current = entries(candidate)
    source = entries(workspace)
    additions = {k: sorted(set(components(source, k)) - set(components(approved, k)))
                 for k in ('apps', 'projects')}
    extra_roots = tuple(f'{kind}/{name}/' for kind, rows in additions.items() for name in rows)
    changes = {'modified': [], 'removed': []}
    unclassified = []
    for path in sorted(approved.keys() | current.keys()):
        if approved.get(path) != current.get(path):
            if path in approved:
                changes['removed' if path not in current else 'modified'].append(path)
            elif not path.startswith(extra_roots):
                unclassified.append(path)
    return dict(approved_tree=baseline, candidate_tree=candidate, workspace_tree=workspace,
                approved_files=len(approved), approved_apps=components(approved, 'apps'),
                approved_projects=components(approved, 'projects'), candidate_changes=changes,
                workspace_only_components=additions, unclassified_additions=unclassified,
                workspace_items=selected_items(inventories))


def extract(tree, destination):
    repo = Path(os.fsdecode(git('rev-parse', '--show-toplevel')).strip()).resolve()
    destination = destination.absolute()
    parent = destination.parent.resolve(strict=True)
    if (parent / destination.name).is_relative_to(repo):
        raise ValueError('choose a new destination outside the working checkout')
    if destination.exists() or destination.is_symlink():
        raise ValueError('destination already exists')
    with tempfile.TemporaryDirectory(dir=parent) as folder:
        staged = Path(folder) / 'source'
        staged.mkdir()
        for name, (mode, oid) in entries(tree).items():
            relative = PurePosixPath(name)
            if (mode not in ('100644', '100755') or relative.is_absolute()
                    or any(p.lower() in ('.git', '..') for p in relative.parts)
                    or '\\' in name):
                raise ValueError('unsupported edition entry: ' + name)
            data = git('cat-file', 'blob', oid)
            path = staged / relative
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
            path.chmod(int(mode, 8) & 0o777)
        # Reserve the name exclusively. A concurrent caller or an existing directory always wins.
        destination.mkdir()
        try:
            staged.replace(destination)
        except OSError:
            destination.rmdir()
            raise


def verify_downloads(manifest, folder):
    expected = manifest['downloads']
    if not expected or {p.name for p in folder.iterdir()} != set(expected):
        raise ValueError('release file inventory differs from the approved manifest')
    for name, sha in expected.items():
        path = folder / name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError('approved download mismatch: ' + name)
    return {'verified_downloads': len(expected)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    pin = parser.add_mutually_exclusive_group(required=True)
    pin.add_argument('--manifest', type=Path, help='reviewed release manifest with public_tree and downloads')
    pin.add_argument('--tree', help='full published Git tree ID')
    actions = parser.add_subparsers(dest='action', required=True)
    status = actions.add_parser('status')
    status.add_argument('--candidate', default='HEAD', help='candidate edition tree or ref:path')
    status.add_argument('--workspace', default='HEAD', help='source tree containing apps/ and projects/')
    status.add_argument('--workspace-inventory', type=Path, action='append', default=[],
                        help='explicitly authorized project collection ledger (repeatable)')
    actions.add_parser('extract').add_argument('destination', type=Path)
    actions.add_parser('verify-downloads').add_argument('directory', type=Path)
    args = parser.parse_args()
    try:
        manifest = json.loads(args.manifest.read_bytes()) if args.manifest else {}
        pin = manifest['public_tree'] if args.manifest else args.tree
        if not isinstance(pin, str) or not re.fullmatch('[0-9a-f]{40}', pin):
            raise ValueError('pin must be the full approved tree ID')
        if args.action == 'verify-downloads':
            if not args.manifest:
                raise ValueError('download verification needs the release manifest')
            report = verify_downloads(manifest, args.directory)
        else:
            if tree_id(pin) != pin:
                raise ValueError('approved pin must identify a tree object')
            if args.action == 'status':
                # A ref:path already addresses a subtree; resolve the ref before peeling it.
                def resolve(spec):
                    if spec.startswith('-'):
                        raise ValueError('invalid tree reference')
                    oid = git('rev-parse', '--verify', '--end-of-options', spec).decode().strip()
                    return tree_id(oid)
                report = compare(pin, resolve(args.candidate), resolve(args.workspace), args.workspace_inventory)
            else:
                extract(pin, args.destination)
                report = {'approved_tree': pin, 'destination': str(args.destination)}
        print(json.dumps(report, indent=2))
    except (OSError, KeyError, TypeError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, str(exc) + '\n')


if __name__ == '__main__':
    main()
