"""Create a role-neutral Art Ducko project or build an app from an explicit roster."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from author_app import create_app
from author_project import create_project
from build import ROOT, read_core_file, repository_spec
from loader import Reader, parse, require


def native_skill(package, workspace, selector, output):
    """Stage a host-native entry for a skill governed by the selected installed project."""
    reader = Reader(package)
    catalogue = reader.catalogue(workspace)
    require(selector in catalogue['selectors'], 'unknown project selector')
    scope = catalogue['workspace']
    selection = reader.resolve(scope + '::' + selector)
    identity = catalogue['selectors'][selector]
    record = next(r for r in selection['records'] if r['id'] == identity)
    require(record['kind'] == 'skill' and identity.startswith('skill.'), 'select a project Skill')
    name = identity.removeprefix('skill.')
    require(len(name) <= 64 and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name),
            'selected skill needs a compatible native name')
    qualified = scope + '::' + selector
    description = record['description'].strip()
    require(0 < len(description) <= 1024 and '<' not in description and '>' not in description,
            'selected skill needs a compatible native description')
    document = (
        f'---\nname: {json.dumps(name)}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n'
        f'Use the installed Art Ducko project package for app `{reader.project}`, release `{reader.release}`. '
        f'Use its embedded reader and existing area `{scope}`. If this package or scope '
        'is unavailable, identify the missing prerequisite.\n\n'
        f'Resolve `{qualified}` with that reader. Read the full procedure and its '
        'dependencies. Bind the caller’s inputs, apply its missing-input behavior, '
        'carry out the procedure and check its result. Use the project’s existing '
        'permissions and resource materialization route.\n')
    require(output.suffix.lower() == '.zip', 'supply a new ZIP destination')
    with TemporaryDirectory(dir=output.parent) as folder:
        staged = Path(folder) / 'skill.zip'
        with ZipFile(staged, 'w', ZIP_DEFLATED) as archive:
            archive.writestr(name + '/SKILL.md', document)
        os.link(staged, output)
    return dict(release=reader.release, workspace=scope, selector=qualified, skill=name, output=str(output))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = argparse.ArgumentParser(add_help=False)
    source.add_argument('--spec', type=Path, required=True, help='authored JSON specification')
    source.add_argument('--root', type=Path, default=ROOT, help='Art Ducko source directory')
    commands = parser.add_subparsers(dest='command', required=True)
    native = commands.add_parser('native-skill', help='stage a native Skill bound to a verified project procedure')
    native.add_argument('package', type=Path)
    native.add_argument('workspace')
    native.add_argument('selector')
    native.add_argument('output', type=Path)
    commands.add_parser('project', parents=[source], help='add an unassigned project to the source tree')
    app = commands.add_parser('app', parents=[source], help='build a named app from existing projects')
    app.add_argument('--output', type=Path, required=True, help='destination for app configuration and distribution')
    app.add_argument('--core-file', type=Path, help='embed this prebuilt architecture core')
    app.add_argument('--epoch', type=int, help='19-digit release timestamp for reproducible builds')
    args = parser.parse_args(argv)
    try:
        if args.command == 'native-skill':
            print(json.dumps(native_skill(args.package, args.workspace, args.selector, args.output), indent=2))
            return 0
        root, path = args.root.resolve(), args.spec.absolute()
        apps = root / 'apps'
        normalized = Path(os.path.abspath(path))
        if args.command == 'app' and (normalized.is_relative_to(apps)
                                      or Path(os.path.realpath(path)).is_relative_to(apps)):
            require(not any(p.is_symlink() for p in (path, *path.parents)), 'source symlink: ' + str(path))
            require(normalized == apps / normalized.parent.name / 'app.json',
                    'canonical app specification must be apps/<id>/app.json')
            spec = repository_spec(root, normalized.parent.name)
        else:
            spec = parse(path.read_bytes())
        require(isinstance(spec, dict), 'expected a JSON object for the specification')
        if args.command == 'project':
            result = create_project(args.root, spec)
        else:
            core = read_core_file(args.core_file) if args.core_file else None
            result = create_app(args.root, spec, args.output, epoch=args.epoch, core=core)
    except (OSError, ValueError, BadZipFile) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
