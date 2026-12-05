"""Bounded archive planning and a rebuildable private manifest search projection.

Classification and provider observations come from the caller. This module checks
their shape and consistency; it does not authenticate consent, invent metadata,
scan providers, run a background worker or read artifact binaries for search.
"""
import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import re
import sys
import unicodedata

from artifact_provenance import capture, validate as validate_provenance
from librarian_curation import apply_amendments, check_review
from service_controls import stored_format, Services, ServiceError, encoded, now, read, require, safe


DEFAULT_ROOT = '/Art Ducko Artifacts'
FORMAT = 'art-ducko-artifact-catalogue/1'
STOP_WORDS = set('a an and are as at be did do find for from get give had have i in '
                 'is it made make me my of on or our please retrieve show that the '
                 'them there these this those to us was we were what when where '
                 'which with you'.split())


def _text(value, field, optional=False):
    require(optional and value is None or type(value) is str and value.strip(),
            'nonempty text required: ' + field)


def _path(value):
    require(type(value) is str and value == unicodedata.normalize('NFC', value),
            'archive root must be NFC text')
    tail = re.sub(r'^ns:[0-9]+/', '', value)
    require(tail.startswith('/') and tail != '/' and not tail.endswith('/') and
            '\\' not in tail and all(p and p not in {'.', '..'} and p == p.strip()
                                     for p in tail[1:].split('/')) and
            not any(ord(c) < 32 for c in value), 'exact non-root archive path required')
    return value


def bootstrap(account_id, authorization, root=DEFAULT_ROOT, *, app=None):
    """Plan one authorized generated-output archive; never enable or write it.

authorization records the actual owner direction. A nonempty string is evidence
supplied by the caller, not a grant authenticated or manufactured by this helper.
Provider identity, folder existence/access and parent creation are checked by the
calling workflow before performing this exact plan. Existing roots are reused.
"""
    _text(account_id, 'observed account ID')
    _text(authorization, 'standing owner authorization')
    root = _path(root)
    if app is not None:
        require(isinstance(app, str) and re.fullmatch(r'[a-z][a-z0-9_-]*', app),
                'canonical app ID required')
    config = {'format': 'art-ducko-artifact-store/1', 'provider': 'dropbox',
              'account_id': account_id, 'root': root}
    policy = {'format': 'art-ducko-librarian-policy/1', 'account_id': account_id,
              'root': root, 'authorization': authorization,
              'scope': 'successful outputs created in ' + (app or 'Art Ducko'),
              'classification': 'assistant-selected names, metadata and cross-area associations',
              'automatic_work': 'only while the shared Librarian service is enabled',
              'excluded': ['unsolicited import of existing files or uploaded inputs',
                           'code/configuration and service bookkeeping',
                           'overwrite', 'delete', 'share', 'move existing holdings',
                           'new account connections', 'paid operations']}
    return {'config': config, 'policy': policy,
            'folders': [root, root + '/artifacts', root + '/catalogue'],
            'policy_path': root + '/librarian-policy.json',
            'authorization_authenticated': False, 'background_execution': False}


def prepare_result(request, store, policy):
    """Accession one observed successful output through the existing transaction.

The runtime supplies the actual result event and evidence-based classification.
The enabled gate is checked before inspecting the request, policy or source.
There is no callback into the host; the calling assistant must run returned I/O.
"""
    require(store.services is not None, 'automatic accession requires shared services')
    if not store.services.list('librarian')['services'][0]['enabled']:
        return {'status': 'disabled', 'action': 'none'}
    require(type(request) is dict and {'source', 'event_id', 'origin', 'category',
            'outcome', 'context', 'classification', 'media_type'} <= set(request)
            and set(request) <= {'source', 'event_id', 'origin', 'category', 'outcome',
            'context', 'classification', 'media_type', 'definitions', 'relationships'},
            'invalid observed artifact result')
    if (request['origin'], request['category'], request['outcome']) != (
            'created-output', 'artifact', 'succeeded'):
        return {'status': 'ineligible', 'action': 'none',
                'reason': 'only successful newly created artifacts are in standing scope'}
    require(type(policy) is dict and stored_format(policy.get('format'), 'librarian-policy/1'),
            'bounded standing accession policy required')
    deployment = store.services.deployment or {}
    app = deployment.get('app')
    expected = bootstrap(store.config['account_id'], policy.get('authorization'),
                         store.config['root'], app=app)['policy']
    require(policy == expected, 'policy does not match this app, account, root and bounded scope')
    context = request['context']
    require(type(context) is dict and context.get('outcome') == 'succeeded',
            'successful observed execution context required')
    retain = ('prompt-retention' in store.services.definitions and
              store.services.list('prompt-retention')['services'][0]['enabled'])
    provenance = capture(request['source'], context, request.get('definitions'),
                         retain_prompt=retain)
    catalogue = make_catalogue(request['classification'], provenance)
    if 'curation' in catalogue:
        check_review(catalogue['curation'], provenance['output']['sha256'], request['media_type'])
    extension = Path(request['source']).suffix
    if not extension:
        import mimetypes
        extension = mimetypes.guess_extension(request['media_type']) or '.bin'
    identity = accession_identity(request['event_id'], catalogue['title'], extension)
    # Provenance is part of the transaction fingerprint, including its historical spelling.
    producer = app or 'Art Ducko'
    metadata = {'media_type': request['media_type'],
                'provenance': f'Successful {producer} output; exact observed context in catalogue provenance_record',
                'source_area': context.get('area') or 'neutral', 'audience': 'private owner archive',
                'relationships': request.get('relationships', []), 'catalogue': catalogue}
    return store.prepare(request['source'], request['event_id'], identity['artifact_id'],
                         metadata, automatic=True, filename=identity['filename'])


