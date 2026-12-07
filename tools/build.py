"""Compile one Art Ducko app from the shared sources and its own specification."""
import argparse
from functools import lru_cache
import base64
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import sys
import time
import zipfile

from characters import CAST_SELECTORS, SLUG, bind_project, read_character, role_selectors, specialize_entries, validate_bindings
from loader import CORE, PACKAGE, LIMIT, PackageError, Reader, canonical, digest, parse, require, seal, topology, verify

ROOT = Path(__file__).resolve().parents[1]
CORE_FORMAT = 'art-ducko/core/2'
CORE_BUDGET = 45000
MODULE_BUDGET = 100000
RESOLUTION_BUDGET = LIMIT
APP_ID = r'[a-z][a-z0-9_-]*'
IDENTITY = r'[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*'
FIELDS = {'id', 'kind', 'requires', 'text', 'selectors', 'description'}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8') + b'\n'


@lru_cache(maxsize=1)
def cache_revision():
    tools = Path(__file__).resolve().parent
    names = ('build.py', 'characters.py', 'loader.py', 'qualify.py', 'ci_package.py')
    return digest([sys.version, *(hashlib.sha256((tools / name).read_bytes()).hexdigest()
                                 if (tools / name).is_file() else None for name in names)])


def component_key(kind, inputs):
    folder = os.environ.get('ART_DUCKO_COMPONENT_CACHE')
    if not folder:
        return None
    # Input order affects command presentation and serialized output.
    key = hashlib.sha256(json.dumps([cache_revision(), kind, inputs], ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()
    return Path(folder) / kind / key


def cached(path):
    if path is None or not path.is_file():
        return None
    try:
        row = parse(path.read_bytes())
        if row['key'] == path.name and row['checksum'] == hashlib.sha256(encoded(row['value'])).hexdigest():
            return row['value']
    except (ValueError, KeyError, TypeError, OSError):
        pass
    return None


def remember(path, value):
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            stage = Path(temp) / 'entry'
            stage.write_bytes(encoded(dict(key=path.name, checksum=hashlib.sha256(encoded(value)).hexdigest(), value=value)))
            stage.replace(path)
    return value


def source(root, name):
    require(type(name) is str and not Path(name).is_absolute() and '..' not in Path(name).parts,
            'invalid source path: ' + str(name))
    candidate = root / name
    path = candidate.resolve()
    require(path.is_relative_to(root.resolve()) and path.is_file(), 'missing or escaped source: ' + name)
    require(not any(p.is_symlink() for p in (candidate, *candidate.parents) if p.is_relative_to(root)),
            'source symlink: ' + name)
    return path


def record_check(record):
    require(type(record) is dict and set(record) == FIELDS, 'record fields')
    require(type(record['id']) is str and record['id'], 'record identity')
    require(record['kind'] in {'skill', 'rule', 'visual', 'workflow', 'resource'}, 'record kind')
    require(type(record['text']) is str and record['text'].strip(), 'empty record: ' + record['id'])
    require(type(record['description']) is str, 'record description')
    for key in ('requires', 'selectors'):
        values = record[key]
        require(type(values) is list and all(type(v) is str and v for v in values) and
                len(values) == len(set(values)), 'record ' + key + ': ' + record['id'])
    if record['kind'] in {'skill', 'workflow'}:
        require(record['selectors'] and record['description'].strip(), 'missing public help: ' + record['id'])


HANDOFF_MODULES = ('common.exchange', 'github.issue-handoffs')


def command_metadata(record):
    if record['kind'] == 'skill':
        selector = 'bind' if record['id'] == 'skill.bind' else '!' + record['id'].removeprefix('skill.')
        require(selector in record['selectors'], 'missing canonical Skill selector: ' + record['id'])
    else:
        selector = record['selectors'][0]  # Workflow handles remain explicitly authored.
    return {'selector': selector, 'id': record['id'], 'description': record['description'],
            'aliases': [s for s in record['selectors'] if s != selector]}


def validated_roster(app):
    require(type(app) is dict and 'areas' in app and set(app) <= {'id', 'areas', 'services', 'enabled_at_boot'},
            'invalid app composition')
    app.setdefault('id', 'system-builder')
    require(type(app['id']) is str and re.fullmatch(APP_ID, app['id']), 'invalid app id')
    for role in ('areas', 'services'):
        ids = app.setdefault(role, [])
        require(type(ids) is list and all(type(i) is str and re.fullmatch(APP_ID, i)
                for i in ids) and len(ids) == len(set(ids)), 'invalid app ' + role)
    defaults = app.get('enabled_at_boot', [])
    require(type(defaults) is list and all(type(i) is str and i in app['services'] for i in defaults)
            and len(defaults) == len(set(defaults)), 'invalid enabled_at_boot services')
    return app


# Scope note for native instruction discovery. The runtime fields retain their original text.
RUNTIME_SCOPE = '<!-- Runtime instructions for the selected application role. Repository work follows its engineering instructions. -->\n\n'
APP_INSTRUCTIONS = {'mission': 'AGENTS.md', 'session_rules': 'session/AGENTS.md', 'vision': 'vision/AGENTS.md'}


def instructions(root, name):
    text = source(root, name).read_text(encoding='utf-8').removeprefix(RUNTIME_SCOPE)
    require(text.strip(), 'empty runtime instructions: ' + name)
    return text


def instruction_path(root, folder, previous):
    """Existing author checkouts can still supply a single older source."""
    current = folder + '/AGENTS.md'
    old = folder + '/' + previous
    if (root / old).exists() or (root / old).is_symlink():
        require(not (root / current).exists() and not (root / current).is_symlink(),
                'ambiguous runtime instructions: ' + folder)
        return old
    return current


def resolve_entry_instructions(root, record):
    """Expand only the declared project entry or service instructions before role specialization."""
    resolved = dict(record)
    for key, role in (('text', 'entry'), ('service_text', 'service')):
        binding = record.get(key)
        if not isinstance(binding, dict):
            continue
        path = binding.get('file')
        require(record.get('kind') == 'rule' and set(binding) == {'file'} and isinstance(path, str)
                and re.fullmatch(r'projects/' + APP_ID + '/' + role + r'/AGENTS[.]md', path),
                'invalid role instruction binding')
        resolved[key] = instructions(root, path)
    return resolved


def repository_spec(root, app_id=None):
    """A staged compiler source can supply its already materialized composition."""
    if app_id is None and not (root / 'apps').is_dir():
        return None
    app_id = 'system-builder' if app_id is None else app_id
    require(isinstance(app_id, str) and re.fullmatch(APP_ID, app_id), 'invalid app id')
    path = f'apps/{app_id}/app.json'
    spec = parse(source(root, path).read_bytes())
    require(isinstance(spec, dict) and spec.get('id') == app_id, 'app folder and id differ: ' + path)
    for key, filename in APP_INSTRUCTIONS.items():
        bound = spec.get(key)
        if isinstance(bound, dict):
            require(bound == {'file': filename}, 'invalid instruction binding: ' + key)
            spec[key] = instructions(root, f'apps/{app_id}/{filename}')
        elif (root / 'apps' / app_id / filename).exists() or (root / 'apps' / app_id / filename).is_symlink():
            raise ValueError('unbound or duplicate app instructions: ' + filename)
    return spec


def spec_roster(spec):
    roles = {'id', 'areas', 'services', 'enabled_at_boot'}
    statements = {'mission', 'vision', 'session_rules'}
    require(type(spec) is dict and 'id' in spec and set(spec) <= roles | statements | {"initial_area"},
            'expected an app id, project role lists and optional mission, vision or session_rules')
    initial_area = spec.get('initial_area')
    require(initial_area is None or isinstance(initial_area, str) and isinstance(spec.get('areas'), list)
            and initial_area in spec['areas'],
            'initial_area must name a configured area')
    for key in statements.intersection(spec):
        require(type(spec[key]) is str and spec[key].strip(), 'empty app ' + key)
    return validated_roster({'id': spec['id'], 'areas': spec.get('areas', []),
                             'services': spec.get('services', []),
                             'enabled_at_boot': spec.get('enabled_at_boot', spec.get('services', []))})


def shared_vision(root):
    path = root / 'VISION.md'
    if not path.exists() and not path.is_symlink():
        return None
    vision = source(root, 'VISION.md').read_text(encoding='utf-8')
    require(vision.strip(), 'empty shared Art Ducko Vision')
    return vision


def project_mission(root, identity):
    mission = instructions(root, instruction_path(root, f'projects/{identity}', 'MISSION.md'))
    require(mission.strip(), 'empty project Mission: ' + identity)
    return mission


def spec_statements(spec, shared_rules, vision_text=None):
    mission = (f"{spec['id']} delivers the work authorized for its configured projects. "
               "Read the selected project's complete Mission and procedures.")
    vision = (f"{spec['id']} uses the Art Ducko architecture to carry out the user's intent "
              "through the capabilities defined by its projects.")
    if 'session_rules' in spec:
        shared_rules = shared_rules.rstrip() + '\n\n' + spec['session_rules']
    statements = {'vision': vision_text if vision_text is not None else spec.get('vision', vision), 'mission': spec.get('mission', mission),
                  'session_rules': shared_rules}
    # Match the universal-newline text files used by the isolated app composer.
    return {key: value.replace('\r\n', '\n').replace('\r', '\n') for key, value in statements.items()}


def project_entry(root, identity):
    """Derive interactive entry from one project manifest, independently of app specifications."""
    require(isinstance(identity, str) and re.fullmatch(APP_ID, identity), 'invalid project id')
    manifest = parse(source(root, f'projects/{identity}/manifest.json').read_bytes())
    require(manifest.get('id') == identity, 'project folder and id differ')
    return dict(id=identity, areas=[identity], services=[], enabled_at_boot=[], initial_area=identity,
                mission=project_mission(root, identity) if shared_vision(root) is not None else
                manifest['description'] + ' Enter this project and follow its complete Mission and opening.')


def selected_app(root, app_id=None, project_id=None):
    if project_id is not None:
        require(app_id is None, 'choose either an app or a standalone project')
        entry = project_entry(root, project_id)
        return spec_roster(entry), entry
    spec = repository_spec(root, app_id)
    if spec is not None:
        return spec_roster(spec), spec
    return validated_roster(parse(source(root, 'config/app.json').read_bytes())), None


def app_roster(root, app_id=None):
    return selected_app(root, app_id)[0]


def service_owner(project, areas):
    return '@service:' + project if project in areas else project


def standalone_imports(root, app, projects, native):
    """A sole, service-free area may publish a bounded view of its own imports."""
    if len(app['areas']) != 1 or app['services']:
        return
    area, = app['areas']
    name = f'projects/{area}/standalone.json'
    if not (root / name).exists() and not (root / name).is_symlink():
        return
    selection = parse(source(root, name).read_bytes())
    project = projects[area]
    require(type(selection) is dict and selection and set(selection) <= set(project['modules']),
            'standalone selection must use the project imports: ' + area)
    # bind_project adds the canonical character modules; these retain their own
    # ownership, including the project's bound voice and reference portrayals.
    project['modules'] = [m for m in project['modules'] if m in selection or m.startswith('character.')]
    for module, bundles in selection.items():
        if bundles is None:
            continue
        library = native.get(module)
        require(library and type(bundles) is list and bundles and all(type(b) is str for b in bundles)
                and len(bundles) == len(set(bundles)) and set(bundles) <= set(library['bundles']),
                'unknown or invalid standalone bundles: ' + module)
        selected = {b: library['bundles'][b] for b in bundles}
        members = {identity for group in selected.values() for identity in group}
        native[module] = {**library, 'bundles': selected,
                          'records': [r for r in library['records'] if r['id'] in members],
                          'resources': [r for r in library['resources'] if r['id'] in members]}


def compile_library(name, value, resource_bodies):
    special = {}
    records, paths = {}, {}
    for raw in value['records']:
        record = dict(raw)
        dependencies = record.pop('character_dependencies', [])
        conditional = record.pop('voice_dependencies', {})
        service_text = record.pop('service_text', None)
        service_requires = record.pop('service_requires', None)
        require(service_text is None or isinstance(service_text, str) and service_text.strip(),
                'invalid service text: ' + record['id'])
        require('service_requires' not in raw or type(service_requires) is list and
                all(dep in record['requires'] for dep in service_requires) and
                len(set(service_requires)) == len(service_requires), 'invalid service prerequisites: ' + record['id'])
        require(type(conditional) is dict and all(type(slug) is str and re.fullmatch(SLUG, slug)
                and type(subset) is list and all(dep in record['requires'] for dep in subset)
                for slug, subset in conditional.items()), 'invalid voice dependencies: ' + record['id'])
        record_check(record)
        if (conditional or dependencies or service_text or service_requires is not None or '{{' in record['text']
                or 'rule.character-age' in record['requires'] or '## Working voice' in record['text']):
            special[record['id']] = raw
        require(record['id'] not in records, 'duplicate library record: ' + record['id'])
        records[record['id']] = record
    for resource in value['resources']:
        require(type(resource) is dict and {'id', 'path', 'description'} <= set(resource) and
                set(resource) <= {'id', 'path', 'description', 'requires', 'selectors'}, 'resource fields')
        identity = resource['id']
        require(identity not in records, 'duplicate resource identity: ' + identity)
        resource_path = Path(resource['path'])
        require(resource_path.parts and resource_path.parts[0] == 'portable', 'resource must belong to portable/')
        text = resource_bodies[resource['path']]
        record = dict(id=identity, kind='resource', text=text,
                      requires=resource.get('requires', []), selectors=resource.get('selectors', []),
                      description=resource['description'])
        record_check(record)
        records[identity] = record
        paths[identity] = str(Path(*resource_path.parts[1:]))
    require(records, 'empty library: ' + name)
    require(type(value['bundles']) is dict, 'bundle map')
    for bundle, members in value['bundles'].items():
        require(type(bundle) is str and re.fullmatch(IDENTITY, bundle), 'bundle name')
        require(type(members) is list and members and len(members) == len(set(members)) and
                all(m in records for m in members), 'bundle roots must be local complete records: ' + name)
    return records, paths, special


def read_sources(root=ROOT, *, all_projects=False, app=None, binding=None, entry='main'):
    root = Path(root)
    app = app_roster(root) if app is None else app
    binding = topology(app['id'], app['areas'], app['services'], 'chat') if binding is None else binding
    modules, projects, interfaces, area_imports = {}, {}, {}, {}
    cards = {}
    def character(slug):
        if slug not in cards:
            cards[slug] = read_character(root, slug, source)
        return cards[slug]

    authored_missions = shared_vision(root) is not None
    owners = [(name, name) for name in app['areas']]
    service_owners = {service_owner(name, app['areas']): name for name in app['services']}
    for owner, name in [*owners, *service_owners.items()]:
        value = parse(source(root, f'projects/{name}/manifest.json').read_bytes())
        required = {'id', 'title', 'description', 'aliases',
                    'modules', 'entry', 'opening', 'interface'}
        require(type(value) is dict and required <= set(value) <= required | {'activation', 'characters', 'voice', 'area_only_modules'},
                'project fields: ' + name)
        if authored_missions:
            value['mission'] = project_mission(root, name)
        implicit_register = 'voice' not in value
        value.setdefault('voice', value['title'])
        require(value['id'] == name, 'project identity: ' + name)
        require(all(type(value[k]) is str and value[k].strip() for k in
                    ('title', 'voice', 'description', 'entry')), 'project metadata')
        for key in ('modules', 'aliases', 'opening', 'activation'):
            items = value.get(key, [])
            require(type(items) is list and all(type(x) is str and x for x in items) and
                    len(items) == len(set(items)), 'project ' + key)
        require(value['modules'], 'project has no library: ' + name)
        area_only = value.pop('area_only_modules', [])
        require(type(area_only) is list and all(isinstance(m, str) and m in value['modules'] for m in area_only)
                and len(area_only) == len(set(area_only)), 'invalid area-only modules: ' + name)
        if owner in service_owners:
            validate_bindings(value.get('characters', {}))
            area_imports[owner] = area_only
            value['modules'] = [m for m in value['modules'] if m not in area_only and not m.startswith('character.')]
            value['voice'] = ''
            value['characters'] = {}
            value['activation'] = [s for s in value.get('activation', [])
                                   if s not in value['opening'] and
                                   not s.startswith(CAST_SELECTORS)]
            value['opening'] = []
        elif 'characters' in value:
            bind_project(value, character)
        if implicit_register and not value.get('characters', {}).get('voice'):
            value.setdefault('characters', {})
            value['voice'] = ''
        projects[owner] = value
        interfaces[owner] = parse(source(root, value['interface']).read_bytes())
    native, templates = {}, {}
    for path in sorted((root / 'libraries').glob('*.json')):
        value = parse(source(root, str(path.relative_to(root))).read_bytes())
        name = value['id']
        require(type(name) is str and re.fullmatch(IDENTITY, name) and name not in native, 'library identity')
        require(isinstance(value.get('records'), list), 'invalid library records: ' + name)
        for record in value['records']:
            if 'text_path' in record:
                path = record.pop('text_path')
                require('text' not in record and isinstance(path, str) and path.startswith('adapters/'),
                        'invalid adapter source: ' + name)
                record['text'] = source(root, path).read_text(encoding='utf-8')
        native[name] = value
    standalone_imports(root, app, projects, native)
    # A compatibility adapter can depend on a character without assigning them any public role.
    for owner, profile in projects.items():
        if owner in service_owners:
            # The project's authored interface covers both roles. Drop only operations
            # whose source module is expressly assigned to the area.
            excluded = [r for m in area_imports[owner] for kind in ('records', 'resources')
                        for r in native.get(m, {}).get(kind, [])]
            ids = {r['id'] for r in excluded}
            selectors = {s for r in excluded for s in r.get('selectors', [])}
            interface = interfaces[owner]
            for section in ('commands', 'visuals'):
                interface[section] = {k: v for k, v in interface[section].items() if k not in ids}
            interface['workflows'] = [k for k in interface['workflows'] if k not in ids]
            profile['activation'] = [s for s in profile['activation'] if s not in selectors]
            continue
        for module_name in tuple(profile['modules']):
            for record in native.get(module_name, {}).get('records', []):
                dependencies = record.get('character_dependencies', [])
                require(type(dependencies) is list and all(type(slug) is str and re.fullmatch(SLUG, slug)
                        for slug in dependencies) and len(set(dependencies)) == len(dependencies),
                        'invalid character dependencies: ' + module_name)
                for slug in dependencies:
                    card = character(slug)
                    profile['modules'].append('character.' + slug)
                    if card.human:
                        profile['modules'].append('cast.chronology')
        profile['modules'] = list(dict.fromkeys(profile['modules']))
    required_modules = {m for p in projects.values() for m in p['modules']}
    if app['services']:
        required_modules.add('runtime.services')
    if entry == 'main':
        required_modules.update(name for name in HANDOFF_MODULES if name in native)
        if 'rendering.transport' in native:
            required_modules.add('rendering.transport')
        # The system voice directory belongs to the architecture independently of area casts.
        for path in sorted((root / 'characters').glob('*.md')):
            if path.name != 'README.md':
                character(path.stem)
        required_modules.add('voice.default')
        required_modules.update('character.' + slug for slug in cards)
        if any(card.human for card in cards.values()):
            required_modules.add('cast.chronology')
    for card in cards.values():
        module = card.module()
        modules[module['id']] = module
    require(not set(native).intersection(modules), 'native library shadows a character')
    available = set(native) | set(modules)
    for name, value in native.items():
        if name not in required_modules:
            continue
        require(type(value) is dict and set(value) ==
                {'id', 'title', 'description', 'related', 'bundles', 'records', 'resources'}, 'library fields: ' + name)
        require(all(type(value[k]) is str and value[k].strip() for k in ('title', 'description')), 'library help')
        require(type(value['related']) is list and len(value['related']) == len(set(value['related'])), 'related libraries')
        require(type(value['records']) is list and type(value['resources']) is list, 'library contents')
        require(all(isinstance(item, dict) and isinstance(item.get('path'), str)
                    for item in value['resources']), 'invalid resource path: ' + name)
        resource_bodies = {item['path']: source(root, item['path']).read_bytes().decode('utf-8')
                           for item in value['resources']}
        value = {**value, 'records': [resolve_entry_instructions(root, record) for record in value['records']]}
        key = component_key('library', [value, resource_bodies])
        compiled = cached(key)
        if compiled is None:
            compiled = remember(key, compile_library(name, value, resource_bodies))
        records, paths, special = compiled
        if special:
            templates[name] = special
        modules[name] = {**value, 'records': records, 'resource_paths': paths}
    require(required_modules == set(modules), 'missing project libraries: ' +
            ', '.join(sorted(required_modules - set(modules))))
    for name, value in modules.items():
        require(all(x in available and x != name for x in value['related']), 'unknown related library: ' + name)
        value['related'] = [x for x in value['related'] if x in modules]
    specialize_entries(modules, projects, templates, character, service_owners)
    if 'runtime.services' in modules:
        compose_service_registry(app, projects, modules, binding)
    selected = projects if all_projects else {n: projects[n] for n in app['areas']}
    return modules, selected, {n: interfaces[n] for n in selected}


def compose_service_registry(app, projects, modules, binding):
    config = modules['runtime.services']['records']['config.services']
    policies = parse(config['text'])
    entries = {entry['id']: entry for entry in policies['services']}
    require(len(entries) == len(policies['services']), 'duplicate service operations policy')
    rows = []
    for name in app['services']:
        profile = projects[service_owner(name, app['areas'])]
        if name in entries:
            row = entries[name]
            handler = row['handler']
            if handler['area'] not in app['areas']:
                # The corresponding area may be absent. Keep the domain operation
                # when this project supplies it; otherwise use the project entry.
                target = handler['record']
                if not any(target in modules[m]['records'] for m in profile['modules']):
                    target = profile['entry']
                row = {**row, 'handler': {'area': name, 'record': target}}
        else:
            row = dict(id=name, title=profile['title'], implemented=True, default_enabled=False,
                       areas=['*'], events=[], handler={'area': name, 'record': profile['entry']},
                       limitation='Explicit project calls only.')
        if 'enabled_at_boot' in app:
            row = {**row, 'default_enabled': name in app['enabled_at_boot']}
        rows.append(row)
    config['text'] = encoded({**policies, 'services': rows, 'area_operations': app['areas'],
                              'deployment': binding}).decode()


def distribution_notices(root):
    """Load the exact texts included in the sealed package index for offline reading."""
    folder = root
    return {name: source(folder, name).read_text(encoding='utf-8') for name in ('LICENSE.txt', 'NOTICE.txt')}


def architecture_source(root):
    runtime = source(root, 'core/runtime.md').read_text(encoding='utf-8')
    loader = source(root, 'tools/loader.py').read_text(encoding='utf-8')
    require(runtime.strip() and loader.strip(), 'empty runtime or reader')
    return {'format': CORE_FORMAT, 'runtime': runtime, 'loader_source': loader}


def build_core(root=ROOT):
    """Compile the system once without selecting an app or deployment."""
    core = encoded(seal(architecture_source(Path(root))))
    require(len(core) < CORE_BUDGET, 'core budget exceeded')
    return core


def core_fields(raw, expected_format):
    """Check the integrity and encoding of a standalone core before comparing its inputs."""
    require(isinstance(raw, bytes) and len(raw) < CORE_BUDGET, 'invalid core size')
    core = verify(parse(raw))
    require(list(core) == ['format', 'runtime', 'loader_source', 'integrity']
            and core['format'] == expected_format
            and all(isinstance(core[k], str) and core[k].strip() for k in ('runtime', 'loader_source'))
            and encoded(core) == raw, 'invalid standalone core format or encoding')
    del core['integrity']
    return core


def verify_core(root, raw):
    """Return the supplied bytes only if they exactly match the architecture."""
    expected = architecture_source(Path(root))
    require(core_fields(raw, expected['format']) == expected, 'supplied core differs from the canonical architecture')
    return raw


def read_core_file(path):
    with Path(path).open('rb') as handle:
        raw = handle.read(CORE_BUDGET)
    require(len(raw) < CORE_BUDGET, 'core budget exceeded')
    return raw


def standalone_path(path):
    path = Path(path).absolute()
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'unsafe core output symlink')
    path = path.resolve()
    require(path.name == CORE and not (path.parent / PACKAGE).exists()
            and not (path.parent / 'art_ducko_index.json').exists(), 'unsafe standalone core destination')
    return path


def matching_core(path, expected):
    if not path.exists():
        return None
    try:
        require(path.is_file(), 'expected a regular file')
        raw = read_core_file(path)
        return raw if core_fields(raw, expected['format']) == expected else None
    except (ValueError, RecursionError) as exc:
        raise PackageError(f'Invalid standalone core at {path}. Restore a verified copy. {exc}') from exc


@contextmanager
def source_lock(path):
    # A stable source inode serializes writers without adding a lock file to the checkout.
    with path.open('rb') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(1 << 30)  # Lock outside the source so ordinary reads can continue.
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


@contextmanager
def prepared_core(root, supplied=None, *, output=None, check=False):
    """Reuse exact core bytes. Publish newly prepared bytes only after the caller succeeds."""
    root = Path(root)
    if supplied is not None:
        yield verify_core(root, supplied)
        return
    published = root / 'dist' / CORE
    target = standalone_path(published if output is None else output)
    expected = architecture_source(root)
    current = matching_core(target, expected)
    if current is not None:
        yield current
        return
    require(not check, f'Standalone core missing or out of date at {target}. Prepare it with --core-only.')

    with source_lock(source(root, 'core/runtime.md')):
        # Another process may have finished preparing this architecture while we waited.
        expected = architecture_source(root)
        current = matching_core(target, expected)
        if current is not None:
            yield current
            return
        if target != published.resolve():
            current = matching_core(standalone_path(published), expected)
        raw = current if current is not None else build_core(root)
        yield raw
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp) / CORE
            stage.write_bytes(raw)
            stage.replace(target)


