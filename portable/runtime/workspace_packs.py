"""Versioned project collections. Only the installed project supplies schemas and validators."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import zipfile


LIMIT = 8_000_000
NAME = re.compile(r'[a-z][a-z0-9_-]{0,95}')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def decode(data):
    def pairs(items):
        obj = dict(items)
        check(len(obj) == len(items), 'duplicate JSON field')
        return obj
    return json.loads(data, object_pairs_hook=pairs)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def names(value):
    return isinstance(value, list) and all(text(s) for s in value) and len(set(value)) == len(value)


def definition(reader, scope, identity):
    return next(r for r in reader.lookup(identity, scope)['records'] if r['id'] == identity)


def validate_contract(kinds):
    check(isinstance(kinds, dict) and kinds, 'project needs at least one collection')
    for key, spec in kinds.items():
        check(NAME.fullmatch(key) and isinstance(spec, dict) and
              {'version', 'fields'} <= spec.keys() <= {'version', 'fields', 'validator', 'single', 'rules'},
              'invalid collection declaration')
        check(type(spec['version']) is int and spec['version'] > 0, 'invalid contract version')
        check(isinstance(spec['fields'], dict) and spec['fields'] and
              all(NAME.fullmatch(k) and t in ('text', 'texts', 'object', 'array', 'integer', 'boolean')
                  for k, t in spec['fields'].items()), 'invalid collection fields')
        check(names(spec.get('rules', [])), 'invalid governing records')
        check(type(spec.get('single', False)) is bool, 'invalid selection limit')
        check('validator' not in spec or re.fullmatch(r'resource\.[a-z][a-z0-9_.-]*', spec['validator']),
              'invalid installed validator')
    return kinds


class Catalogue:
    def __init__(self, reader, project, owner, path, *, service=False):
        check(text(owner) and NAME.fullmatch(project), 'workspace owner and project ID required')
        self.project, self.owner, self.path = project, owner, Path(path)
        self.reader = reader
        self.service = service
        if service:
            check(project in reader.index()['services'], 'service is not installed locally')
            self.scope = reader._service_owner(project)
        else:
            check(project == reader.app_config().get('standalone_project') or project in reader.index()['areas'], 'interactive project has no area here')
            self.scope = project
        self.base = reader.project_catalogue(self.scope)
        contract = definition(reader, self.scope, 'collection.' + project)
        self.kinds = validate_contract(decode(contract['text']))
        for kind in self.kinds.values():
            for rule in kind.get('rules', []):
                check(rule in contract['requires'] and self.base['records'].get(rule, {}).get('kind') == 'rule',
                      'missing collection governing rule: ' + rule)
            if 'validator' in kind:
                validator = kind['validator']
                check(validator in contract['requires'] and self.base['records'].get(validator, {}).get('kind') == 'resource',
                      'missing collection validator: ' + validator)
        self.builtin = {**self.base['tokens'], **self.base['selectors']}
        self.validators = {}

    def read(self):
        check(self.path.is_file(), 'selected workspace collection file is unavailable')
        with self.path.open('rb') as stream:
            data = stream.read(LIMIT + 1)
        check(len(data) <= LIMIT, 'workspace file exceeds limit')
        ledger = decode(data)
        if self.service:
            check(isinstance(ledger, dict) and ledger.get('format') == 'ads/collection-handoff/1',
                  'service needs an explicitly scoped handoff, never a workspace ledger')
            check(set(ledger) == {'format', 'owner', 'project', 'selector', 'selected', 'revisions', 'installed', 'integrity'}
                  and digest({k: v for k, v in ledger.items() if k != 'integrity'}) == ledger['integrity'],
                  'damaged collection handoff')
            self.permitted = ledger['selector']
            for record, expected in ledger['installed'].items():
                check(self.base['records'].get(record, {}).get('closure_sha256') == expected,
                      'installed dependency differs in the receiving service: ' + record)
            ledger = {k: v for k, v in ledger.items() if k in ('owner', 'project', 'selected', 'revisions')}
            ledger['format'] = 'ads/workspace-collections/1'
        check(isinstance(ledger, dict) and set(ledger) == {'format', 'owner', 'project', 'revisions', 'selected'}
              and ledger['format'] == 'ads/workspace-collections/1' and ledger['owner'] == self.owner
              and ledger['project'] == self.project, 'wrong workspace, project or storage format')
        check(isinstance(ledger['revisions'], dict) and isinstance(ledger['selected'], dict),
              'invalid workspace collection index')
        return ledger

    @contextmanager
    def lock(self):
        # Readers see an entire generation through atomic rename. Writers compare under one stable lock.
        with self.path.with_name(self.path.name + '.lock').open('a+b') as lock:
            if os.name == 'nt':
                import msvcrt
                if not lock.tell():
                    lock.write(b'0')
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def write(self, ledger):
        data = json.dumps(ledger, ensure_ascii=False, allow_nan=False, indent=2).encode() + b'\n'
        check(len(data) <= LIMIT, 'workspace file exceeds limit')
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            tmp = Path(stream.name)
        try:
            with tmp.open('wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(self.path)
        finally:
            tmp.unlink(missing_ok=True)
        return digest(ledger)

    def create(self):
        check(not self.service, 'service collection access is read-only')
        with self.lock():
            check(not self.path.exists() and not self.path.is_symlink(), 'workspace file already exists')
            return self.write(dict(format='ads/workspace-collections/1', owner=self.owner,
                                   project=self.project, revisions={}, selected={}))

    def validate_item(self, item):
        check(isinstance(item, dict) and set(item) == {'id', 'kind', 'version', 'aliases', 'requires', 'value'},
              'invalid item envelope')
        check(isinstance(item['id'], str) and NAME.fullmatch(item['id']) and not item['id'].startswith('builtin-'),
              'invalid item ID')
        check(isinstance(item['kind'], str) and item['kind'] in self.kinds, 'unsupported project collection')
        spec = self.kinds[item['kind']]
        check(type(item['version']) is int and item['version'] == spec['version'], 'incompatible contract version')
        check(names(item['aliases']) and names(item['requires']), 'invalid aliases or dependencies')
        check(all('::' not in alias and len(alias) <= 120 for alias in item['aliases']), 'invalid alias')
        value = item['value']
        check(isinstance(value, dict) and value.keys() == spec['fields'].keys(), 'incorrect item fields')
        tests = {'text': text, 'texts': lambda v: isinstance(v, list) and all(text(s) for s in v),
                 'object': lambda v: isinstance(v, dict), 'array': lambda v: isinstance(v, list),
                 'integer': lambda v: type(v) is int, 'boolean': lambda v: type(v) is bool}
        for field, kind in spec['fields'].items():
            check(tests[kind](value[field]), 'invalid field: ' + field)
        if 'validator' in spec:
            ident = spec['validator']
            if ident not in self.validators:
                # The executable comes solely from the verified project package and its declared resource.
                record = definition(self.reader, self.scope, ident)
                check(record['kind'] == 'resource', 'validator must be an installed resource')
                namespace = {}
                exec(compile(record['text'], ident, 'exec'), namespace)
                self.validators[ident] = namespace
            self.validators[ident]['validate'](item, self)
        return item

    def revision(self, ledger, key, rev):
        row = ledger['revisions'].get(key, {}).get(rev)
        check(isinstance(row, dict) and digest(row) == rev and row.get('id') == key,
              'missing or damaged item revision: ' + key)
        return row

    def active(self, ledger):
        items, selectors, singles = {}, {}, set()
        occupied = {s.casefold() for s in self.builtin}
        for key, rev in ledger['selected'].items():
            row = self.validate_item(self.revision(ledger, key, rev))
            if self.kinds[row['kind']].get('single'):
                check(row['kind'] not in singles, 'multiple active selections for ' + row['kind'])
                singles.add(row['kind'])
            for alias in row['aliases']:
                normalized = alias.casefold()
                check(normalized not in occupied, 'selector collision: ' + alias)
                occupied.add(normalized)
                selectors[alias] = key
            items[key] = row
        for validator_id in dict.fromkeys(self.kinds[row['kind']].get('validator') for row in items.values()):
            validate_catalogue = self.validators.get(validator_id, {}).get('validate_catalogue')
            if validate_catalogue:
                validate_catalogue(selectors, self)
        ordered, pending = {}, set()
        def visit(key):
            if key in ordered:
                return
            check(key not in pending, 'cyclic workspace dependency: ' + key)
            pending.add(key)
            for token in items[key]['requires']:
                if token in selectors:
                    visit(selectors[token])
                else:
                    check(token in self.builtin, 'missing dependency: ' + token)
            pending.remove(key)
            ordered[key] = items[key]
        for key, row in items.items():
            visit(key)
            ident = self.kinds[row['kind']].get('validator')
            validate = self.validators.get(ident, {}).get('validate_selection')
            if validate:
                validate(row, items, selectors, self)
        return ordered, selectors

    def change(self, action, expected, *, item=None, key=None, rev=None, archive=None):
        check(not self.service, 'service collection access is read-only')
        with self.lock():
            ledger = self.read()
            check(digest(ledger) == expected, 'workspace was revised; reopen and reconcile before saving')
            if action in ('save', 'restore'):
                if action == 'restore':
                    source = Catalogue(self.reader, self.project, self.owner, archive)
                    item = source.revision(source.read(), key, rev)
                self.validate_item(item)
                key = item['id']
                for prior in ledger['revisions'].get(key, {}).values():
                    check(prior['kind'] == item['kind'], 'stable item cannot change its collection kind')
                rev = digest(item)
                validator = self.validators.get(self.kinds[item['kind']].get('validator'), {})
                if action == 'save' and rev not in ledger['revisions'].get(key, {}) and 'validate_new' in validator:
                    validator['validate_new'](item, self)
                ledger['revisions'].setdefault(key, {})[rev] = item
            elif action == 'select':
                row = self.validate_item(self.revision(ledger, key, rev))
                if self.kinds[row['kind']].get('single'):
                    for old, old_rev in list(ledger['selected'].items()):
                        if self.revision(ledger, old, old_rev)['kind'] == row['kind']:
                            del ledger['selected'][old]
                ledger['selected'][key] = rev
                self.active(ledger)
            elif action == 'deselect':
                check(key in ledger['selected'], 'item is not selected')
                del ledger['selected'][key]
                self.active(ledger)
            elif action == 'defaults':
                ledger['selected'].clear()
            else:
                raise ValueError('unknown change')
            return {'selection': self.write(ledger), 'id': key, 'revision': rev}

    def view(self):
        ledger = self.read()
        items, selectors = self.active(ledger)
        return {'owner': self.owner, 'project': self.project, 'release': self.reader.release,
                'selection': digest(ledger), 'selected': ledger['selected'],
                'items': items, 'selectors': selectors, 'installed': sorted(self.builtin)}

    @staticmethod
    def directory(view):
        return {**view, 'items': {key: {'kind': row['kind'], 'aliases': row['aliases'],
                                        'revision': view['selected'][key]} for key, row in view['items'].items()}}

    def activate(self):
        check(not self.service, 'a service cannot open an interactive area')
        view = self.view()
        profile = self.reader._metadata(self.scope)
        opening = {'activation': list(profile.get('activation', [])), 'opening': list(profile['opening'])}
        for row in view['items'].values():
            validator = self.kinds[row['kind']].get('validator')
            hook = self.validators.get(validator, {}).get('opening')
            if hook:
                hook(row, opening, self)
        catalogue = self.reader.project_catalogue(self.scope)
        roots = [(self.scope, profile['entry'])]
        roots.extend((self.scope, catalogue['selectors'][key]) for key in opening['activation'])
        receipt = self.reader._resolve(roots, 'area', composition=True, workspace=self.scope,
                                       profile={**profile, 'mission': catalogue.get('mission')}, **opening)
        receipt['capabilities'] = self.reader._capabilities(self.scope)
        receipt['workspace_collections'] = self.directory(view)
        return receipt

    def handoff(self, selector):
        check(not self.service, 'a service cannot delegate a workspace collection')
        # Keep a single immutable read across resolution and selecting the revision bytes.
        result = self.resolve(selector)
        definitions = result.get('definitions', [{'origin': 'installed', 'selection': result}])
        selected, revisions, installed = {}, {}, {}
        for entry in definitions:
            if entry['origin'] == 'workspace':
                row, rev = entry['item'], entry['revision']
                selected[row['id']] = rev
                revisions[row['id']] = {rev: row}
            else:
                for record in entry['selection']['records']:
                    identity = record['id']
                    installed[identity] = self.base['records'][identity]['closure_sha256']
        envelope = dict(format='ads/collection-handoff/1', owner=self.owner, project=self.project,
                        selector=selector, selected=selected, revisions=revisions, installed=installed)
        return {**envelope, 'integrity': digest(envelope)}

    def resolve(self, selector):
        view = self.view()
        if self.service:
            check(selector == self.permitted, 'selector outside service handoff')
        if selector not in view['selectors']:
            check(selector in self.builtin, 'unknown selector: ' + selector)
            return self.reader.lookup(self.builtin[selector], self.scope)
        result, done = [], set()
        def collect(token):
            if token in done:
                return
            done.add(token)
            if token in view['selectors']:
                key = view['selectors'][token]
                row = view['items'][key]
                for rule in self.kinds[row['kind']].get('rules', []):
                    ref = ('rule', rule)
                    if ref not in done:
                        result.append({'origin': 'installed', 'selection': self.reader.lookup(rule, self.scope)})
                        done.add(ref)
                for dep in row['requires']:
                    collect(dep)
                result.append({'origin': 'workspace', 'revision': view['selected'][key], 'item': row})
            else:
                result.append({'origin': 'installed', 'selection': self.reader.lookup(self.builtin[token], self.scope)})
        collect(selector)
        return {'selector': selector, 'project': self.project, 'release': self.reader.release, 'definitions': result}


def open_reader(source, reader_path):
    # Host has already verified the installed ZIP. Never execute an independently supplied reader.
    with zipfile.ZipFile(source) as archive:
        core = decode(archive.read('art_ducko_core.json'))
    code = Path(reader_path).read_bytes()
    check(code == core['loader_source'].encode(), 'reader differs from installed core')
    namespace = {'__name__': 'installed_reader', '__file__': str(reader_path)}
    exec(compile(code, str(reader_path), 'exec'), namespace)
    return namespace['Reader'](source)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reader', type=Path)
    p.add_argument('package', type=Path)
    p.add_argument('project')
    p.add_argument('owner')
    p.add_argument('file', type=Path)
    p.add_argument('--service', action='store_true', help='use only the installed local service role')
    a = p.add_subparsers(dest='action', required=True)
    for name in ('init', 'open', 'history', 'activate'):
        a.add_parser(name)
    for name in ('resolve', 'handoff'):
        a.add_parser(name).add_argument('selector')
    inspect = a.add_parser('inspect')
    inspect.add_argument('id')
    inspect.add_argument('revision')
    for name in ('save', 'restore', 'select', 'deselect', 'defaults'):
        action = a.add_parser(name)
        action.add_argument('--expect', required=True)
        if name == 'save':
            action.add_argument('item', type=Path)
        if name == 'restore':
            action.add_argument('archive', type=Path)
        if name in ('restore', 'select', 'deselect'):
            action.add_argument('id')
        if name in ('restore', 'select'):
            action.add_argument('revision')
    args = p.parse_args()
    try:
        api = Catalogue(open_reader(args.package, args.reader), args.project, args.owner, args.file, service=args.service)
        if args.service and args.action != 'resolve':
            raise ValueError('service collection access is read-only')
        if args.action == 'init':
            result = {'selection': api.create()}
        elif args.action == 'open':
            result = api.directory(api.view())
        elif args.action == 'activate':
            result = api.activate()
        elif args.action == 'inspect':
            result = api.revision(api.read(), args.id, args.revision)
        elif args.action == 'history':
            ledger = api.read()
            result = {'selection': digest(ledger), 'selected': ledger['selected'],
                      'revisions': {k: list(v) for k, v in ledger['revisions'].items()}}
        elif args.action == 'handoff':
            result = api.handoff(args.selector)
        elif args.action == 'resolve':
            result = api.resolve(args.selector)
        else:
            item = decode(args.item.read_bytes()) if args.action == 'save' else None
            result = api.change(args.action, args.expect, item=item, key=getattr(args, 'id', None),
                                rev=getattr(args, 'revision', None), archive=getattr(args, 'archive', None))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
        p.exit(2, str(exc) + '\n')


if __name__ == '__main__':
    main()