def validate_catalogue(value):
    require(type(value) is dict and set(value) - {'curation'} == {
        'format', 'title', 'description', 'tags', 'areas', 'project',
        'session_reference', 'session_purpose', 'provenance_record'} and
        stored_format(value['format'], 'artifact-catalogue/1'), 'invalid catalogue metadata')
    for key in ('title', 'description'):
        _text(value[key], key)
    for key in ('project', 'session_reference', 'session_purpose'):
        _text(value[key], key, optional=True)
    require(type(value['areas']) is list and all(type(x) is str and x.strip()
            for x in value['areas']) and len(set(value['areas'])) == len(value['areas']),
            'areas must be distinct supplied area names')
    require(type(value['tags']) is list, 'tags must be a list')
    for tag in value['tags']:
        require(type(tag) is dict and set(tag) == {'value', 'origin', 'confidence', 'evidence'},
                'tag requires value, origin, confidence and evidence')
        _text(tag['value'], 'tag value'); _text(tag['evidence'], 'tag evidence')
        require(type(tag['origin']) is str and tag['origin'] in {'owner', 'observed', 'inferred'},
                'invalid tag origin')
        require(tag['confidence'] is None or type(tag['confidence']) in {int, float} and
                0 <= tag['confidence'] <= 1, 'invalid tag confidence')
    validate_provenance(value['provenance_record'])
    if 'curation' in value:
        review = check_review(value['curation'], value['provenance_record']['output']['sha256'])
        require(review['tags'] == value['tags'] and review['summary'] == value['description'],
                'initial classification must agree with curation')
    context = value['provenance_record']['context']
    require(context['area'] is None or context['area'] in value['areas'],
            'catalogue must preserve the observed source area')
    for key in ('project', 'session_reference'):
        require(context[key] is None or context[key] == value[key],
                'catalogue differs from observed provenance: ' + key)
    return value


def make_catalogue(classification, provenance_record):
    """Bind supplied descriptive classification to exact private provenance."""
    require(type(classification) is dict and {'title', 'description', 'tags'} <= set(classification)
            and set(classification) <= {'title', 'description', 'tags', 'areas', 'project',
                                       'session_reference', 'session_purpose', 'curation'},
            'unsupported classification fields')
    validate_provenance(provenance_record)
    context = provenance_record['context']
    areas = classification.get('areas', [])
    require(type(areas) is list, 'areas must be a list')
    areas = list(areas)
    if context['area'] is not None and context['area'] not in areas:
        areas.insert(0, context['area'])
    result = {'format': FORMAT, 'title': classification['title'],
              'description': classification['description'], 'tags': classification['tags'],
              'areas': areas, 'project': classification.get('project', context['project']),
              'session_reference': classification.get('session_reference', context['session_reference']),
              'session_purpose': classification.get('session_purpose'),
              'provenance_record': provenance_record}
    if 'curation' in classification:
        result['curation'] = classification['curation']
    validate_catalogue(result)
    # Return a detached JSON value so later caller edits cannot mutate a prepared record.
    import json
    return json.loads(encoded(result))