def write_core(output=None, check=False, *, root=ROOT):
    output = standalone_path(output if output is not None else Path(root) / 'dist' / CORE)
    with prepared_core(root, output=output, check=check) as core:
        return {'core': str(output), 'sha256': hashlib.sha256(core).hexdigest(), 'bytes': len(core)}


def prepare_app(root, app_id, core, *, project_id=None):
    """Resolve the inputs shared by release identification and physical packaging."""
    app, spec = selected_app(root, app_id, project_id)
    entry_file = root / 'config/initial_area.json'
    initial_area = spec.get('initial_area') if spec is not None else (
        parse(source(root, 'config/initial_area.json').read_bytes()) if entry_file.exists() else None)
    require(initial_area is None or initial_area in app['areas'], 'initial area outside roster')
    binding = topology(app['id'], app['areas'], app['services'], 'chat')
    chat = read_sources(root, all_projects=True, app=app, binding=binding)
    modules, projects, interfaces = chat
    if 'enabled_at_boot' not in app:
        policies = (parse(modules['runtime.services']['records']['config.services']['text'])['services']
                    if app['services'] else [])
        app['enabled_at_boot'] = [s['id'] for s in policies if s['default_enabled']]
    additions = parse(source(root, 'interface_additions.json').read_bytes())
    require(set(additions) == {'commands', 'visuals', 'workflows', 'help', 'note'}, 'interface additions fields')
    # Only authored operations available in this app can affect its deliveries.
    records = {identity for module in modules.values() for identity in module['records']}
    for kind in ('commands', 'visuals'):
        additions[kind] = {key: value for key, value in additions[kind].items() if key in records}
    additions['workflows'] = [key for key in additions['workflows'] if key in records]
    additions.pop('note')
    for qualified, fields in list(additions['help'].items()):
        area, separator, selector = qualified.partition('::')
        if separator and area not in projects:
            del additions['help'][qualified]
            continue
        require(separator and selector in interfaces[area].get('details', {}) and
                type(fields) is dict and set(fields) <= {'inputs', 'outputs', 'operands', 'aliases'} and
                all(type(v) is str for v in fields.values()), 'invalid scoped help revision: ' + qualified)
    rules = instructions(root, instruction_path(root, 'core', 'SESSION_RULES.md'))
    vision = shared_vision(root)
    if spec is None:
        statements = {'vision': vision if vision is not None else source(root, 'core/VISION.md').read_text(),
                      'mission': source(root, 'core/MISSION.md').read_text(), 'session_rules': rules}
    else:
        statements = spec_statements(spec, rules, vision)
    require(all(s.strip() for s in statements.values()), 'empty foundational text')
    # Library record order affects serialized bytes and the installed command list.
    notices = distribution_notices(root)
    inputs = {'notices': notices, 'initial_area': initial_area, 'core_sha256': hashlib.sha256(core).hexdigest(), 'statements': statements,
              'builder': source(root, 'tools/build.py').read_text(),
              'character_compiler': source(root, 'tools/characters.py').read_text(),
              'modules': modules, 'projects': projects, 'app': app, 'interfaces': interfaces,
              'additions': additions}
    release = hashlib.sha256(encoded(inputs)).hexdigest()
    return release, app, binding, chat, additions, statements, initial_area, notices


