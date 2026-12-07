"""Resolve a Lounge participant from the pinned app. Session state belongs to ICARUS."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile


LOUNGE = 'lounge'


class GuestError(ValueError):
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = {'error': message, **details}


def candidate(source, name, membership, owner, record, aliases=()):
    return {'source': source, 'participant': name, 'participant_id': source + '::' + name,
            'membership': membership, 'aliases': list(aliases), 'owner': owner, 'record': record}


def available(reader, workspace, *, qualifier='', spelling=None):
    """List installed identities and their sources using routing and catalogue metadata only."""
    if not workspace or reader.catalogue(workspace)['workspace'] != LOUNGE:
        raise GuestError('Lounge workspace required')
    index = reader.index()
    lounge = index['areas'][LOUNGE]
    catalogue = reader.catalogue(LOUNGE)
    rows = []
    for selector in lounge['activation']:
        if selector.startswith('persona:'):
            identity = catalogue['selectors'][selector]
            label = catalogue['records'][identity]['description']
            rows.append(candidate(LOUNGE, label, 'core', LOUNGE, identity))
    for slug in lounge.get('characters', {}).get('guests', []):
        identity = 'character.' + slug
        label = catalogue['records'][identity]['description']
        rows.append(candidate(LOUNGE, label, 'guest', LOUNGE, identity))
    for area, profile in index['areas'].items():
        membership = 'host' if area == LOUNGE else 'guest'
        if 'characters' in profile:
            voice = profile['characters'].get('voice')
            if not voice:
                continue
            portrayal = 'character.' + voice
        else:
            # Older packages can explicitly bind a separate voice record through the entry.
            catalogue = reader.catalogue(area)
            portrayal = catalogue['selectors'].get('voice:' + profile['voice'], profile['entry'])
        rows.append(candidate(area, profile['voice'], membership, area, portrayal))
    for name in reader.voices()['system']:
        selector = 'voice:' + name
        for owners in index['routes'][selector]:
            owner = owners[0]
            source = reader.project_catalogue(owner)
            identity = source['selectors'][selector]
            selectors = source['records'][identity]['selectors']
            aliases = [s.removeprefix('voice-alias:') for s in selectors if s.startswith('voice-alias:')]
            source_name = 'system' if len(index['routes'][selector]) == 1 else owner
            rows.append(candidate(source_name, name, 'guest', owner, identity, aliases))
    groups = {}
    for row in rows:
        record = reader.project_catalogue(row['owner'])['records'][row['record']]
        key = (record['module'], row['record'], record['closure_sha256'])
        groups.setdefault(key, []).append(row)
    people = []
    for sources in groups.values():
        if spelling is not None and not hasattr(reader, 'workspace_collections'):
            scoped = (r for r in sources if not qualifier or r['source'] == qualifier or
                      (qualifier == '@app' and r['owner'] == qualifier))
            if not any(spelling == name.casefold() for r in scoped for name in [r['participant'], *r['aliases']]):
                continue
        primary = next((r for r in sources if r['membership'] in ('core', 'host')), None)
        if primary is None:
            primary = next((r for r in sources if r['source'] == 'system'), sources[0])
        people.append({**primary,
                       'sources': sorted({r['source'] for r in sources}),
                       'source_ids': sorted({r['participant_id'] for r in sources}),
                       'aliases': sorted({name for r in sources for name in [r['participant'], *r['aliases']]} -
                                         {primary['participant']})})
    if hasattr(reader, 'workspace_collections'):
        view = reader.workspace_collections.view()
        roster = next((r for r in view['items'].values() if r['kind'] == 'roster'), None)
        if roster:
            # A former resident is still available by explicit invitation.
            selected = []
            for member in roster['value']['members']:
                if 'installed' in member:
                    identity = reader.project_catalogue(LOUNGE)['selectors'][member['installed']]
                    chosen = next(row for row in people if row['record'] == identity)
                    selected.append({**chosen, 'roster_id': member['installed']})
                else:
                    key = reader.workspace_collections.owner
                    seat = 'workspace-' + hashlib.sha256(key.encode()).hexdigest() + '::' + member['id']
                    selected.append(dict(participant=member['name'], participant_id=seat, membership='core',
                                         aliases=[], owner=LOUNGE, record=member['id'], source='personal',
                                         roster_id='personal:' + member['id'],
                                         sources=['personal'], source_ids=[seat], personal=member))
            selected_ids = {r['participant_id'] for r in selected}
            people = selected + [{**r, 'membership': 'guest' if r['membership'] == 'core' else r['membership']}
                                 for r in people if r['participant_id'] not in selected_ids]
        if spelling is not None:
            people = [row for row in people if (not qualifier or qualifier in row['sources']) and
                      spelling in {s.casefold() for s in (row['participant'], *row['aliases'])}]
            for row in people:
                row['selection'] = view['selection']
                row['known_facts'] = [rel['fact'] for rel in roster['value']['relationships']
                                      if row.get('roster_id') in rel['known_to']] if roster else []
    # Earlier embedded readers keep the app release in their combined core.
    release = reader.release if hasattr(reader, 'release') else reader.core['release']
    return {'mode': 'lounge-guests', 'workspace': LOUNGE, 'release': release, 'candidates': people}


def resolve(reader, name, workspace, *, inspection=False):
    """Read one complete characterization with its declared prerequisites. No admission or activation."""
    qualifier, separator, label = name.strip().rpartition('::')
    source = qualifier.strip().casefold()
    key = label.strip().casefold()
    if separator and not source:
        raise GuestError('missing Lounge participant source')
    if source and source not in ('system', '@app', 'personal'):
        source = reader.catalogue(source)['workspace']
    matches = available(reader, workspace, qualifier=source, spelling=key)['candidates']
    if not matches:
        raise GuestError('unknown Lounge participant: ' + name)
    if len(matches) != 1:
        raise GuestError('ambiguous Lounge participant: ' + name,
                         candidates=[('personal::' + row['participant']) if 'personal' in row else row['participant_id']
                                     for row in matches])
    chosen = matches[0]
    if 'personal' in chosen:
        return {**chosen, 'workspace': LOUNGE, 'release': reader.release,
                'mode': 'lounge-guest-help' if inspection else 'lounge-guest'}
    selection = reader.lookup(chosen['record'], chosen['owner'])
    return {**selection, **chosen, 'workspace': LOUNGE,
            'mode': 'lounge-guest-help' if inspection else 'lounge-guest'}


def restore(reader, state, workspace):
    """Normalize saved seat IDs without inviting, activating, or discarding unavailable guests."""
    if not isinstance(state, dict):
        raise GuestError('room state must be an object')
    rows = available(reader, workspace)['candidates']
    by_id = {alias: row for row in rows for alias in row['source_ids']}
    area_aliases = reader.index()['aliases']
    restored = dict(state)
    for field in ('guests', 'panel', 'exclusions'):
        if field not in state:
            continue
        ids = state[field]
        guest_map = field == 'guests' and isinstance(ids, dict)
        if not guest_map and not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise GuestError(field + ' must contain participant IDs')
        normalized = {}
        for old_id in ids:
            row = by_id.get(old_id)
            if row is None:
                source, separator, person = old_id.partition('::')
                if separator:
                    area = area_aliases.get(source.casefold())
                    if area:
                        row = by_id.get(area + '::' + person)
            if row and field == 'guests' and row['membership'] != 'guest':
                continue
            new_id = row['participant_id'] if row else old_id
            if new_id not in normalized or new_id == old_id:
                value = ids[old_id] if guest_map else None
                if row and isinstance(value, dict):
                    value = {**value, 'source': row['source']}
                normalized[new_id] = value
        restored[field] = normalized if guest_map else list(normalized)
    suspended = sorted({i for field in ('guests', 'panel', 'exclusions')
                        for i in restored.get(field, []) if i not in by_id})
    return {'mode': 'lounge-room-restore', 'workspace': LOUNGE, 'state': restored, 'suspended': suspended}


def open_reader(reader_path, source):
    # Match the user-retained reader to the package before executing its exact bytes.
    if source.suffix.lower() == '.zip':
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            if names.count('art_ducko_core.json') != 1:
                raise GuestError('expected one Art Ducko core')
            with archive.open('art_ducko_core.json') as stream:
                core = stream.read(1000001)
    else:
        with source.open('rb') as stream:
            core = stream.read(1000001)
    if len(core) > 1000000:
        raise GuestError('core too large')
    expected = json.loads(core)['loader_source'].encode()
    with reader_path.open('rb') as stream:
        if stream.read(len(expected) + 1) != expected:
            raise GuestError('supplied reader differs from package core')
    namespace = {'__name__': 'retained_reader', '__file__': str(reader_path)}
    exec(compile(expected, str(reader_path), 'exec'), namespace)
    return namespace['Reader'](source)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reader', type=Path, help='Retained, verified app reader')
    parser.add_argument('source', type=Path, help='Retained ZIP or loose core')
    parser.add_argument('action', choices=['list', 'inspect', 'resolve', 'restore'])
    parser.add_argument('name', nargs='?')
    parser.add_argument('--state', type=Path, help='Saved JSON room state for restore')
    parser.add_argument('--workspace', required=True)
    parser.add_argument('--collection-file', type=Path)
    parser.add_argument('--owner', help='authorized workspace identity')
    parser.add_argument('--instructions-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        reader = open_reader(args.reader, args.source)
        if args.collection_file or args.owner:
            if not (args.collection_file and args.owner):
                raise GuestError('personal roster needs the collection file and workspace owner')
            resources = reader.lookup('resource.workspace_packs', LOUNGE)['records']
            runtime = next(r for r in resources if r['id'] == 'resource.workspace_packs')
            namespace = {}
            exec(compile(runtime['text'], runtime['id'], 'exec'), namespace)
            reader.workspace_collections = namespace['Catalogue'](reader, LOUNGE, args.owner, args.collection_file)
        if args.action == 'restore':
            if args.name or not args.state:
                raise GuestError('restore takes --state FILE')
            result = restore(reader, json.loads(args.state.read_text(encoding='utf-8')), args.workspace)
        elif args.state:
            raise GuestError('--state requires restore')
        elif args.action == 'list':
            if args.name:
                raise GuestError('list takes no participant name')
            result = available(reader, args.workspace)
        else:
            if not args.name:
                raise GuestError('participant name required')
            result = resolve(reader, args.name, args.workspace, inspection=args.action == 'inspect')
            if args.instructions_only and 'records' in result:
                result['records'] = [r for r in result['records'] if r['kind'] != 'resource']
                result['resource_text_omitted'] = True
                result['visible_text_bytes'] = result['instruction_text_bytes']
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as error:
        print(json.dumps(getattr(error, 'details', {'error': str(error)})), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