def accession_identity(event_id, title, extension):
    """Stable per-result identity; equal bytes need not mean the same artwork."""
    require(type(event_id) is str and 0 < len(event_id) <= 200, 'stable event ID required')
    _text(title, 'title')
    require(type(extension) is str, 'extension must be text')
    extension = extension.casefold()
    if extension and not extension.startswith('.'):
        extension = '.' + extension
    require(not extension or re.fullmatch(r'(?:\.[a-z0-9]+)+', extension),
            'extension must come from the actual supported artifact type')
    budget = 120 - len(extension.encode('utf-8'))
    require(budget >= 1, 'extension leaves no room for a filename')
    title = unicodedata.normalize('NFC', title)
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', title)
    title = re.sub(r'\s+', '-', title).strip(' .-') or 'artifact'
    title = title.encode('utf-8')[:budget].decode('utf-8', 'ignore').strip(' .-') or 'a'
    return {'artifact_id': 'a-' + hashlib.sha256(event_id.encode('utf-8')).hexdigest()[:48],
            'filename': title + extension}


def _row(manifest):
    metadata = manifest['metadata']; cat = metadata.get('catalogue')
    if cat is not None:
        validate_catalogue(cat)
        if 'curation' in cat:
            check_review(cat['curation'], manifest['sha256'], metadata['media_type'])
        validate_provenance(cat['provenance_record'], manifest['sha256'], manifest['size'])
    context = cat['provenance_record']['context'] if cat else {}
    definitions = cat['provenance_record']['definitions'] if cat else None
    return {'artifact_id': manifest['artifact_id'], 'revision': manifest['revision'],
            'sha256': manifest['sha256'], 'size': manifest['size'],
            'filename': manifest['filename'], 'media_type': metadata['media_type'],
            **({'curation': cat['curation']} if cat and 'curation' in cat else {}),
            'title': cat['title'] if cat else manifest['filename'],
            'description': cat['description'] if cat else None,
            'tags': cat['tags'] if cat else [],
            'areas': cat['areas'] if cat else [metadata['source_area']],
            'project': cat['project'] if cat else None,
            'session_reference': cat['session_reference'] if cat else None,
            'session_purpose': cat['session_purpose'] if cat else None,
            'generated_at': context.get('generated_at'),
            'accessioned_at': manifest['created_at'], 'relationships': metadata['relationships'],
            'definitions': None if definitions is None else
                [{k: d[k] for k in ('id', 'role', 'version', 'sha256')} for d in definitions],
            'locations': [manifest['payload']], 'catalogue_locations': [],
            'payload_verification': 'historical receipt; verify current bytes on retrieval'}