def app_release(root, app_id, core):
    """Identify a named app from source and the verified core without building packages."""
    root = Path(root)
    return prepare_app(root, app_id, verify_core(root, core))[0]


def construct(root=ROOT, validate=None, *, app_id=None, core=None, project_id=None):
    root = Path(root)
    if validate:
        validate(root)
    if core is None:
        # Source comparisons are read-only, including in a checkout without a distribution.
        current = matching_core(standalone_path(root / 'dist' / CORE), architecture_source(root))
        core = current if current is not None else build_core(root)
    else:
        core = verify_core(root, core)
    release, app, binding, chat, additions, statements, initial_area, notices = prepare_app(root, app_id, core, project_id=project_id)
    work = topology(app['id'], app['areas'], app['services'], 'work')
    archives = {}
    for project, worker_id in work['workers'].items():
        worker = dict(id=worker_id, areas=[], services=[project], enabled_at_boot=[project])
        isolated = topology(worker_id, [], [project], 'work', 'worker')
        sources = read_sources(root, all_projects=True, app=worker, binding=isolated, entry='worker')
        profile = sources[1][project]
        worker_statements = {**statements,
                             'vision': 'Provide the verified capabilities of ' + profile['title'] + '.',
                             'mission': profile['description'] + '\nRead service-project ' + project +
                                        ' for the complete project Mission and mandatory definitions.'}
        if 'mission' in profile:
            worker_statements.update(vision=statements['vision'], mission=profile['mission'])
        assets = compile_app(worker, sources, additions, core, worker_statements,
                             release, isolated, {}, notices=notices, entry='worker')
        archives[project] = archive(assets)

    work_sources = read_sources(root, all_projects=True, app=app, binding=work)
    work_modules, work_projects, work_interfaces = work_sources
    # Parent policies know the remote routes, but its reader can only enter its
    # own areas and local services. Physical worker packages hold service entries.
    mounted = list(dict.fromkeys(app['areas'] + work['local_services']))
    area_modules = {m for a in mounted for m in work_projects[a]['modules']}
    area_modules.update(system_voice_modules(work_modules))
    area_modules.update(('voice.default', 'rendering.transport'))
    area_modules.update(name for name in HANDOFF_MODULES if name in work_modules)
    if app['services']:
        area_modules.add('runtime.services')
    work_modules = {m: v for m, v in work_modules.items() if m in area_modules}
    for module in work_modules.values():
        module['related'] = [m for m in module['related'] if m in work_modules]
    work_sources = (work_modules, {p: work_projects[p] for p in mounted},
                    {p: work_interfaces[p] for p in mounted})
    work_files = compile_app(app, work_sources, additions, core, statements,
                             release, work, archives, notices=notices, initial_area=initial_area)
    return compile_app(app, chat, additions, core, statements, release, binding, {'work': archive(work_files)}, notices=notices, initial_area=initial_area)


