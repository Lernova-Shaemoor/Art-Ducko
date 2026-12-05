"""Stage the native Art Ducko compiler inputs without altering a source checkout."""
from pathlib import Path
import shutil

from build import RUNTIME_SCOPE, encoded, instruction_path, instructions, shared_vision, source, spec_roster, spec_statements
from loader import parse, require


def stage_source(root, destination):
    root, destination = Path(root).resolve(), Path(destination)
    destination.mkdir()
    for folder in ('characters', 'core', 'config', 'tools', 'libraries', 'projects'):
        (destination / folder).mkdir()
    names = ['LICENSE.txt', 'NOTICE.txt', 'interface_additions.json', 'core/runtime.md',
             instruction_path(root, 'core', 'SESSION_RULES.md'), 'tools/build.py', 'tools/characters.py', 'tools/loader.py']
    if shared_vision(root) is not None:
        names.append('VISION.md')
    names.extend(str(p.relative_to(root)) for p in (root / 'libraries').glob('*.json'))
    names.extend(str(p.relative_to(root)) for p in (root / 'characters').glob('*.md'))
    for name in names:
        shutil.copyfile(source(root, name), destination / name)
    adapters = root / 'adapters'
    if adapters.is_dir():
        for path in sorted(adapters.rglob('*.md')):
            relative = path.relative_to(root)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source(root, str(relative)), target)
    for role in ('entry', 'service'):
        for p in sorted((root / 'projects').glob('*/' + role + '/AGENTS.md')):
            name = p.relative_to(root)
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source(root, name.as_posix()), target)
    resources = root / 'portable'
    if resources.is_dir():
        require(not resources.is_symlink(), 'source symlink: portable')
        shutil.copytree(resources, destination / 'portable', symlinks=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))


def stage_app(source_root, spec):
    """Materialize the effective config and statements for an isolated build."""
    app = spec_roster(spec)
    (source_root / 'config/app.json').write_bytes(encoded(app))
    (source_root / 'config/initial_area.json').write_bytes(encoded(spec.get('initial_area')))
    rules_path = instruction_path(source_root, 'core', 'SESSION_RULES.md')
    rules = instructions(source_root, rules_path)
    for key, text in spec_statements(spec, rules, shared_vision(source_root)).items():
        if key == 'session_rules':
            (source_root / rules_path).write_text(RUNTIME_SCOPE + text, encoding='utf-8')
        else:
            (source_root / 'core' / (key.upper() + '.md')).write_text(text, encoding='utf-8')
    return app


def stage_projects(root, destination, projects):
    # An existing project can locate its interface outside its own directory.
    for project in dict.fromkeys(projects):
        name = 'projects/' + project + '/manifest.json'
        manifest = source(root, name)
        profile = parse(manifest.read_bytes())
        require(type(profile) is dict and isinstance(profile.get('interface'), str),
                'missing project interface: ' + project)
        inputs = [manifest, source(root, profile['interface'])]
        if shared_vision(root) is not None:
            inputs.append(source(root, instruction_path(root, f'projects/{project}', 'MISSION.md')))
        standalone = f'projects/{project}/standalone.json'
        if (root / standalone).exists() or (root / standalone).is_symlink():
            inputs.append(source(root, standalone))
        for origin in inputs:
            target = destination / origin.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, target)