def rebuild(records, scope, listing_complete, expected_entries=None, errors=None,
            amendments=None, payload_listing=None, payload_listing_complete=False):
    """Rebuild from downloaded immutable catalogue files and actual observations.

Each envelope is {manifest_file: local_path, observation: provider_metadata}.
Provider listing completeness and observations are caller-supplied evidence, not
authenticated by this local helper. A malformed/missing/conflicting record makes
coverage partial rather than disappearing behind an exact-looking inventory.
"""
    from artifact_store import manifest_check, provider_check
    require(type(scope) is dict and set(scope) == {'provider', 'account_id', 'root'} and
            scope['provider'] == 'dropbox', 'explicit Dropbox collection scope required')
    _text(scope['account_id'], 'account ID'); _path(scope['root'])
    require(type(records) is list and type(listing_complete) is bool, 'records/listing state required')
    require(expected_entries is None or type(expected_entries) is int and expected_entries >= 0,
            'expected entry count must be nonnegative or unknown')
    require(errors is None or type(errors) is list and all(type(x) is str and x for x in errors),
            'errors must describe actual listing/download failures')
    require(amendments is None or type(amendments) is list, 'invalid amendments')
    require(payload_listing is None or type(payload_listing) is list, 'invalid payload listing')
    require(type(payload_listing_complete) is bool, 'invalid payload coverage')
    problems = list(errors or []); rows = {}; conflicts = set(); valid_entries = 0
    for index, envelope in enumerate(records):
        try:
            require(type(envelope) is dict and set(envelope) == {'manifest_file', 'observation'},
                    'manifest envelope requires file and actual provider observation')
            path = safe(envelope['manifest_file']); raw = path.read_bytes()
            manifest = manifest_check(read(path))
            destination = (scope['root'] + '/catalogue/' + manifest['artifact_id'] +
                           '--' + manifest['revision'] + '.json')
            provider_check(envelope['observation'], scope['account_id'], destination, len(raw))
            require(manifest['payload']['account_id'] == scope['account_id'],
                    'payload account differs from collection')
            row = _row(manifest)
            key = (row['artifact_id'], row['revision'])
            if key in conflicts:
                raise ServiceError('previously conflicting artifact revision')
            previous = rows.get(key)
            if previous is not None:
                identity = {k: v for k, v in row.items() if k not in {'locations', 'catalogue_locations'}}
                old_identity = {k: v for k, v in previous.items() if k not in {'locations', 'catalogue_locations'}}
                if identity != old_identity:
                    del rows[key]; conflicts.add(key)
                    raise ServiceError('conflicting catalogue assertions for one artifact revision')
                for location in row['locations']:
                    if location not in previous['locations']:
                        previous['locations'].append(location)
                row = previous
            if envelope['observation'] not in row['catalogue_locations']:
                row['catalogue_locations'].append(envelope['observation'])
            rows[key] = row; valid_entries += 1
        except (ServiceError, OSError, ValueError, TypeError, KeyError) as error:
            problems.append('entry ' + str(index) + ': ' + str(error))
    apply_amendments(rows, amendments or [], scope, problems)
    if expected_entries is not None and expected_entries != len(records) + len(amendments or []):
        problems.append('listing count differs from supplied manifest count')
    coverage = {**scope, 'listing_complete': listing_complete, 'expected_entries': expected_entries,
                'processed_entries': len(records), 'valid_entries': valid_entries,
                'errors': problems, 'complete': listing_complete and not problems,
                'observed_at': now(), 'provider_observations_authenticated': False}
    indexed = {p['id']: p for row in rows.values() for p in row['locations']}
    gaps, listed = [], set()
    for position, item in enumerate(payload_listing or []):
        try:
            require(item['path'].casefold().startswith((scope['root'] + '/artifacts/').casefold()),
                    'payload outside collection')
            require(type(item['size']) is int and item['size'] >= 0, 'invalid listed payload size')
            provider_check(item, scope['account_id'], item['path'], item['size'])
            listed.add(item['id'])
            known = indexed.get(item['id'])
            if known is None or (known['rev'], known['size']) != (item['rev'], item['size']):
                gaps.append(item)
        except (ServiceError, KeyError, TypeError, ValueError) as error:
            problems.append(f'payload listing {position}: {error}')
    coverage['complete'] = listing_complete and not problems
    coverage['unindexed_payloads'] = gaps
    coverage['missing_payload_ids'] = sorted(set(indexed) - listed) if payload_listing_complete else []
    coverage['archive_complete'] = bool(payload_listing is not None and payload_listing_complete and
        coverage['complete'] and not gaps and not coverage['missing_payload_ids'])
    return {'format': 'art-ducko-librarian-projection/1', 'coverage': coverage,
            'rows': [rows[key] for key in sorted(rows)]}


def _tokens(text):
    words = re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold())
    result = set()
    for word in words:
        if word in STOP_WORDS:
            continue
        if len(word) > 4 and word.endswith('ies'):
            word = word[:-3] + 'y'
        elif len(word) > 5 and word.endswith('ing'):
            word = word[:-3]
        elif len(word) > 4 and word.endswith('ed'):
            word = word[:-2]
        elif len(word) > 3 and word.endswith('s'):
            word = word[:-1]
        result.add(word)
    synonyms = {'watercolour': 'watercolor', 'aquarelle': 'watercolor', 'poetry': 'poem',
                'picture': 'image', 'artwork': 'work', 'study': 'study', 'lineart': 'linework'}
    return {synonyms.get(term, term) for term in result}