def system_voice_modules(modules):
    voices = [name for name, module in modules.items() if 'character_aliases' in module]
    if any(modules[name]['records'][name]['requires'] for name in voices):
        voices.append('cast.chronology')
    return voices


def system_voice_selectors(modules):
    """Keep distinct people individually selectable even when their public names overlap."""
    cards = {name: value for name, value in modules.items() if 'character_aliases' in value}
    titles = Counter(card['title'].casefold() for card in cards.values())
    aliases = Counter(alias.casefold() for card in cards.values() for alias in card['character_aliases'])
    # Keep both voices addressable when their display names overlap.
    labels = {}
    for name, card in cards.items():
        title, slug = card['title'], name.removeprefix('character.')
        labels[name] = title if titles[title.casefold()] == 1 or title.casefold() == slug else slug
    occupied = {label.casefold() for label in labels.values()}
    require(len(occupied) == len(labels), 'conflicting system voice names and IDs')
    return {name: [*card['records'][name]['selectors'], 'voice:' + labels[name],
                   *('voice-alias:' + alias for alias in card['character_aliases']
                     if aliases[alias.casefold()] == 1 and alias.casefold() not in occupied)]
            for name, card in cards.items()}


def discovery_description(record):
    description = record['description'].strip()
    # These visual records already contain an authored one-line semantic cue.
    if record['kind'] == 'visual' and description in {'style definition', 'logic definition', 'style handling'}:
        for line in record['text'].splitlines():
            if line.startswith(('- image-form: ', '- construction: ')):
                return line.split(': ', 1)[1].strip()
        return record['text'].splitlines()[0].strip() if description == 'style handling' else description
    if description:
        return description
    # Older rules have a heading or opening statement in place of a description.
    return next(line.strip() for line in record['text'].splitlines()
                if line.strip() and not line.startswith('Record format:'))


