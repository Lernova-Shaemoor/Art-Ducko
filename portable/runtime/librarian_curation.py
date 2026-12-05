"""Private artifact curation, amendment and bulk selection helpers. No provider I/O."""
import argparse
import ast
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile
from xml.etree import ElementTree
import sys

from service_controls import ServiceError, digest, encoded, read, require, safe

TIERS = {'Portfolio', 'S', 'A', 'B', 'C', 'Review'}
QUALITY = {'strong', 'sound', 'mixed', 'weak', 'unassessed'}
NEGATIVE_TAG = re.compile(r'^(?:not\b|no\b|without\b|non[- ]?(?:sexual|erotic)\b)', re.I)
MARKER = re.compile(r'(?<!\w)[%#][A-Za-z][\w.-]*(?::[\w.-]+)?')
FACETS = {'subject', 'purpose', 'findings', 'completeness', 'language', 'dependencies',
          'maintainability', 'pose', 'anatomy', 'composition', 'palette', 'appearance',
          'technique', 'linework', 'mood', 'features', 'embedded_content', 'content_kind'}


def label(value):
    return type(value) is str and bool(value.strip())


def words(values):
    return type(values) is list and all(label(v) for v in values)


def check_review(review, revision, media_type=None):
    required = {'sha256', 'inspection', 'summary', 'facets', 'tags', 'quality', 'strengths',
                'issues', 'significance', 'usefulness', 'confidence'}
    require(type(review) is dict and required <= review.keys() <= required |
            {'tier', 'subjects', 'sets', 'markers', 'anatomy_status'}, 'invalid curation fields')
    require(re.fullmatch('[a-f0-9]{64}', revision) and review['sha256'] == revision,
            'curation belongs to different artifact bytes')
    require(review['inspection'] in ('read', 'viewed', 'partial', 'unavailable') and
            label(review['summary']) and review['quality'] in QUALITY and
            review.get('tier') in TIERS | {None}, 'invalid inspection, summary or quality')
    if media_type is not None and not media_type.startswith('image/'):
        require(review.get('tier') is None and not review.get('anatomy_status'),
                'use document/code/data criteria for non-image artifacts')
    for name in ('significance', 'usefulness', 'confidence'):
        require(label(review[name]), 'state assessment or uncertainty for ' + name)
    for name in ('strengths', 'issues'):
        require(words(review[name]), 'supply concrete notes for ' + name)
    require(type(review['facets']) is dict and set(review['facets']) <= FACETS and
            all(words(v) and v for v in review['facets'].values()), 'invalid content facets')
    require(review.get('anatomy_status') in (None, 'clear', 'concern', 'uncertain'),
            'anatomy status must be an explicit visual assessment')
    for name in ('tags', 'subjects', 'sets', 'markers'):
        require(type(review.get(name, [])) is list and all(type(x) is dict for x in review.get(name, [])),
                'expected object list for ' + name)
    for tag in review['tags']:
        require(type(tag) is dict and set(tag) == {'value', 'origin', 'confidence', 'evidence'} and
                label(tag['value']) and not NEGATIVE_TAG.match(tag['value'].strip()) and
                tag['origin'] in ('observed', 'inferred', 'owner') and label(tag['evidence']) and
                (tag['confidence'] is None or type(tag['confidence']) in (int, float)
                 and 0 <= tag['confidence'] <= 1), 'use affirmative evidence-based tags')
        require(not tag['value'].casefold().startswith('subject:') or tag['origin'] == 'owner',
                'named identity requires owner attribution')
    for subject in review.get('subjects', []):
        require(set(subject) == {'name', 'source'} and all(label(v) for v in subject.values()),
                'named subject requires a name and the owner attribution source')
    for marker in review.get('markers', []):
        require(set(marker) == {'value', 'source', 'origin'} and label(marker['value']) and
                label(marker['source']) and marker['origin'] in ('embedded', 'attached'),
                'marker requires exact observed spelling and source')
    for membership in review.get('sets', []):
        require(set(membership) == {'id', 'name', 'relation', 'origin', 'order'} and
                all(label(membership[k]) for k in ('id', 'name', 'relation')) and
                membership['origin'] in ('owner', 'observed', 'inferred') and
                (membership['order'] is None or type(membership['order']) is int
                 and membership['order'] >= 0), 'invalid set membership')
    if review['inspection'] == 'unavailable':
        require(review['quality'] == 'unassessed' and not review['facets'] and
                not review['strengths'] and review.get('tier') in (None, 'Review')
                and not review.get('anatomy_status') and
                all(t['origin'] == 'owner' for t in review['tags']),
                'unread content needs a limitation, not invented observations')
    return review