def _intent(query):
    text = re.sub(r"aren[’']t crappy|not crappy", 'strong', query, flags=re.I)
    checks = {}
    patterns = {
        'clean_anatomy': r'without (?:obvious |visible )?anatom(?:y|ical) (?:problems|errors|issues)',
        'strong': r'\b(?:best|strong|top[- ]rated)\b',
        'portfolio': r'\bportfolio(?:[- ](?:worthy|candidates?))?\b',
        'interesting_failure': r'interesting failures?|technically flawed (?:but|and) interesting(?: works?)?'}
    for condition, pattern in patterns.items():
        if re.search(pattern, text, re.I):
            checks[condition] = True
            text = re.sub(pattern, ' ', text, flags=re.I)
    # Preserve punctuation and exact spellings (including qualified %style X and #logic X).
    marker_pattern = r'(?<![\w])(?:[%#](?:style|logic)\s+[\w.-]+|[%#][\w.-]+(?::[\w.-]+)?)'
    markers = re.findall(marker_pattern, text)
    text = re.sub(marker_pattern, ' ', text)
    subjects = re.findall(r'\bsubject:(?:"([^"]+)"|([\w.-]+))', text, re.I)
    text = re.sub(r'\bsubject:(?:"[^"]+"|[\w.-]+)', ' ', text, flags=re.I)
    excludes = re.findall(r'\b(?:exclude|excluding|without)\s+([\w-]+)', text, re.I)
    text = re.sub(r'\b(?:exclude|excluding|without)\s+[\w-]+', ' ', text, flags=re.I)
    text = re.sub(r'\b(?:tagged|containing|featuring|all|list|display|search|pictures of|the ones)\b',
                  ' ', text, flags=re.I)
    return _tokens(text), _tokens(' '.join(excludes)), checks, markers, [a or b for a,b in subjects]


def _curation_match(review, checks):
    if not checks:
        return True
    if not review or review['inspection'] == 'unavailable':
        return False
    if checks.get('strong') and not (review['quality'] == 'strong' or review.get('tier') in ('S','A','Portfolio')):
        return False
    if checks.get('portfolio') and review.get('tier') != 'Portfolio':
        return False
    if checks.get('interesting_failure') and not (review['issues'] and
            (review['strengths'] or review['significance'].lower() not in ('unknown','low','none'))):
        return False
    if checks.get('clean_anatomy'):
        return review.get('anatomy_status') == 'clear'
    return True


def search(projection, query='', *, area=None, media_type=None, project=None, tags=None, series=None):
    """Match ordinary terms, supported curatorial predicates and sourced metadata."""
    require(type(projection) is dict and stored_format(projection.get('format'), 'librarian-projection/1')
            and type(projection.get('rows')) is list and type(projection.get('coverage')) is dict,
            'invalid catalogue projection')
    require(type(query) is str, 'query must be text')
    for key, value in [('area', area), ('media_type', media_type), ('project', project)]:
        _text(value, key, optional=True)
    require(tags is None or type(tags) is list and all(type(t) is str and t.strip() for t in tags),
            'tag filters must be text')
    terms, excluded, checks, markers, subjects = _intent(query)
    selected = []
    for row in projection['rows']:
        if area is not None and area not in row['areas']:
            continue
        if project is not None and project != row['project']:
            continue
        if media_type is not None and row['media_type'] != media_type and not (
                media_type.endswith('/*') and row['media_type'].startswith(media_type[:-1])):
            continue
        tag_values = {t['value'].casefold() for t in row['tags']}
        if tags is not None and not {t.casefold() for t in tags} <= tag_values:
            continue
        review = row.get('curation') or {}
        if not _curation_match(review, checks):
            continue
        if series is not None and not any(group['id'] == series for group in review.get('sets', [])):
            continue
        exact_markers = {m['value'] for m in review.get('markers', [])}
        names = {s['name'].casefold() for s in review.get('subjects', [])}
        names.update(tag['value'][8:].casefold() for tag in row['tags'] if
                     tag['origin'] == 'owner' and tag['value'].casefold().startswith('subject:'))
        if not {s.casefold() for s in subjects} <= names:
            continue
        if not set(markers) <= exact_markers:
            continue
        fields = [row['title'], row['description'], row['filename'], row['media_type'],
                  row['project'], row['session_reference'], row['session_purpose'],
                  *row['areas'], *tag_values, *[d['id'] for d in row['definitions'] or []]]
        fields.extend(v for values in review.get('facets', {}).values() for v in values)
        fields.extend('subject:' + item['name'] for item in review.get('subjects', []))
        fields.extend(' '.join([item['name'], item['id'], item['relation']]) for item in review.get('sets', []))
        fields.extend(review.get('strengths', []) + review.get('issues', []))
        fields.extend([review.get('quality'), review.get('tier'), review.get('usefulness'),
                       review.get('significance')])
        described = _tokens(' '.join(x for x in fields if x))
        if terms <= described and not excluded & described:
            reasons = [x for x in fields if x and terms & _tokens(x)]
            if checks:
                reasons.extend(review.get('strengths', []) + review.get('issues', []))
                reasons.extend([review['summary'], review.get('tier') or review['quality']])
            reasons.extend(sorted(set(markers)))
            reasons.extend('owner-attributed subject: ' + s for s in subjects)
            selected.append({**row, 'match_evidence': list(dict.fromkeys(reasons))[:8]})
    selected.sort(key=lambda r: (datetime.fromisoformat(r['accessioned_at']).timestamp(),
                                 r['artifact_id'], r['revision']), reverse=True)
    if checks.get('strong') or checks.get('portfolio'):
        tier_order = {'Portfolio': 0, 'S': 1, 'A': 2}
        selected.sort(key=lambda r: tier_order.get((r.get('curation') or {}).get('tier'), 3))
    if series:
        def order(row):
            member = next(s for s in row['curation']['sets'] if s['id'] == series)
            return (member['order'] is None, member['order'] or 0)
        selected.sort(key=order)
    return {'matches': selected, 'matched_revisions': len(selected),
            'coverage': projection['coverage'], 'normalized_terms': sorted(terms),
            'matching': 'normalized metadata, exact markers and explicit curatorial predicates'}