def compile_catalogue(area, manifest, interface, modules, additions, voice_routes, visible):
    records, locations, selectors, tokens = {}, {}, {}, {}
    for module in manifest['modules']:
        for identity, record in modules[module]['records'].items():
            require(identity not in records, 'duplicate area record: ' + area + '::' + identity)
            records[identity] = record
            public = role_selectors(manifest, modules[module], record)
            if area == '@app' and identity in voice_routes:
                public = voice_routes[identity]
            elif area != '@app' and not visible:
                public = [s for s in public if not s.startswith(CAST_SELECTORS)]
            locations[identity] = {'module': module, 'sha256': digest(record),
                                   'kind': record['kind'], 'requires': record['requires'],
                                   'selectors': public, 'description': discovery_description(record)}
            index = tokens if record['kind'] == 'visual' else selectors
            for selector in public:
                require(selector not in index, 'area selector collision: ' + area + '::' + selector)
                index[selector] = identity
    for record in records.values():
        require(all(x in records for x in record['requires']), 'unresolved dependency: ' + area + '::' + record['id'])
    require(manifest['entry'] in records, 'missing area profile: ' + area)
    require(all(x in selectors for x in manifest.get('activation', [])),
            'unresolved area activation: ' + area)
    require(all(x in selectors for x in manifest['opening']), 'unresolved area opening: ' + area)
    actual_commands = {r['id']: sorted(r['selectors']) for r in records.values() if r['kind'] == 'skill'}
    def added(kind):
        return {k: v for k, v in additions[kind].items() if k in records}
    for kind in ('commands', 'visuals'):
        require(all(identity not in interface[kind] or interface[kind][identity] == selectors
                    for identity, selectors in added(kind).items()), 'conflicting shared interface addition')
    require(actual_commands == {**interface['commands'], **added('commands')},
            'public command coverage drift: ' + area)
    require({r['id']: sorted(r['selectors']) for r in records.values() if r['kind'] == 'visual'} ==
            {**interface['visuals'], **added('visuals')}, 'visual coverage drift: ' + area)
    require({r['id'] for r in records.values() if r['kind'] == 'workflow'} ==
            set(interface['workflows']) | (set(additions['workflows']) & records.keys()),
            'workflow coverage drift: ' + area)
    hashes, closures, visiting = {}, {}, set()
    def closure(identity):
        require(identity not in visiting, 'dependency cycle: ' + area + '::' + identity)
        if identity not in closures:
            visiting.add(identity)
            deps = records[identity]['requires']
            members = {identity}
            for dep in deps:
                members.update(closure(dep))
            hashes[identity] = digest({'record': digest(records[identity]),
                                      'dependencies': [hashes[d] for d in deps]})
            closures[identity] = members
            visiting.remove(identity)
        return closures[identity]
    def size(roots, include_resources=True):
        selected = set()
        for identity in roots:
            selected.update(closure(identity))
        return sum(len(records[i]['text'].encode()) for i in selected
                   if include_resources or records[i]['kind'] != 'resource')
    for identity in records:
        amount = size([identity])
        instructions = size([identity], include_resources=False)
        require(instructions < LIMIT, 'selected instruction budget: ' + area + '::' + identity)
        locations[identity]['closure_sha256'] = hashes[identity]
        locations[identity]['closure_text_bytes'] = amount
        locations[identity]['closure_instruction_bytes'] = instructions
    library_metadata = {}
    for module in manifest['modules']:
        library_metadata[module] = {'bundles': modules[module]['bundles'], 'bundle_bytes': {},
                                    'bundle_instruction_bytes': {}}
        for bundle, members in modules[module]['bundles'].items():
            amount = size(members)
            instructions = size(members, include_resources=False)
            require(instructions < LIMIT, 'bundle instruction budget: ' + area + '::' + module + '/' + bundle)
            library_metadata[module]['bundle_bytes'][bundle] = amount
            library_metadata[module]['bundle_instruction_bytes'][bundle] = instructions
    commands = [command_metadata(r) for r in records.values() if r['kind'] in {'skill', 'workflow'}]
    groups = {}
    for command in commands:
        module = locations[command['id']]['module']
        if module not in HANDOFF_MODULES:
            groups.setdefault(module, []).append(command['selector'])
    definitions = [{'id': identity, 'kind': loc['kind'], 'selectors': loc['selectors'],
                    'description': loc['description']} for identity, loc in locations.items()
                   if loc['selectors'] and loc['kind'] not in {'skill', 'workflow'}]
    help_details = {s: {**entry, **additions['help'].get(manifest['id'] + '::' + s, {})}
                    for s, entry in interface.get('details', {}).items()
                    if visible or s in selectors or s in tokens}
    mission = {'mission': manifest['mission']} if 'mission' in manifest else {}
    return dict(workspace=manifest['id'], **mission, records=locations, selectors=selectors, tokens=tokens,
                commands=commands, command_groups=groups, definitions=definitions, help=help_details, libraries=library_metadata)