def document_text(path, media_type):
    if media_type == 'application/pdf':
        # A bounded excerpt gives the host a starting point; scanned PDFs need page rendering.
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'pages.txt'
            subprocess.run(['pdftotext', '-f', '1', '-l', '6', str(path.resolve()), str(output)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, check=True)
            with output.open('r', encoding='utf-8') as source:
                return source.read(6000), 'text extraction from first six PDF pages; layout and images require rendering'
    with ZipFile(path) as package:
        entry = package.getinfo('word/document.xml')
        require(entry.file_size <= 8_000_000, 'document XML exceeds bounded reader')
        doc = ElementTree.fromstring(package.read(entry))
        paragraphs = [''.join(n.text or '' for n in p.iter() if n.tag.endswith('}t'))
                      for p in doc.iter() if p.tag.endswith('}p')]
        return '\n'.join(paragraphs)[:6000], 'DOCX body excerpt; headers, artwork and layout require document inspection'


def inspect_file(path, media_type):
    """Read bounded content for the curator. Excerpts are private working input only."""
    path = safe(path)
    with path.open('rb') as source:
        checksum = hashlib.file_digest(source, 'sha256').hexdigest()
    result = {'sha256': checksum, 'size': path.stat().st_size, 'media_type': media_type}
    if media_type.startswith('image/'):
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as im:
                require(im.width * im.height <= 50_000_000, 'image exceeds bounded decoder')
                im = ImageOps.exif_transpose(im)
                im.load()
                small = im.convert('L').resize((9, 8)).tobytes()
                bits = ''.join('1' if small[y * 9 + x] > small[y * 9 + x + 1] else '0'
                               for y in range(8) for x in range(8))
                return {**result, 'method': 'decoded pixels', 'width': im.width, 'height': im.height,
                        'dhash': format(int(bits, 2), '016x'),
                        'limitation': 'View the image for subject, medium appearance and artistic assessment.'}
        except (ImportError, OSError, ValueError) as error:
            return {**result, 'method': 'unavailable', 'limitation': str(error)}
    if media_type in ('application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'):
        try:
            excerpt, limitation = document_text(path, media_type)
            return {**result, 'method': 'read excerpt' if excerpt.strip() else 'host reader required',
                    'excerpt': excerpt, 'limitation': limitation, 'partial': True,
                    'markers': sorted(set(MARKER.findall(excerpt)))}
        except (OSError, KeyError, ValueError, BadZipFile, ElementTree.ParseError, subprocess.SubprocessError) as error:
            return {**result, 'method': 'host reader required', 'limitation': str(error)}
    if not (media_type.startswith('text/') or media_type in ('application/json', 'application/xml',
            'application/javascript', 'application/x-python-code') or path.suffix.lower() in
            ('.py', '.md', '.csv', '.js', '.ts', '.yaml', '.yml', '.toml', '.rs', '.sql')):
        return {**result, 'method': 'host reader required',
                'limitation': 'Open actual pages, sheets, slides or media with a compatible host reader.'}
    with path.open('rb') as f:
        raw = f.read(65537)
    partial = len(raw) > 65536
    try:
        import codecs
        content = codecs.getincrementaldecoder('utf-8-sig')().decode(raw[:65536], final=not partial)
        if '\x00' in content:
            raise ValueError('binary data in text input')
    except (UnicodeError, ValueError) as error:
        return {**result, 'method': 'unavailable', 'limitation': str(error)}
    result.update(method='read text', partial=partial, excerpt=content[:6000],
                  markers=sorted(set(MARKER.findall(content))))
    if not partial and (media_type == 'application/json' or path.suffix.lower() == '.json'):
        try:
            parsed = json.loads(content)
            result['structure'] = {'type': type(parsed).__name__,
                                   'keys': list(parsed)[:40] if isinstance(parsed, dict) else None}
        except ValueError as error:
            result['parse_problem'] = str(error)
    if not partial and path.suffix.lower() == '.py':
        try:
            tree = ast.parse(content)
            result['module_description'] = ast.get_docstring(tree)
            result['imports'] = sorted({name for node in ast.walk(tree)
                                        for name in ([a.name for a in node.names] if isinstance(node, ast.Import)
                                                     else [node.module or '.'] if isinstance(node, ast.ImportFrom)
                                                     else [])})
        except SyntaxError as error:
            result['parse_problem'] = str(error)
    return result


def amendment(row, changes):
    """Apply only named field changes to the effective review; store a complete snapshot."""
    require(type(changes) is dict and changes, 'supply the curation fields to update')
    initial = {'sha256': row['revision'], 'summary': row.get('description'), 'tags': row.get('tags', [])}
    review = {**initial, **row.get('curation', {}), **changes}
    require(re.fullmatch('[a-z0-9][a-z0-9._-]{0,63}', row['artifact_id']), 'invalid artifact ID')
    check_review(review, row['revision'], row.get('media_type'))
    previous = row.get('annotation_head')
    number = row.get('annotation_number', 0) + 1
    return {'format': 'art-ducko-curation-amendment/1', 'artifact_id': row['artifact_id'],
            'revision': row['revision'], 'number': number, 'parent': previous, 'review': review}


def amendment_name(record):
    return '{}--{}--curation-{}.json'.format(record['artifact_id'], record['revision'], record['number'])


def apply_amendments(rows, envelopes, scope, problems):
    from artifact_store import provider_check
    groups = defaultdict(dict)
    for index, envelope in enumerate(envelopes):
        try:
            path = safe(envelope['manifest_file'])
            record = read(path)
            key = (record['artifact_id'], record['revision'])
            number = record['number']
            require(key in rows and type(number) is int and number > 0, 'missing target or invalid number')
            provider_check(envelope['observation'], scope['account_id'],
                           scope['root'] + '/catalogue/' + amendment_name(record), path.stat().st_size)
            check_review(record['review'], record['revision'])
            versions = groups[key].setdefault(number, {})
            versions[digest(record)] = record
        except (ServiceError, KeyError, OSError, ValueError, TypeError) as error:
            problems.append(f'amendment {index}: {error}')
    for key, versions in groups.items():
        row = rows[key]
        for number in sorted(versions):
            try:
                unique = versions[number]
                require(len(unique) == 1, 'competing annotation revisions')
                head, record = next(iter(unique.items()))
                require(record == amendment(row, record['review']), 'stale, skipped or invalid annotation revision')
                row.setdefault('accession_description', row['description'])
                row.setdefault('accession_tags', row['tags'])
                row.update(curation=record['review'], annotation_head=head, annotation_number=number,
                           tags=record['review']['tags'], description=record['review']['summary'])
            except (ServiceError, ValueError, TypeError) as error:
                problems.append(f'amendment {key[0]} #{number}: {error}')
                break


def pending(path, scope, inventory):
    require(label(scope), 'explicit source collection required')
    known = {}
    if safe(path).exists():
        with closing(sqlite3.connect(safe(path))) as db:
            known = dict(db.execute('SELECT ref,version FROM candidates WHERE scope=?', (scope,)))
    rows = []
    for entry in inventory:
        require(label(entry['ref']) and label(entry['version']), 'source identity and revision required')
        if known.get(entry['ref']) != entry['version']:
            rows.append(entry)
    return {'pending': rows, 'inspected_versions': len(inventory) - len(rows)}


def bulk_checkpoint(path, scope, candidates):
    """One short, atomic checkpoint per inspected source; unchanged provider revisions skip."""
    require(label(scope), 'explicit source collection required')
    with closing(sqlite3.connect(safe(path))) as db:
        db.execute('CREATE TABLE IF NOT EXISTS candidates (scope TEXT, ref TEXT, version TEXT, '
                   'facts TEXT, priority INTEGER, review TEXT, PRIMARY KEY(scope,ref))')
        saved, reused = [], []
        for candidate in candidates:
            ref, version = candidate['ref'], candidate['version']
            require(label(ref) and label(version), 'stable source identity/revision required')
            current = db.execute('SELECT version FROM candidates WHERE scope=? AND ref=?',
                                 (scope, ref)).fetchone()
            if current == (version,) and not candidate.get('reassess'):
                reused.append(ref)
                continue
            facts = inspect_file(candidate['path'], candidate['media_type'])
            review = check_review(candidate['review'], facts['sha256'], candidate['media_type'])
            priority = candidate['priority']
            require(type(priority) is int and 0 <= priority <= 100, 'owner-goal priority must be 0–100')
            cost = candidate.get('destination_bytes', facts['size'])
            require(type(cost) is int and cost >= facts['size'], 'destination cost must include the payload')
            facts['destination_bytes'] = cost
            facts.pop('excerpt', None)
            with db:
                db.execute('BEGIN IMMEDIATE')
                # A slower inspector must not replace a version changed concurrently.
                observed = db.execute('SELECT version FROM candidates WHERE scope=? AND ref=?',
                                      (scope, ref)).fetchone()
                require(observed == current, 'source checkpoint changed during inspection; refresh')
                db.execute('INSERT OR REPLACE INTO candidates VALUES(?,?,?,?,?,?)',
                           (scope, ref, version, encoded(facts).decode(), priority, encoded(review).decode()))
            saved.append(ref)
        return {'saved': saved, 'reused': reused}


def rank_batch(path, scope, budget, used=0):
    require(type(budget) is int and type(used) is int and budget >= used >= 0,
            'destination budget and occupied bytes required')
    with closing(sqlite3.connect(safe(path))) as db:
        rows = db.execute('SELECT ref,version,facts,priority,review FROM candidates WHERE scope=? '
                          'ORDER BY priority DESC, ref', (scope,))
        available = budget - used
        seen, bands, hashes, results = {}, defaultdict(list), {}, []
        for ref, version, raw, priority, annotation in rows:
            facts = json.loads(raw)
            review = json.loads(annotation)
            checksum = facts['sha256']
            exact = seen.get(checksum)
            near = None
            if 'dhash' in facts and exact is None:
                fingerprint = int(facts['dhash'], 16)
                # Five disjoint bands give a candidate for every distance <=4.
                keys = [(i, (fingerprint >> (13*i)) & 8191) for i in range(5)]
                for key in keys:
                    near = next((other for other in bands[key] if
                                 (hashes[other] ^ fingerprint).bit_count() <= 4), None)
                    if near is not None:
                        break
                hashes[ref] = fingerprint
                for key in keys:
                    bands[key].append(ref)
            seen.setdefault(checksum, ref)
            reason = ('exact duplicate' if exact else 'review near duplicate' if near else
                      'review incomplete' if review['inspection'] == 'unavailable' or not priority else
                      'over budget' if facts['destination_bytes'] > available else 'candidate')
            if reason == 'candidate':
                available -= facts['destination_bytes']
            results.append({'ref': ref, 'version': version, 'sha256': checksum, 'bytes': facts['size'],
                            'priority': priority, 'tier': review.get('tier'), 'decision': reason,
                            'related': exact or near})
        return {'plan': results, 'remaining_bytes': available, 'scope': scope,
                'budget_bytes': budget, 'occupied_bytes': used, 'writes_to_collection': 0}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='operation', required=True)
    inspect = sub.add_parser('inspect')
    inspect.add_argument('file')
    inspect.add_argument('media_type')
    amend = sub.add_parser('amend')
    amend.add_argument('row')
    amend.add_argument('review')
    for op in ('checkpoint', 'pending'):
        stock = sub.add_parser(op)
        stock.add_argument('state')
        stock.add_argument('scope')
        stock.add_argument('batch')
    rank = sub.add_parser('rank')
    rank.add_argument('state')
    rank.add_argument('scope')
    rank.add_argument('budget', type=int)
    rank.add_argument('--used', type=int, default=0)
    args = cli.parse_args(argv)
    try:
        if args.operation == 'inspect':
            result = inspect_file(args.file, args.media_type)
        elif args.operation == 'amend':
            record = amendment(read(args.row), read(args.review))
            result = {'record': record, 'filename': amendment_name(record)}
        elif args.operation == 'pending':
            result = pending(args.state, args.scope, read(args.batch))
        elif args.operation == 'checkpoint':
            result = bulk_checkpoint(args.state, args.scope, read(args.batch))
        else:
            result = rank_batch(args.state, args.scope, args.budget, args.used)
        print(encoded(result).decode())
        return 0
    except (KeyError, ValueError, TypeError, OSError, sqlite3.Error) as error:
        print('Librarian curation: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
