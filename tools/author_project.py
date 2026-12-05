"""Create one role-neutral project using the ordinary Art Ducko source and compiler."""
import os
from pathlib import Path
import re
import tempfile

from author_common import stage_app, stage_source
from build import RUNTIME_SCOPE, instruction_path, construct, encoded, prepared_core, read_sources, record_check, shared_vision, source, source_lock
from characters import read_character, validate_bindings
from loader import require


def strings(value, name):
    require(isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
            and len(value) == len(set(value)), 'expected distinct strings in ' + name)
    return value


def definition(spec):
    fields = {'id', 'title', 'description', 'mission'}
    optional = {'aliases', 'modules', 'requires', 'opening', 'activation', 'records', 'details',
                'standing_rules', 'resources', 'characters', 'voice', 'voice_definition', 'voice_examples',
                'service_text', 'service_requires', 'area_only_modules', 'user_guide'}
    require(isinstance(spec, dict) and fields <= spec.keys() <= fields | optional,
            'unknown or missing project specification fields')
    if 'user_guide' in spec:
        require(isinstance(spec['user_guide'], str) and spec['user_guide'].strip(), 'empty project user guide')
    for key in sorted(fields):
        require(isinstance(spec[key], str) and spec[key].strip(), 'missing project ' + key)
    project = spec['id']
    require(re.fullmatch(r'[a-z][a-z0-9_-]*', project), 'invalid project ID')
    context = 'context.' + project
    roles = validate_bindings(spec.get('characters', {}))
    if 'voice' in spec:
        require(isinstance(spec['voice'], str) and spec['voice'].strip(), 'missing project voice')
    local_voice = 'voice_definition' in spec or 'voice_examples' in spec
    if local_voice:
        require(type(spec.get('voice_definition')) is str and spec['voice_definition'].strip(),
                'missing project voice_definition')
        examples = strings(spec.get('voice_examples'), 'voice_examples')
        require(len(examples) >= 3, 'provide at least three contextual voice examples')
    for key in ('aliases', 'modules', 'requires', 'opening', 'activation'):
        strings(spec.get(key, []), key)
    require(context not in spec.get('modules', []), 'context module is included automatically')
    text = ['# ' + spec['title'], '## Mission', spec['mission']]
    if 'standing_rules' in spec:
        require(isinstance(spec['standing_rules'], str) and spec['standing_rules'].strip(),
                'standing_rules must be nonempty text')
        text.extend(['## Standing rules', spec['standing_rules']])
    if local_voice:
        text.extend(['## Working voice', spec['voice_definition'], '## Examples',
                     '\n'.join('- ' + example for example in examples)])
    entry = dict(id=context, kind='rule', requires=spec.get('requires', []),
                 text='\n\n'.join(text) + '\n', selectors=['project:' + project],
                 description=spec['description'])
    for field in ('service_text', 'service_requires'):
        if field in spec:
            entry[field] = spec[field]
    records = spec.get('records', [])
    require(isinstance(records, list), 'records must be an array')
    for record in records:
        require(isinstance(record, dict) and isinstance(record.get('kind'), str), 'invalid native record')
        record_check({field: value for field, value in record.items()
                      if field not in {'service_text', 'service_requires'}})
        require(record['kind'] != 'resource', 'declare file-backed resources under resources')
    resources = spec.get('resources', [])
    require(isinstance(resources, list), 'resources must be an array')
    for asset in resources:
        require(isinstance(asset, dict) and all(isinstance(asset.get(k), str) and asset[k].strip()
                for k in ('id', 'path', 'description')), 'invalid native resource')
        for key in ('requires', 'selectors'):
            strings(asset.get(key, []), key)
    library = dict(id=context, title=spec['title'] + ' context', description=spec['description'],
                   related=[], bundles={'entry': [context]}, records=[entry, *records], resources=resources)
    manifest = dict(id=project, title=spec['title'], description=spec['description'],
                    aliases=spec.get('aliases', []), modules=[context, *spec.get('modules', [])],
                    entry=context, opening=spec.get('opening', []),
                    interface=f'projects/{project}/interface.json')
    if 'voice' in spec:
        manifest['voice'] = spec['voice']
    if 'characters' in spec or 'voice' not in spec:
        manifest['characters'] = roles
    if 'area_only_modules' in spec:
        manifest['area_only_modules'] = strings(spec['area_only_modules'], 'area_only_modules')
    if 'activation' in spec:
        manifest['activation'] = spec['activation']
    return manifest, library