def compile_app(config, sources, additions, core, statements, release, binding, archives, *, notices, entry='main', initial_area=None):
    app = {**config, 'services': binding['local_services']}
    modules, projects, interfaces = sources
    def envelope(role, **fields):
        return seal({'format': 'art-ducko/' + role + '/1', 'project_id': app['id'],
                     'release': release, **fields})
    files, module_index, area_index, support, aliases = {}, {}, {}, {}, {}
    routes, token_routes = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for name, value in modules.items():
        filename = 'art_ducko_library_' + name + '.json'
        files[filename] = encoded(envelope('library', module=name, records=value['records'],
                                           resource_paths=value['resource_paths']))
        require(len(files[filename]) <= MODULE_BUDGET, 'functional library budget exceeded; split by subfunction: ' + name)
        module_index[name] = {k: value[k] for k in ('title', 'description', 'related')}
        module_index[name].update(file=filename, sha256=hashlib.sha256(files[filename]).hexdigest(),
                                  owners=[a for a in app['areas'] if name in projects[a]['modules']],
                                  service_owners=[a for a in app['services']
                                                  if name in projects[service_owner(a, app['areas'])]['modules']],
                                  record_count=len(value['records']), serialized_bytes=len(files[filename]),
                                  text_bytes=sum(len(r['text'].encode()) for r in value['records'].values()))
    catalogues = {}
    voice_routes = system_voice_selectors(modules) if entry == 'main' else {}
    app_modules = ['runtime.services'] if 'runtime.services' in modules else []
    handoffs = [name for name in HANDOFF_MODULES if entry == 'main' and name in modules]
    app_modules.extend(handoffs)
    if entry == 'main' and 'rendering.transport' in modules:
        app_modules.append('rendering.transport')
    if entry == 'main':
        app_modules.append('voice.default')
        app_modules += system_voice_modules(modules)
    if app_modules:
        default_voice = modules['voice.default']['title'] if entry == 'main' else ''
        catalogues['@app'] = dict(id='@app', title='App voices and controls' if voice_routes else 'App service controls',
                                  voice=default_voice, description='', aliases=[], modules=app_modules,
                                  entry='voice.default' if entry == 'main' else 'contract.runtime-services', opening=[])
        shared = {r['id']: sorted(r['selectors']) for name in handoffs
                  for r in modules[name]['records'].values() if r['kind'] == 'skill'}
        interfaces['@app'] = {'commands': shared, 'visuals': {}, 'workflows': []}
    catalogues.update(projects)
    module_keys = {m: hashlib.sha256(encoded(value)).hexdigest() for m, value in modules.items()}
    qualification = {}
    for area, manifest in catalogues.items():
        visible = area in app['areas']
        role = 'area' if visible else 'project'
        filename = 'art_ducko_app_controls.json' if area == '@app' else f'art_ducko_{role}_{manifest["id"]}.json'
        # Use resolved module data, including selected role, character substitutions and resources.
        # Order is material; unrelated projects and the enclosing release are absent from the key.
        inputs = [area, manifest, interfaces[area], [module_keys[m] for m in manifest['modules']],
                  additions, voice_routes if area == '@app' else {}, visible]
        key = component_key('catalogue', inputs)
        body = cached(key)
        if body is None:
            body = remember(key, compile_catalogue(area, manifest, interfaces[area], modules, additions,
                                                   voice_routes, visible))
        if visible:
            qualification[area] = component_key('verified-area', key.name) if key else None
        locations = body['records']
        for selector, identity in body['selectors'].items():
            if visible or area == '@app' and (identity in voice_routes or locations[identity]['module'] in ('rendering.transport', *handoffs)):
                routes[selector][locations[identity]['closure_sha256']].append(area)
        if visible:
            for selector, identity in body['tokens'].items():
                token_routes[selector][locations[identity]['closure_sha256']].append(area)
        files[filename] = canonical(envelope(role, **body)) + b'\n'
        require(len(files[filename]) <= 1000000, 'area catalogue too large')
        index_group = area_index if visible else support
        index_group[area] = {k: manifest[k] for k in ('id', 'title', 'voice', 'description', 'aliases',
                                                    'modules', 'entry', 'opening')}
        if visible and 'characters' in manifest:
            index_group[area]['characters'] = manifest['characters']
        index_group[area]['activation'] = manifest.get('activation', [])
        index_group[area].update(file=filename, sha256=hashlib.sha256(files[filename]).hexdigest())
        if not visible:
            continue
        for alias in [area, manifest['title'], *manifest['aliases']]:
            key = alias.casefold()
            require(key not in aliases or aliases[key] == area, 'area alias collision: ' + alias)
            aliases[key] = area
    # Split transport bytes to stay within the reader's normal per-member bounds.
    targets = {}
    for target, payload in archives.items():
        parts = []
        for offset in range(0, len(payload), 600000):
            name = f'art_ducko_deployment_{target}.{len(parts)}.json'
            part = base64.b64encode(payload[offset:offset + 600000]).decode('ascii')
            files[name] = canonical(envelope('delivery', data=part))
            parts.append({'file': name, 'sha256': hashlib.sha256(files[name]).hexdigest()})
        targets[target] = parts
    index = 'art_ducko_index.json'
    files[index] = canonical(envelope('index', notices=notices, initial_area=initial_area, app_config=config, entry_kind=entry, deployment=binding, deliveries=targets, areas=area_index, projects=support, services=app['services'],
                                    aliases=aliases, modules=module_index,
                                    routes={s: list(groups.values()) for s, groups in sorted(routes.items())},
                                    tokens={s: list(groups.values()) for s, groups in sorted(token_routes.items())})) + b'\n'
    require(len(files[index]) <= 1000000, 'routing index too large')
    files[PACKAGE] = encoded(envelope('package', entry_kind=entry, statements=statements,
                                      core_sha256=hashlib.sha256(core).hexdigest(),
                                      index={'file': index, 'sha256': hashlib.sha256(files[index]).hexdigest()},
                                      inventory={'count': len(files), 'sha256': digest(sorted(files))}))
    files[CORE] = core
    # Validate the compiled package with the shared reader before publishing it.
    with tempfile.TemporaryDirectory() as tmp:
        for filename, raw in files.items():
            (Path(tmp) / filename).write_bytes(raw)
        reader = Reader(Path(tmp) / CORE)
        if 'runtime.services' in modules:
            reader.service_controls()
        for service in app['services']:
            reader.service_project(service)
        for area in app['areas']:
            reader.activate(area)
            if cached(qualification[area]) is True:
                continue
            for selector in reader.catalogue(area)['selectors']:
                reader.resolve(selector, workspace=area)
            for module in projects[area]['modules']:
                for bundle in modules[module]['bundles']:
                    reader.load(module, bundle=bundle, workspace=area)
            remember(qualification[area], True)
    lines = ['Art Ducko ' + app['id'].upper() + ' - installed guide', 'Release: ' + release, '',
             f"Install {app['id']}_<epoch>.zip, or its identical extracted JSON files.",
             'Use the shared Art Ducko host instructions. Their repository backup is BOOT.txt.',
             'voices / voice NAME / voice default / menu / libraries / library LIBRARY / load LIBRARY BUNDLE / status / why blocked',
             'diagnostics on / diagnostics off / diagnostics status',
             'services / services status; service ID on|off|status.',
             'Each root/bundle has bounded instruction text; resource code and combined totals are reported separately.',
             'Related libraries are navigation only.',
             'Reading files does not prove assistant compliance or erase prior context.', '']
    if app['areas']:
        lines.extend(['areas / use AREA (or area AREA) / AREA::SELECTOR for a qualified command.', ''])
    for area in app['areas']:
        manifest = projects[area]
        lines.append(manifest['title'] + ' [' + area + '] - ' + manifest['description'])
        if manifest['voice']:
            lines.append('Voice: ' + manifest['voice'])
        lines.append('Libraries: ' + ', '.join(manifest['modules']))
        for item in parse(files[area_index[area]['file']])['commands']:
            lines.append('  ' + area + '::' + item['selector'] + ' - ' + item['description'])
        lines.append('')
    lines.extend(['Callable service projects: ' + (', '.join(app['services']) or 'none'),
                  'Reader: services lists configured projects; service-project ID reads its complete entry.'])
    files['art_ducko_HELP.txt'] = ('\n'.join(lines) + '\n').encode()
    return files