def retrieval(result, operation, all_matches=False):
    require(operation in ('list', 'find', 'show') and type(all_matches) is bool,
            'list, find or show required')
    rows = result['matches']
    complete = result['coverage'].get('archive_complete', False)
    if not rows:
        action = 'no_matches' if complete else 'coverage_incomplete'
    elif operation == 'list':
        action = 'list'
    elif len(rows) > 1 and not (operation == 'show' and all_matches):
        action = 'select'
    elif operation == 'find' and not complete:
        action = 'list'
    else:
        action = 'save_and_display'
    return {**result, 'action': action, 'delivery_completed': False}


def inventory(projection, query='', **filters):
    result = search(projection, query, **filters); rows = result['matches']
    generated = [r['generated_at'] for r in rows if r['generated_at'] is not None]
    accessioned = [r['accessioned_at'] for r in rows]
    latest = lambda values: max(values, key=lambda x: datetime.fromisoformat(x).timestamp()) if values else None
    return {'logical_artifacts': len({r['artifact_id'] for r in rows}),
            'content_revisions': len(rows),
            'physical_copies': len({(p['account_id'], p['id']) for r in rows for p in r['locations']}),
            'latest_known_generated_at': latest(generated),
            'generation_time_unknown_revisions': len(rows) - len(generated),
            'latest_accessioned_at': latest(accessioned), 'coverage': result['coverage'],
            'count_scope': 'indexed matches only; complete collection totals require complete coverage'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    plan = commands.add_parser('bootstrap'); plan.add_argument('account_id'); plan.add_argument('authorization')
    plan.add_argument('--root', default=DEFAULT_ROOT)
    plan.add_argument('--app', help='canonical ID of the calling app')
    prepare = commands.add_parser('prepare'); prepare.add_argument('request', type=Path)
    for name in ('state', 'config', 'policy', 'services'):
        prepare.add_argument('--' + name, type=Path, required=True)
    prepare.add_argument('--registry', type=Path,
                         default=Path(__file__).parent / 'config/services.json')
    build = commands.add_parser('rebuild'); build.add_argument('request', type=Path)
    for action in ('search', 'inventory', 'list', 'find', 'show'):
        command = commands.add_parser(action); command.add_argument('projection', type=Path)
        command.add_argument('query', nargs='?', default=''); command.add_argument('--area')
        command.add_argument('--media-type'); command.add_argument('--project'); command.add_argument('--series')
        if action == 'show':
            command.add_argument('--all-matches', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.action == 'bootstrap':
            result = bootstrap(args.account_id, args.authorization, args.root, app=args.app)
        elif args.action == 'prepare':
            services = Services(args.services, args.registry)
            if not services.list('librarian')['services'][0]['enabled']:
                result = {'status': 'disabled', 'action': 'none'}
            else:
                from artifact_store import ArtifactStore
                result = prepare_result(read(args.request),
                    ArtifactStore(args.state, args.config, services), read(args.policy))
        elif args.action == 'rebuild':
            request = read(args.request)
            result = rebuild(**request)
        else:
            result = (inventory if args.action == 'inventory' else search)(read(args.projection), args.query,
                area=args.area, media_type=args.media_type, project=args.project, series=args.series)
            if args.action in ('list', 'find', 'show'):
                result = retrieval(result, args.action, getattr(args, 'all_matches', False))
        print(encoded(result).decode('utf-8'))
        return 0
    except (ServiceError, OSError, ValueError, TypeError, KeyError) as error:
        print('Librarian catalogue: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