def check_target(root, path):
    target = root / path
    require(not any(p.is_symlink() for p in [target, *target.parents] if p.is_relative_to(root)),
            'symlink in project destination: ' + str(path))
    return target


def create_project(root, spec):
    root = Path(root).resolve()
    if type(spec) is dict and 'voice' not in spec and 'voice' in validate_bindings(spec.get('characters', {})):
        spec = {**spec, 'voice': read_character(root, spec['characters']['voice'], source).name}
    manifest, library = definition(spec)
    project = manifest['id']
    folder = Path('projects') / project
    manifest_path = folder / 'manifest.json'
    interface_path = folder / 'interface.json'
    module_path = Path('libraries') / (library['id'] + '.json')
    details = spec.get('details', {})
    require(isinstance(details, dict) and all(isinstance(row, dict) and
            row.keys() <= {'inputs', 'outputs', 'operands', 'aliases'} and
            all(isinstance(value, str) for value in row.values()) for row in details.values()),
            'invalid interface help details')
    documents = {}
    if shared_vision(root) is not None or 'user_guide' in spec:
        name = Path(instruction_path(root, folder.as_posix(), 'MISSION.md'))
        text = RUNTIME_SCOPE + spec['mission'] if name.name == 'AGENTS.md' else spec['mission']
        documents[name] = text
    if not (root / module_path).exists() or (root / folder / 'entry/AGENTS.md').is_file():
        entry = library['records'][0]
        for key, role in (('text', 'entry'), ('service_text', 'service')):
            if key in entry:
                path = folder / role / 'AGENTS.md'
                documents[path] = RUNTIME_SCOPE + entry[key]
                entry[key] = {'file': path.as_posix()}
    if 'user_guide' in spec:
        documents[folder / 'GUIDE.md'] = spec['user_guide']
    expected = (manifest_path, interface_path, module_path, *documents)
    receipt = dict(project=project, files=[path.as_posix() for path in expected])

    with prepared_core(root) as core, tempfile.TemporaryDirectory(prefix='.author-project-', dir=root) as tmp:
        stage = Path(tmp) / 'source'
        stage_source(root, stage)
        # Compile both roles in isolation without registering anything in the real app.
        stage_app(stage, dict(id='project-check', areas=[project], services=[project], enabled_at_boot=[]))
        inputs = {manifest_path: manifest, module_path: library,
                  interface_path: dict(commands={}, visuals={}, workflows=[], details=details)}
        for relative, value in inputs.items():
            path = check_target(stage, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(encoded(value))
        for relative, text in documents.items():
            target = check_target(stage, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding='utf-8')
        modules, areas, _ = read_sources(stage)
        records = [record for name in areas[project]['modules'] for record in modules[name]['records'].values()]
        selectors = {selector for record in records for selector in record['selectors']}
        require(details.keys() <= selectors, 'interface details reference an unknown selector')
        interface = {
            'commands': {r['id']: sorted(r['selectors']) for r in records if r['kind'] == 'skill'},
            'visuals': {r['id']: sorted(r['selectors']) for r in records if r['kind'] == 'visual'},
            'workflows': [r['id'] for r in records if r['kind'] == 'workflow'],
            'details': details,
        }
        (stage / interface_path).write_bytes(encoded(interface))
        construct(stage, core=core)

        with source_lock(source(root, 'interface_additions.json')):
            destination = check_target(root, folder)
            module = check_target(root, module_path)
            for relative in expected:
                target = check_target(root, relative)
                if target.exists():
                    require(target.is_file() and target.read_bytes() == (stage / relative).read_bytes(),
                            'different existing project source: ' + relative.as_posix())
            if destination.exists():
                require(destination.is_dir() and all((root / p).is_file() for p in expected),
                        'existing project is incomplete: ' + project)
                return dict(receipt, status='unchanged')

            created_parents = []
            installed_module = False
            # Publish the full project directory last; readers see both its manifest and interface.
            try:
                for parent in (destination.parent, module.parent):
                    if not parent.exists():
                        parent.mkdir()
                        created_parents.append(parent)
                if not module.exists():
                    os.link(stage / module_path, module)
                    installed_module = True
                (stage / folder).rename(destination)
            except BaseException:
                if installed_module and not destination.exists():
                    module.unlink()
                for parent in reversed(created_parents):
                    if not any(parent.iterdir()):
                        parent.rmdir()
                raise
    return dict(receipt, status='created')
