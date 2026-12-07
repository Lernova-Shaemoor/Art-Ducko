"""https://polyformproject.org/licenses/noncommercial/1.0.0
Copyright Lernova
Required Notice: Made with ADS — Art Ducko System
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

CORE = 'art_ducko_core.json'
PACKAGE = 'art_ducko_package.json'
LIMIT = 100000


class PackageError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = {'error': message, **details}


class AmbiguousSelector(PackageError):
    def __init__(self, selector, candidates):
        self.candidates = candidates
        super().__init__('ambiguous selector: ' + selector,
                         selector=selector, candidates=candidates)


def require(value, message):
    if not value:
        raise PackageError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def is_digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def parse(raw):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, 'duplicate JSON key: ' + k)
            result[k] = v
        return result
    def invalid(value):
        raise PackageError('nonfinite JSON: ' + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def seal(value):
    return {**value, 'integrity': digest(value)}


def verify(value):
    require(type(value) is dict and 'integrity' in value, 'unsealed object')
    require(value['integrity'] == digest({k: v for k, v in value.items()
                                        if k != 'integrity'}), 'integrity mismatch')
    return value


def safe_name(name):
    return type(name) is str and re.fullmatch(r'[a-z0-9_][a-z0-9_.-]*\.json', name) and '..' not in name


def topology(app, areas, services, host, entry='main'):
    require(host in ('chat', 'work') and (entry == 'main' or
            entry == 'worker' and host == 'work' and not areas and len(services) == 1),
            'invalid host or entry kind')
    remote = host == 'work' and entry == 'main'
    return dict(app=app, host=host, local_services=[] if remote else services,
                workers={s: app + '--' + s for s in services} if remote else {})


def _bounded_read(stream):
    raw = stream.read(1000001)
    require(len(raw) <= 1000000, 'package too large')
    return raw


def _regular_member(entry):
    return (entry.file_size <= 1000000 and not entry.flag_bits & 1 and
            (entry.external_attr >> 16) & 0o170000 in (0, 0o100000))


def _core_source(path, *, package=False):
    """Read one core body. Only app entry validates the rest of the ZIP inventory."""
    name = path.name
    names = None
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            names = [item.filename for item in entries]
            if package:
                require(0 < len(names) <= 512 and len(names) == len(set(names)), 'invalid ZIP inventory')
                require(all(safe_name(n) for n in names), 'unsafe ZIP member')
                require(sum(x.file_size for x in entries) <= 16000000, 'ZIP too large')
                require(all(_regular_member(x) for x in entries), 'unsupported ZIP member')
            cores = [entry for entry in entries if entry.filename == CORE]
            require(len(cores) == 1, 'ZIP needs one Art Ducko core')
            entry = cores[0]
            require(_regular_member(entry), 'unsupported ZIP member')
            name = entry.filename
            with archive.open(entry) as stream:
                raw = _bounded_read(stream)
    else:
        with path.open('rb') as stream:
            raw = _bounded_read(stream)
    core = verify(parse(raw))
    require(isinstance(core.get('runtime'), str) and core['runtime'].strip(), 'missing runtime')
    require(core.get('format') == 'art-ducko/core/2' and
            set(core) == {'format', 'runtime', 'loader_source', 'integrity'} and
            isinstance(core['loader_source'], str) and core['loader_source'].strip(),
            'invalid Art Ducko architecture core')
    return core, raw, name, names


def load_core(source):
    """Return the verified architecture core from a loose file or ZIP without entering an app."""
    core, _, _, _ = _core_source(Path(source).resolve())
    return core


class Reader:
    def __init__(self, source, expected_project=None):
        self.path = Path(source).resolve()
        self.archive = self.path.suffix.lower() == '.zip'
        self.core, raw, name, names = _core_source(self.path, package=True)
        self.core_sha256 = hashlib.sha256(raw).hexdigest()
        self.bootstrap_files = [name]
        self.bootstrap_bytes = len(raw)
        self.bytes_read = 0
        try:
            descriptor = self._raw(PACKAGE)
        except (KeyError, OSError) as exc:
            raise PackageError('missing local package descriptor: ' + PACKAGE) from exc
        self.package = verify(parse(descriptor))
        require(set(self.package) == {'format', 'project_id', 'release', 'entry_kind', 'statements',
                                      'index', 'inventory', 'core_sha256', 'integrity'} and
                self.package['format'] == 'art-ducko/package/1' and
                self.package['entry_kind'] in ('main', 'worker'), 'invalid package descriptor')
        require(self.package.get('core_sha256') == self.core_sha256, 'package requires a different core')
        self.bootstrap_files.append(PACKAGE)
        self.bytes_read = len(descriptor)
        self.bootstrap_bytes += len(descriptor)

        self.project = self.package.get('project_id')
        require(isinstance(self.project, str) and re.fullmatch('[a-z][a-z0-9_-]*', self.project) and
                expected_project in (None, self.project), 'wrong project')
        self.release = self.package.get('release')
        require(is_digest(self.release), 'invalid release')
        statements = self.package.get('statements')
        require(type(statements) is dict and set(statements) == {'mission', 'vision', 'session_rules'},
                'missing foundational statements')
        require(all(type(v) is str and v.strip() for v in statements.values()), 'empty foundational statement')
        inventory = self.package.get('inventory')
        require(type(inventory) is dict and type(inventory.get('count')) is int and
                0 < inventory['count'] < 512 and is_digest(inventory.get('sha256')), 'invalid member manifest')
        index = self.package.get('index')
        require(isinstance(index, dict) and is_digest(index.get('sha256')), 'invalid index pointer')
        require(index.get('file') == 'art_ducko_index.json', 'invalid index name')
        if self.archive:
            require(name == CORE, 'wrong core filename')
            payload_names = [n for n in names if n not in self.bootstrap_files]
            require(self._inventory_matches(payload_names), 'ZIP inventory differs from manifest')
        self.reads, self.operations, self.cache = [], [], {}
        self.refs = None

    def _inventory_matches(self, names):
        return (all(safe_name(n) and n not in (CORE, PACKAGE) and n.startswith('art_ducko_') for n in names) and
                self.package['inventory'] == {'count': len(names), 'sha256': digest(sorted(names))})

    def _raw(self, name):
        if self.archive:
            with zipfile.ZipFile(self.path) as z, z.open(name) as stream:
                return _bounded_read(stream)
        p = (self.path.parent / name).resolve()
        require(p.parent == self.path.parent, 'package escapes release directory')
        with p.open('rb') as stream:
            return _bounded_read(stream)

    def file(self, name, role, sha256):
        require(safe_name(name) and name not in (CORE, PACKAGE), 'unsafe package: ' + str(name))
        if name == self.package['index']['file']:
            ref = self.package['index']
        else:
            self.index()
            require(name in self.refs, 'unlisted package: ' + name)
            ref = self.refs[name]
        require(ref['sha256'] == sha256, 'descriptor mismatch: ' + name)
        if name not in self.cache:
            try:
                raw = self._raw(name)
            except (OSError, KeyError) as exc:
                raise PackageError('missing local package: ' + name) from exc
            require(hashlib.sha256(raw).hexdigest() == sha256, 'file digest mismatch: ' + name)
            obj = verify(parse(raw))
            require(obj.get('release') == self.release, 'mixed release: ' + name)
            require(obj.get('project_id') == self.project, 'mixed project: ' + name)
            self.cache[name] = obj
            self.bytes_read += len(raw)
            self.reads.append(name)
        obj = self.cache[name]
        require(obj.get('format') == 'art-ducko/' + role + '/1', 'wrong package role: ' + name)
        return obj

    def index(self):
        ref = self.package['index']
        idx = self.file(ref['file'], 'index', ref['sha256'])
        if self.refs is None:
            members = [v for group in ('areas', 'projects', 'modules') for v in idx.get(group, {}).values()]
            members += [part for parts in idx.get('deliveries', {}).values() for part in parts]
            names = [ref['file']] + [v['file'] for v in members]
            require(len(names) == len(set(names)) and self._inventory_matches(names),
                    'index inventory differs from manifest')
            self.refs = {v['file']: v for v in members}
        return idx

    def _area(self, workspace):
        idx = self.index()
        if workspace in idx['areas']:
            return workspace
        key = str(workspace).casefold()
        require(key in idx['aliases'], 'unknown area: ' + str(workspace))
        return idx['aliases'][key]

    def catalogue(self, workspace):
        return self.project_catalogue(self._area(workspace))

    def _profile(self, project):
        idx = self.index()
        ref = idx['areas'].get(project) or idx.get('projects', {}).get(project)
        require(ref, 'unknown project: ' + str(project))
        return ref

    def _service_owner(self, project):
        return '@service:' + project if project in self.index()['areas'] else project

    def project_catalogue(self, project):
        ref = self._profile(project)
        role = 'area' if project in self.index()['areas'] else 'project'
        return self.file(ref['file'], role, ref['sha256'])

    def statement(self, name):
        require(name in self.package['statements'], 'unknown foundational statement')
        return self.package['statements'][name]

    def _metadata(self, project):
        return {k: v for k, v in self._profile(project).items() if k not in {'file', 'sha256'}}

    def app_config(self):
        idx = self.index()
        binding = idx.get('deployment')
        require(binding, 'package has no host deployment')
        local = idx['services']
        remote = binding['workers']
        entry = self.package['entry_kind']
        cfg = idx['app_config']
        require(set(cfg) == {'id', 'areas', 'services', 'enabled_at_boot'} and cfg['id'] == self.project and
                all(type(ids) is list and all(isinstance(i, str) for i in ids) and len(ids) == len(set(ids))
                    for k, ids in cfg.items() if k != 'id')
                and set(cfg['areas']) == set(idx['areas']) and set(cfg['enabled_at_boot']) <= set(cfg['services'])
                and (entry != 'worker' or cfg['enabled_at_boot'] == cfg['services'])
                and entry == idx['entry_kind'] and local == binding['local_services'] and
                binding == topology(self.project, cfg['areas'], cfg['services'], binding['host'], entry) and
                set(idx['projects']) - {'@app'} == {self._service_owner(s) for s in local} and
                set(idx['deliveries']) == ({'work'} if binding['host'] == 'chat' else set(remote)),
                'invalid deployment composition')
        return cfg

    def startup(self):
        cfg = self.app_config()
        index = self.index()
        require('initial_area' in index, 'this package uses its original Runtime for startup')
        area = index['initial_area']
        require(area is None or isinstance(area, str) and area in cfg['areas'], 'invalid initial area')
        binding = index['deployment']
        enabled = cfg['enabled_at_boot']
        directory = {name: ref['description'] for name, ref in index['areas'].items()}
        controls = self._capabilities('@app') if '@app' in index['projects'] else {}
        return {'format': 'art-ducko/startup/1', 'app': self.project, 'release': self.release,
                'host': binding['host'], 'entry_kind': self.package['entry_kind'], 'initial_area': area,
                'project_directory': directory, 'app_capabilities': controls,
                'service_directory': {s: {'starts_on_boot': s in enabled,
                                          'backend': 'worker' if s in binding['workers'] else 'local'}
                                      for s in cfg['services']},
                'local_services': [s for s in enabled if s in binding['local_services']],
                'workers': {s: binding['workers'][s] for s in enabled if s in binding['workers']}}

    def deployment(self):
        self.app_config()
        return self.index()['deployment']

    def deploy(self, target, destination):
        binding = self.deployment()
        parts = self.index()['deliveries'].get(target)
        require(parts, 'unknown deployment: ' + str(target))
        app = self.project if binding['host'] == 'chat' else binding['workers'][target]
        path = Path(destination)
        require(path.suffix.lower() == '.zip' and not path.is_symlink(), 'expected ZIP destination')
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            candidate = Path(folder) / 'app.zip'
            with candidate.open('wb') as output:
                for part in parts:
                    data = self.file(part['file'], 'delivery', part['sha256'])['data']
                    output.write(base64.b64decode(data, validate=True))
                    require(output.tell() <= 16000000, 'deployment ZIP too large')
            installed = Reader(candidate, expected_project=app)
            entry = 'main' if binding['host'] == 'chat' else 'worker'
            config = self.app_config() if entry == 'main' else dict(
                id=app, areas=[], services=[target], enabled_at_boot=[target])
            same_core = installed.core_sha256 == self.core_sha256
            require(same_core and installed.release == self.release and installed.package['entry_kind'] == entry and
                    installed.app_config() == config and installed.deployment()['host'] == 'work',
                    'wrong deployed app composition')
            try:
                path.hardlink_to(candidate)
            except FileExistsError:
                require(not path.is_symlink() and path.is_file() and path.stat().st_size == candidate.stat().st_size
                        and path.read_bytes() == candidate.read_bytes(),
                        'different file at deployment destination')
        return path

    def workspaces(self):
        return [self._metadata(a) for a in self.index()['areas']]

    def services(self):
        return [self._metadata(self._service_owner(s)) for s in self.index().get('services', [])]

    def service_controls(self):
        result = self._resolve([('@app', 'contract.runtime-services')], 'service-controls')
        if 'deployment' in self.index():
            cfg = self.app_config()
            policy = parse(next(r['text'] for r in result['records'] if r['id'] == 'config.services'))
            rows = policy['services']
            require(policy['deployment'] == self.index()['deployment'] and
                    [r['id'] for r in rows] == cfg['services'] and set(cfg['enabled_at_boot']) ==
                    {r['id'] for r in rows if r['default_enabled']}, 'service policy differs from app config')
        return result

    def service_project(self, project, selector=None, tokens=()):
        require(project in self.index().get('services', []), 'unknown service project: ' + str(project))
        owner = self._service_owner(project)
        if selector is None:
            require(not tokens, 'tokens require a selected procedure')
            return self._entry(owner, 'service-project')
        catalogue = self.project_catalogue(owner)
        roots = []
        for group, key in [('selectors', selector), *(('tokens', t) for t in tokens)]:
            require(key in catalogue[group], 'unknown selector: ' + project + '::' + key)
            roots.append((owner, catalogue[group][key]))
        return self._resolve(roots, 'service-operation', composition=bool(tokens), workspace=project, selector=selector)

    def voices(self):
        index = self.index()
        options = {'system': [s[6:] for s in index['routes'] if s.startswith('voice:')],
                   'area_defaults': {a: p['voice'] for a, p in index['areas'].items()
                                     if 'characters' not in p or 'voice' in p['characters']}}
        app = index.get('projects', {}).get('@app', {})
        if app.get('voice'):
            options['app_default'] = app['voice']
        return options

    def voice(self, name, workspace=None):
        area = self._area(workspace) if workspace is not None else None
        key = name.strip().casefold()
        if key == 'default':
            options = self.voices()
            label = options['area_defaults'].get(area)
            roots = []
            if label:
                profile = self._profile(area)
                slug = profile.get('characters', {}).get('voice')
                roots = [(area, 'character.' + slug if slug else profile['entry'])]
            elif 'app_default' in options:
                roots = [('@app', self._profile('@app')['entry'])]
                label = options['app_default']
            return self._resolve(roots, 'voice', workspace=area, voice=label or self.project.title(), selector=None)
        names = {'voice:' + key, 'voice-alias:' + key}
        matches = [s for s in self.index()['routes'] if s.casefold() in names]
        require(len(matches) == 1, 'unknown or ambiguous system voice: ' + name)
        selector = matches[0]
        owner, identity = self._select(selector)
        if selector.startswith('voice-alias:'):
            selectors = self.project_catalogue(owner)['records'][identity]['selectors']
            canonical = [s for s in selectors if s.startswith('voice:')]
            require(len(canonical) == 1, 'expected one canonical voice name: ' + name)
            selector = canonical[0]
        return self._resolve([(owner, identity)], 'voice', workspace=area,
                             voice=selector.removeprefix('voice:'), selector=selector)

    def libraries(self, workspace=None):
        idx = self.index()
        selected = idx['areas'][self._area(workspace)]['modules'] if workspace else idx['modules']
        return [{'id': m, **{k: idx['modules'][m][k] for k in
                            ('title', 'description', 'owners', 'record_count', 'serialized_bytes')}}
                for m in selected]

    def _owners(self, info):
        return [*info['owners'], *(self._service_owner(s) for s in info.get('service_owners', []))] or ['@app']

    def inspect(self, module, workspace=None):
        require(module in self.index()['modules'], 'unknown library: ' + module)
        info = self.index()['modules'][module]
        owners = self._owners(info)
        if workspace in self.index()['projects']:
            area = workspace
        else:
            area = self._area(workspace) if workspace else owners[0]
        catalogue = self.project_catalogue(area)
        require(module in catalogue['libraries'], 'library is not installed in area: ' + area)
        exports = [{'id': identity, **{k: r[k] for k in ('kind', 'selectors', 'description', 'requires')}}
                   for identity, r in catalogue['records'].items() if r['module'] == module]
        return {'id': module, **{k: v for k, v in info.items() if k not in {'file', 'sha256'}},
                **catalogue['libraries'][module], 'cost_workspace': area, 'exports': exports}

    def menu(self, workspace=None):
        if workspace is None:
            areas = self.workspaces()
            hint = 'Use menu AREA or voices.' if areas else 'No areas. Use voices or app-config for services.'
            return dict(project=self.project, areas=areas, hint=hint)
        c = self.catalogue(workspace)
        groups = c.get('command_groups')
        visible = {s for rows in (groups or {}).values() for s in rows}
        commands = [r for r in c['commands'] if groups is None or r['selector'] in visible]
        return {'project': self.project, 'workspace': c['workspace'], 'commands': commands, 'command_groups': groups,
                'definitions': c['definitions'], 'help': c['help']}

    def _select(self, selector, workspace=None, token=False):
        idx = self.index()
        group = 'tokens' if token else 'selectors'
        qualified = '::' in selector
        if qualified:
            workspace, selector = selector.split('::', 1)
        if qualified or workspace:
            area = self._area(workspace)
            match = self.catalogue(area)[group].get(selector)
            if match:
                return area, match
            require(not qualified, 'unknown selector: ' + area + '::' + selector)
        routes = idx['tokens' if token else 'routes']
        require(selector in routes, 'unknown selector: ' + selector)
        candidates = routes[selector]
        if len(candidates) != 1:
            raise AmbiguousSelector(selector, [a + '::' + selector for same in candidates for a in same])
        area = candidates[0][0]
        return area, self.project_catalogue(area)[group][selector]

    def _resolve(self, roots, mode, composition=False, **details):
        result, emitted, done, visiting = [], set(), set(), set()
        resources = []
        def visit(area, identity):
            key = (area, identity)
            require(key not in visiting, 'dependency cycle: ' + area + '::' + identity)
            if key in done:
                return
            cat = self.project_catalogue(area)
            require(identity in cat['records'], 'missing definition: ' + area + '::' + identity)
            loc = cat['records'][identity]
            ref = self.index()['modules'][loc['module']]
            mod = self.file(ref['file'], 'library', ref['sha256'])
            require(identity in mod['records'], 'missing library record: ' + identity)
            rec = mod['records'][identity]
            require(digest(rec) == loc['sha256'], 'record mismatch: ' + identity)
            require(rec.get('id') == identity and rec.get('requires') == loc['requires'] and
                    type(rec.get('text')) is str and rec['text'].strip(), 'invalid definition: ' + identity)
            visiting.add(key)
            for dependency in rec['requires']:
                visit(area, dependency)
            visiting.remove(key)
            done.add(key)
            semantic = loc['closure_sha256']
            if semantic in emitted:
                return
            emitted.add(semantic)
            provenance = {'workspace': area, 'module': loc['module'],
                          'qualified_id': area + '::' + identity, 'sha256': loc['sha256']}
            result.append({**rec, '_provenance': provenance})
            if rec['kind'] == 'resource':
                resources.append({**provenance, 'id': identity,
                                  'path': mod['resource_paths'][identity],
                                  'content_sha256': hashlib.sha256(rec['text'].encode()).hexdigest()})
        costs, instruction_costs = {}, {}
        for area, identity in roots:
            visit(area, identity)
            metadata = self.project_catalogue(area)['records'][identity]
            costs[area + '::' + identity] = metadata['closure_text_bytes']
            instruction_costs[area + '::' + identity] = metadata['closure_instruction_bytes']
        require(all(n < LIMIT for n in instruction_costs.values()), 'individual instruction budget exceeded')
        size = sum(len(r['text'].encode()) for r in result)
        resource_size = sum(len(r['text'].encode()) for r in result if r['kind'] == 'resource')
        require(composition or size - resource_size < LIMIT, 'selected instruction budget exceeded')
        receipt = {'mode': mode, 'release': self.release, **details,
                   'records': result, 'resources': resources, 'text_bytes': size,
                   'instruction_text_bytes': size - resource_size, 'resource_bytes': resource_size,
                   'root_text_bytes': costs, 'root_instruction_text_bytes': instruction_costs,
                   'files_read': list(self.reads)}
        self.operations.append({k: v for k, v in receipt.items() if k not in {'records', 'resources', 'files_read'}})
        return receipt

    def resolve(self, selector=None, workspace=None, tokens=()):
        if selector is None:
            require(not tokens, 'tokens require a selected procedure')
            return {'mode': 'native', 'records': [], 'resources': [], 'text_bytes': 0,
                    'instruction_text_bytes': 0, 'resource_bytes': 0, 'files_read': []}
        area, identity = self._select(selector, workspace)
        roots = [(area, identity)] + [self._select(t, area, token=True) for t in tokens]
        return self._resolve(roots, 'selected', composition=bool(tokens), selector=selector, workspace=area)

    def lookup(self, identity, workspace):
        project = workspace if workspace in self.index().get('projects', {}) else self._area(workspace)
        return self._resolve([(project, identity)], 'definition', workspace=project, identity=identity)

    def activate(self, workspace):
        return self._entry(self._area(workspace), 'area')

    def _capabilities(self, project):
        """Project the verified, scoped catalogue without opening any library bodies."""
        catalogue = self.project_catalogue(project)
        modules = self.index()['modules']
        libraries = {
            name: {'purpose': modules[name]['description'], 'bundles': list(info['bundles']), 'records': {}}
            for name, info in catalogue['libraries'].items()
        }
        for identity, record in catalogue['records'].items():
            item = {'kind': record['kind'], 'purpose': record['description']}
            if record['selectors']:
                item['selectors'] = record['selectors']
            libraries[record['module']]['records'][identity] = item
        return {'scope': project, 'libraries': libraries}

    def _entry(self, project, mode):
        info = self._metadata(project)
        catalogue = self.project_catalogue(project)
        if 'mission' in catalogue:
            info['mission'] = catalogue['mission']
        selectors = info.get('activation', [])
        roots = [(project, info['entry'])]
        roots.extend((project, catalogue['selectors'][s]) for s in selectors)
        result = self._resolve(roots, mode, composition=True, workspace=info['id'], profile=info,
                               activation=selectors, opening=info['opening'] if mode == 'area' else [])
        result['capabilities'] = self._capabilities(project)
        return result

    def load(self, module, bundle=None, workspace=None):
        info = self.inspect(module, workspace)
        bundles = info['bundles']
        if bundle is None:
            if 'default' in bundles:
                bundle = 'default'
            elif len(bundles) == 1:
                bundle = next(iter(bundles))
            else:
                raise PackageError('choose a named library bundle', module=module, bundles=list(bundles))
        require(bundle in bundles, 'unknown bundle: ' + str(bundle))
        area = info['cost_workspace']
        if not workspace:
            owners = self._owners(info)
            selected = tuple((i, self.project_catalogue(area)['records'][i]['closure_sha256'])
                             for i in bundles[bundle])
            for owner in owners:
                other = self.project_catalogue(owner)
                members = other['libraries'][module]['bundles'].get(bundle)
                if members is None or tuple((i, other['records'][i]['closure_sha256'])
                                            for i in members) != selected:
                    raise PackageError('library bundle needs an area', module=module, candidates=owners)
        return self._resolve([(area, i) for i in bundles[bundle]], 'library',
                             workspace=area, module=module, bundle=bundle)

    def materialize(self, selection, destination):
        require(selection.get('release') == self.release, 'foreign resource selection')
        dest = Path(destination).resolve()
        pending = {}
        for item in selection.get('resources', []):
            selected = self._resolve([(item['workspace'], item['id'])], 'resource')
            for current in selected['resources']:
                record = next(r for r in selected['records'] if r['_provenance']['qualified_id'] == current['qualified_id'])
                relative = Path(current['path'])
                require(not relative.is_absolute() and '..' not in relative.parts, 'unsafe resource path')
                target = (dest / relative).resolve()
                require(target.is_relative_to(dest) and target != dest, 'resource escapes destination')
                raw = record['text'].encode('utf-8')
                require(not target.exists() or target.is_file() and target.read_bytes() == raw,
                        'refusing to replace resource: ' + str(target))
                require(target not in pending or pending[target] == raw, 'resource output collision')
                pending[target] = raw
        for target, raw in pending.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                target.write_bytes(raw)
        return [str(p) for p in pending]

    def status(self):
        return {'project': self.project, 'release': self.release,
                'source': str(self.path), 'files_read': list(self.reads),
                'bootstrap_files': list(self.bootstrap_files), 'bootstrap_bytes': self.bootstrap_bytes,
                'noncore_bytes_read': self.bytes_read,
                **{'returned_' + k: sum(x[k] for x in self.operations) for k in
                   ('text_bytes', 'instruction_text_bytes', 'resource_bytes')},
                'operations': list(self.operations),
                'scope': 'This reader instance only; not evidence of assistant reading or context eviction.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', help='Package ZIP or loose core')
    queries = 'startup native areas app-config deployment services service-controls voices status'.split()
    statements = ['vision', 'mission', 'session-rules']
    actions = 'core boot deploy menu libraries voice inspect lookup service-project activate load resolve materialize'.split()
    p.add_argument('action', choices=queries + statements + actions)
    p.add_argument('selector', nargs='?')
    p.add_argument('--workspace')
    p.add_argument('--token', action='append', default=[])
    p.add_argument('--select', help='Procedure in the selected service project')
    p.add_argument('--bundle')
    p.add_argument('--destination', type=Path)
    p.add_argument('--instructions-only', action='store_true', help='Hide executable source bodies.')
    a = p.parse_args()
    action = a.action
    try:
        require(a.select is None or action == 'service-project', '--select needs service-project')
        if action == 'core':
            core, raw, name, _ = _core_source(Path(a.source).resolve())
            print(json.dumps({'core_verified': True, 'format': core['format'],
                              'core_sha256': hashlib.sha256(raw).hexdigest(), 'bootstrap_files': [name]}, indent=2))
            return
        r = Reader(a.source)
        if action == 'boot':
            result = {'status': 'loaded', 'core_verified': True, 'package_verified': True,
                      'bootstrap_files': r.bootstrap_files, 'project': r.project, 'release': r.release,
                      'entry_kind': r.package.get('entry_kind'), 'libraries_read': []}
        elif action == 'mission' and a.selector:
            area = r._area(a.selector)
            result = r.project_catalogue(area).get('mission') or r.lookup(r._metadata(area)['entry'], area)
        elif action in statements:
            result = r.statement(action.replace('-', '_'))
        elif action == 'deploy':
            require(a.selector and a.destination, 'deploy requires target and --destination ZIP')
            result = {'path': str(r.deploy(a.selector, a.destination))}
        elif action in queries:
            method = {'native': 'resolve', 'areas': 'workspaces'}.get(action, action.replace('-', '_'))
            result = getattr(r, method)()
        elif action in ('menu', 'libraries'): result = getattr(r, action)(a.workspace)
        else:
            require(a.selector, 'selector required')
            if action in ('voice', 'inspect', 'lookup'):
                require(action != 'lookup' or a.workspace, 'lookup requires --workspace')
                result = getattr(r, action)(a.selector, a.workspace)
            elif action == 'service-project': result = r.service_project(a.selector, a.select, a.token)
            elif action == 'activate': result = r.activate(a.selector)
            elif action == 'load': result = r.load(a.selector, a.bundle, a.workspace)
            else:
                result = r.resolve(a.selector, a.workspace, a.token)
                if action == 'materialize':
                    require(a.destination, 'materialize requires --destination')
                    result = {'paths': r.materialize(result, a.destination)}
        if a.destination and action in ('service-controls', 'service-project', 'lookup'):
            result['paths'] = r.materialize(result, a.destination)
        if a.instructions_only and isinstance(result, dict) and 'records' in result:
            result = {**result, 'records': [r for r in result['records'] if r['kind'] != 'resource'],
                      'resource_text_omitted': True, 'visible_text_bytes': result.get('instruction_text_bytes', 0)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (PackageError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile,
            RuntimeError, NotImplementedError) as exc:
        print(json.dumps(exc.details if isinstance(exc, PackageError) else {'error': str(exc)}))
        p.exit(2)


if __name__ == '__main__':
    main()