def archive(files):
    members = [raw for name, raw in files.items() if name.endswith('.json')]
    require(len(members) <= 512 and sum(map(len, members)) <= 16000000, 'ZIP too large')
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as z:
        for name, raw in sorted(files.items()):
            if name.endswith('.json'):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def build(output=None, check=False, root=ROOT, epoch=None, *, app_id=None, core=None, project_id=None):
    root = Path(root)
    if check and core is None and not standalone_path(root / 'dist' / CORE).exists():
        # A distribution built with --core-file can be checked in a source-only checkout.
        identity = selected_app(root, app_id, project_id)[0]['id']
        parent = root / 'dist/projects' if project_id is not None else root / 'dist'
        dist = Path(output) if output is not None else parent / identity
        core = read_core_file(source(dist, CORE))
    with prepared_core(root, core, check=check) as architecture:
        return build_distribution(output, check, root, epoch, app_id, architecture, project_id=project_id)


def build_distribution(output, check, root, epoch, app_id, core, *, project_id=None):
    files = construct(root, app_id=app_id, core=core, project_id=project_id)
    package = parse(files[PACKAGE])
    release = package['release']
    app_id = package['project_id']
    published = (root / 'dist').resolve()
    canonical_output = published / 'projects' / app_id if project_id is not None else published / app_id
    output = Path(output) if output is not None else canonical_output
    if ((root / 'apps').is_dir() or project_id is not None) and output.resolve().is_relative_to(published):
        require(output.resolve() == canonical_output, 'unsafe distribution path')
    previous = parse((output / 'RELEASES.json').read_bytes()) if (output / 'RELEASES.json').is_file() else None
    require(previous is None or type(previous) is dict, 'invalid distribution index')
    if previous is not None:
        require(previous.get('project_id') == app_id, 'distribution belongs to a different app')
    if epoch is None:
        if previous and previous.get('release') == release:
            epoch = previous.get('epoch')
        else:
            require(not check, 'release epoch missing or source changed; build first')
            epoch = int(time.time())
    require(type(epoch) is int and (10**9 <= epoch < 10**10 or 10**18 <= epoch < 10**19), 'expected seconds or legacy nanoseconds')
    name = f'{app_id}_{epoch}.zip'
    files[name] = archive(files)
    files['RELEASES.json'] = encoded({'format': 'art-ducko/distribution/1', 'project_id': app_id,
                                     'release': release, 'epoch': epoch,
                                     'archive': {'file': name, 'bytes': len(files[name]),
                                                 'sha256': hashlib.sha256(files[name]).hexdigest()}})
    require(output.resolve() != root.resolve() and
            not any(source_dir.resolve().is_relative_to(output.resolve()) for source_dir in
                    (root / 'core', root / 'tools', root / 'characters', root / 'libraries', root / 'areas', root / 'projects', root / 'config', root / 'portable')) and
            not any(output.resolve().is_relative_to((root / part).resolve()) for part in
                    ('core', 'tools', 'characters', 'libraries', 'areas', 'projects', 'apps', 'config', 'portable', 'tests', 'docs')), 'unsafe output directory')
    if check:
        require(output.is_dir() and {p.name for p in output.iterdir()} == set(files), 'distribution inventory mismatch')
        for name, raw in files.items():
            require((output / name).read_bytes() == raw, 'distribution differs: ' + name)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            stage = Path(tmp) / 'release'
            stage.mkdir()
            for name, raw in files.items():
                (stage / name).write_bytes(raw)
            if output.exists():
                # Only release-indexed files belong to this builder.
                owned = set()
                if previous:
                    info = previous.get('archive')
                    old_epoch = previous.get('epoch')
                    require(isinstance(info, dict) and type(old_epoch) is int and
                            info.get('file') == f'{app_id}_{old_epoch}.zip',
                            'invalid previous archive')
                    archive_path = output / info['file']
                    require(archive_path.is_file() and not archive_path.is_symlink() and
                            archive_path.stat().st_size == info.get('bytes') and
                            hashlib.sha256(archive_path.read_bytes()).hexdigest() == info.get('sha256'),
                            'previous archive differs from its index')
                    reader = Reader(archive_path, expected_project=app_id)
                    require(reader.release == previous.get('release'), 'previous release differs from index')
                    reader.index()
                    with zipfile.ZipFile(archive_path) as installed:
                        owned.update(installed.namelist())
                    owned.update((archive_path.name, 'art_ducko_HELP.txt', 'RELEASES.json'))
                require(all(p.is_file() and not p.is_symlink() and p.name in owned for p in output.iterdir()),
                        'output contains unrelated files')
                shutil.rmtree(output)
            stage.rename(output)
    return {name: len(raw) for name, raw in files.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--project', help='compile one project directly from its manifest')
    target.add_argument('--app', help='canonical app ID (default: system-builder)')
    parser.add_argument('--core-only', action='store_true', help='build the standalone architecture core')
    parser.add_argument('--core-file', type=Path, help='embed this prebuilt architecture core')
    parser.add_argument('--output', type=Path, help='app release directory, or art_ducko_core.json for --core-only')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--epoch', type=int)
    parser.add_argument('--all', action='store_true', help='Compatibility spelling; build the configured app.')
    args = parser.parse_args()
    if args.core_only:
        if args.app or args.project or args.all or args.epoch is not None or args.core_file:
            parser.error('--core-only cannot select app build inputs')
        result = write_core(args.output, args.check)
    else:
        core = read_core_file(args.core_file) if args.core_file else None
        result = build(args.output, args.check, epoch=args.epoch, app_id=args.app, core=core, project_id=args.project)
    print(json.dumps(result, indent=2))
