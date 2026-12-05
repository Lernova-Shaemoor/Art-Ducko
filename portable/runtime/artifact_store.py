"""Prepare and verify immutable Dropbox holdings through the host's existing plugin.

No network calls, credentials, background worker or provider revision invention.
Tool observations are supplied by the assistant; this verifies their consistency
with downloaded bytes, not their origin. State and staged files are private data.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import uuid

from service_controls import stored_format, Services, ServiceError, digest, encoded, now, read, safe


def require(condition, message):
    if not condition:
        raise ServiceError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def path_check(value):
    require(type(value) is str and value == unicodedata.normalize('NFC', value),
            'Dropbox path must be NFC text')
    tail = re.sub(r'^ns:[0-9]+/', '', value)
    require(tail.startswith('/') and tail != '/' and not tail.endswith('/') and
            '\\' not in tail and all(p and p not in {'.', '..'} and p == p.strip()
                                     for p in tail[1:].split('/')),
            'exact non-root Dropbox path required')
    require(not any(ord(c) < 32 for c in value), 'invalid Dropbox path')
    return value


def metadata_check(value):
    required = {'media_type', 'provenance', 'source_area', 'audience', 'relationships'}
    require(type(value) is dict and required <= set(value) <= required | {'catalogue'},
        'artifact metadata requires media_type, provenance, source_area, audience, relationships')
    for field in ('media_type', 'provenance', 'source_area', 'audience'):
        require(type(value[field]) is str and bool(value[field].strip()),
                'nonempty artifact metadata required: ' + field)
    require(type(value['relationships']) is list, 'relationships must be a list')
    for item in value['relationships']:
        require(type(item) is dict and set(item) == {'relation', 'artifact_id', 'revision'} and
                all(type(v) is str and v.strip() for v in item.values()),
                'relationship requires relation, artifact_id and revision')
    if 'catalogue' in value:
        # Enhanced accession resolves the complete stewardship resource closure.
        from librarian_catalogue import validate_catalogue
        validate_catalogue(value['catalogue'])
    return value


def artifact_id_check(value):
    require(type(value) is str and re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}', value),
            'artifact ID must be a stable lowercase safe identifier')


def filename_check(value):
    require(type(value) is str and value == unicodedata.normalize('NFC', value) and
            len(value.encode('utf-8')) <= 120 and value not in {'', '.', '..'} and
            value == value.strip(' .') and not any(c in value for c in '\\/:*?"<>|') and
            not any(ord(c) < 32 for c in value), 'source filename is not a safe Dropbox filename')


def provider_check(value, account, destination, size):
    require(type(value) is dict and set(value) == {'account_id', 'id', 'rev', 'path', 'size'},
            'provider observation requires account_id, id, rev, path and size')
    require(type(account) is str and account.strip() and value['account_id'] == account,
            'connected account differs from configured account')
    require(type(value['id']) is str and re.fullmatch(r'id:[A-Za-z0-9_-]+', value['id']),
            'actual Dropbox file ID required')
    require(type(value['rev']) is str and value['rev'].strip(), 'actual Dropbox revision required')
    require(path_check(value['path']).casefold() == path_check(destination).casefold(),
            'provider path differs from planned destination')
    require(type(value['size']) is int and value['size'] == size,
            'provider byte size differs from selected bytes')
    return value


def manifest_check(manifest):
    require(type(manifest) is dict and set(manifest) == {
        'format', 'artifact_id', 'revision', 'sha256', 'size', 'filename',
        'created_at', 'metadata', 'provider', 'payload'}, 'invalid artifact manifest')
    require(stored_format(manifest['format'], 'artifact-manifest/1') and manifest['provider'] == 'dropbox',
            'unsupported artifact manifest')
    artifact_id_check(manifest['artifact_id'])
    filename_check(manifest['filename'])
    require(type(manifest['created_at']) is str, 'invalid manifest timestamp')
    try:
        timestamp = datetime.fromisoformat(manifest['created_at'])
    except ValueError as error:
        raise ServiceError('invalid manifest timestamp') from error
    require(timestamp.tzinfo is not None, 'manifest timestamp requires timezone')
    require(manifest['revision'] == manifest['sha256'] and type(manifest['sha256']) is str and
            re.fullmatch(r'[0-9a-f]{64}', manifest['sha256']), 'invalid artifact revision')
    metadata_check(manifest['metadata'])
    if 'catalogue' in manifest['metadata']:
        from artifact_provenance import validate
        validate(manifest['metadata']['catalogue']['provenance_record'],
                 manifest['sha256'], manifest['size'])
    expected = manifest['payload']
    require(type(manifest['size']) is int and manifest['size'] >= 0 and
            type(expected) is dict and set(expected) == {'account_id', 'id', 'rev', 'path', 'size'},
            'invalid manifest provider observation')
    provider_check(expected, expected['account_id'], expected['path'], manifest['size'])
    return manifest


class ArtifactStore:
    def __init__(self, directory, config, services=None):
        self.root = safe(directory)
        self.config = read(config)
        require(type(self.config) is dict and set(self.config) == {
            'format', 'provider', 'account_id', 'root'}, 'invalid artifact store configuration')
        require(stored_format(self.config['format'], 'artifact-store/1') and
                self.config['provider'] == 'dropbox', 'unsupported artifact provider')
        require(type(self.config['account_id']) is str and self.config['account_id'].strip(),
                'observed connected account ID required')
        path_check(self.config['root'])
        self.config_hash = digest(self.config)
        self.services = services

    def _load(self):
        state = read(self.root / 'state.json')
        require(type(state) is dict and stored_format(state.get('format'), 'artifact-transactions/1') and
                state.get('config_sha256') == self.config_hash and
                type(state.get('transactions')) is dict,
                'incompatible artifact state; do not reset or adopt silently')
        for key, item in state['transactions'].items():
            require(type(item) is dict and type(item.get('event_id')) is str and
                    key == digest(item['event_id']) and item.get('status') in {
                        'payload_pending', 'catalogue_pending', 'completed'},
                    'invalid artifact transaction state')
        return state

    @contextmanager
    def _transaction(self):
        if not self.root.exists():
            self.root.mkdir(parents=False)
            with (self.root / 'state.json').open('xb') as stream:
                stream.write(encoded({'format': 'art-ducko-artifact-transactions/1',
                                      'config_sha256': self.config_hash, 'transactions': {}}))
        lock = self.root / '.write-lock'
        try:
            lock.mkdir()
        except OSError as error:
            raise ServiceError('artifact state busy or interrupted; inspect before recovery') from error
        try:
            state = self._load()
            before = encoded(state)
            yield state
            raw = encoded(state)
            if raw != before:
                pending = self.root / ('.pending-' + str(uuid.uuid4()))
                try:
                    with pending.open('xb') as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(pending, safe(self.root / 'state.json'))
                finally:
                    if pending.exists():
                        pending.unlink()
        finally:
            lock.rmdir()

    def _entry(self, state, event_id):
        require(type(event_id) is str and 0 < len(event_id) <= 200, 'stable event ID required')
        entry = state['transactions'].get(digest(event_id))
        require(entry is not None and entry.get('event_id') == event_id, 'unknown artifact transaction')
        return entry

    def status(self, event_id=None):
        state = self._load()
        return self._entry(state, event_id) if event_id else state['transactions']

    def prepare(self, source, event_id, artifact_id, metadata, automatic=True, filename=None):
        require(type(automatic) is bool, 'automatic must be boolean')
        if automatic:
            require(self.services is not None, 'automatic accession requires the shared service gate')
            if not self.services.list('librarian')['services'][0]['enabled']:
                return {'status': 'disabled', 'action': 'none', 'replayed': False}
        require(type(event_id) is str and 0 < len(event_id) <= 200, 'stable event ID required')
        artifact_id_check(artifact_id)
        metadata_check(metadata)
        source = safe(source)
        name = source.name if filename is None else filename
        filename_check(name)
        raw = source.read_bytes()
        content_hash = sha(raw)
        if 'catalogue' in metadata:
            from artifact_provenance import validate
            validate(metadata['catalogue']['provenance_record'], content_hash, len(raw))
        fingerprint = digest([artifact_id, content_hash, name, metadata, automatic, self.config_hash])
        service_session = None
        if automatic:
            service_session = self.services.list()['session_id']
            gate = self.services.begin('librarian', event_id, 'artifact-result',
                                       metadata['source_area'], fingerprint)
            if gate['status'] == 'disabled':
                return {'status': 'disabled', 'action': 'none', 'replayed': False}
            require(gate['status'] in {'pending', 'completed'},
                    'shared execution is terminal; reconcile before starting another event')
        with self._transaction() as state:
            key = digest(event_id)
            old = state['transactions'].get(key)
            if automatic and gate['status'] == 'completed':
                require(old is not None and old['status'] == 'completed',
                        'completed shared execution lacks matching artifact completion')
            if old:
                require(old['fingerprint'] == fingerprint, 'event identity conflict; do not overwrite')
                require(old['service_session'] == service_session, 'transaction belongs to another service session')
                if automatic and old['status'] == 'completed':
                    self.services.finish('librarian', event_id, 'completed',
                                         reference=old['provider_catalogue']['id'])
                return {**old, 'replayed': True, 'action': 'none' if old['status'] == 'completed' else 'reconcile'}
            if automatic and gate['replayed']:
                raise ServiceError('service receipt exists without transaction; reconcile missing state before retry')
            duplicate = next((item for item in state['transactions'].values()
                              if (item['artifact_id'], item['revision']) == (artifact_id, content_hash)), None)
            if duplicate:
                require(duplicate['filename'] == name and duplicate['metadata'] == metadata,
                        'artifact revision metadata conflict; use a distinct artifact identity')
                entry = json.loads(json.dumps(duplicate))
                entry.update(event_id=event_id, fingerprint=fingerprint, automatic=automatic,
                             service_session=service_session)
                state['transactions'][key] = entry
            else:
                stage = self.root / key
                stage.mkdir()
                (stage / 'payload').mkdir()
                staged_source = stage / 'payload' / name
                with staged_source.open('xb') as stream:
                    stream.write(raw)
                prefix = artifact_id + '--' + content_hash
                entry = {'event_id': event_id, 'artifact_id': artifact_id,
                         'revision': content_hash, 'sha256': content_hash, 'size': len(raw),
                         'filename': name, 'metadata': metadata, 'fingerprint': fingerprint,
                         'automatic': automatic, 'service_session': service_session,
                         'status': 'payload_pending', 'created_at': now(),
                         'payload_path': self.config['root'] + '/artifacts/' + prefix + '--' + name,
                         'catalogue_path': self.config['root'] + '/catalogue/' + prefix + '.json',
                         'staged_payload': str(staged_source), 'staged_manifest': str(stage / 'manifest.json'),
                         'provider_payload': None, 'provider_catalogue': None}
                state['transactions'][key] = entry
        # Commit the local receipt before finalizing the shared service receipt.
        if automatic and entry['status'] == 'completed':
            self.services.finish('librarian', event_id, 'completed',
                                 reference=entry['provider_catalogue']['id'])
        return {**entry, 'replayed': duplicate is not None,
                'action': ('none' if entry['status'] == 'completed' else 'reconcile')
                if duplicate else 'upload_payload'}

    def _session(self, entry):
        if entry['automatic']:
            require(self.services is not None, 'original shared service session required for reconciliation')
            # Read the original gate even while disabled; begin() deliberately hides
            # execution receipts when off and must not reopen accepted work here.
            state = self.services._state()
            require(state['session_id'] == entry['service_session'],
                    'original shared service session required for reconciliation')
            gate = state['executions'].get(digest(['librarian', entry['event_id']]))
            require(gate is not None and gate['fingerprint'] == entry['fingerprint'] and
                    gate['event'] == 'artifact-result' and gate['area'] == entry['metadata']['source_area'],
                    'original shared execution receipt required')
            require(gate['status'] in {'pending', 'completed'},
                    'shared execution is terminal; reconcile before starting another event')
            if gate['status'] == 'completed':
                require(entry['status'] == 'completed' and entry['provider_catalogue'] is not None and
                        gate['reference'] == entry['provider_catalogue']['id'],
                        'completed shared execution lacks matching artifact completion')

    def _manifest(self, entry):
        return {'format': 'art-ducko-artifact-manifest/1',
                'artifact_id': entry['artifact_id'], 'revision': entry['revision'],
                'sha256': entry['sha256'], 'size': entry['size'], 'filename': entry['filename'],
                'created_at': entry['created_at'], 'metadata': entry['metadata'],
                'provider': 'dropbox', 'payload': entry['provider_payload']}

    def verify_payload(self, event_id, downloaded, provider):
        with self._transaction() as state:
            entry = self._entry(state, event_id)
            self._session(entry)
            raw = safe(downloaded).read_bytes()
            require(sha(raw) == entry['sha256'] and len(raw) == entry['size'],
                    'downloaded payload differs from selected bytes')
            provider_check(provider, self.config['account_id'], entry['payload_path'], entry['size'])
            if entry['provider_payload'] is not None:
                require(entry['provider_payload'] == provider, 'payload provider revision conflict')
            else:
                entry['provider_payload'] = provider
                entry['status'] = 'catalogue_pending'
            target = safe(entry['staged_manifest'])
            expected = encoded(self._manifest(entry))
            replayed = target.exists()
            if replayed:
                require(target.read_bytes() == expected, 'staged manifest conflict')
            else:
                with target.open('xb') as stream:
                    stream.write(expected)
        return {**entry, 'action': 'none' if entry['status'] == 'completed' else
                ('reconcile_catalogue' if replayed else 'upload_catalogue'),
                'artifact_verified': True, 'catalogue_verified': entry['status'] == 'completed'}

    def complete(self, event_id, downloaded_manifest, provider):
        with self._transaction() as state:
            entry = self._entry(state, event_id)
            self._session(entry)
            require(entry['provider_payload'] is not None, 'payload must be verified before catalogue')
            expected = encoded(self._manifest(entry))
            require(safe(entry['staged_manifest']).read_bytes() == expected, 'staged manifest conflict')
            require(safe(downloaded_manifest).read_bytes() == expected,
                    'downloaded catalogue differs from prepared manifest')
            provider_check(provider, self.config['account_id'], entry['catalogue_path'], len(expected))
            if entry['provider_catalogue'] is not None:
                require(entry['provider_catalogue'] == provider, 'catalogue provider revision conflict')
            entry['provider_catalogue'] = provider
            entry['status'] = 'completed'
        # A crash here leaves completed local evidence and a pending service receipt.
        # Repeating complete reconciles it, including when the service is now off.
        if entry['automatic']:
            self.services.finish('librarian', event_id, 'completed', reference=provider['id'])
        return {**entry, 'action': 'none', 'artifact_verified': True, 'catalogue_verified': True}

    def adopt_existing(self, event_id, downloaded_payload, payload_provider,
                       downloaded_manifest, catalogue_provider):
        """Reconcile existing custody from both downloaded objects, including in a fresh session."""
        with self._transaction() as state:
            entry = self._entry(state, event_id)
            self._session(entry)
            raw = safe(downloaded_payload).read_bytes()
            require(sha(raw) == entry['sha256'] and len(raw) == entry['size'] and
                    safe(entry['staged_payload']).read_bytes() == raw,
                    'existing payload differs from selected bytes')
            provider_check(payload_provider, self.config['account_id'], entry['payload_path'], entry['size'])
            manifest = manifest_check(read(downloaded_manifest))
            candidate = {**entry, 'created_at': manifest['created_at'], 'provider_payload': payload_provider}
            expected = encoded(self._manifest(candidate))
            require(safe(downloaded_manifest).read_bytes() == expected,
                    'existing catalogue conflicts with prepared artifact identity or metadata')
            provider_check(catalogue_provider, self.config['account_id'], entry['catalogue_path'], len(expected))
            for field, observation in [('provider_payload', payload_provider),
                                       ('provider_catalogue', catalogue_provider)]:
                require(entry[field] is None or entry[field] == observation, 'existing provider revision conflict')
            if entry['status'] == 'completed':
                require(entry['created_at'] == manifest['created_at'], 'completed manifest timestamp conflict')
            # Keep any provisional manifest separate. Only the original timestamp
            # is adopted from the existing manifest; all other fields came from the
            # prepared request and fresh provider observations checked above.
            target = safe(Path(entry['staged_manifest']).parent / 'adopted-manifest.json')
            if target.exists():
                require(target.read_bytes() == expected, 'adopted manifest conflict')
            else:
                with target.open('xb') as stream:
                    stream.write(expected)
            entry.update(created_at=manifest['created_at'], provider_payload=payload_provider,
                         provider_catalogue=catalogue_provider, staged_manifest=str(target), status='completed')
        if entry['automatic']:
            self.services.finish('librarian', event_id, 'completed', reference=catalogue_provider['id'])
        return {**entry, 'action': 'none', 'artifact_verified': True,
                'catalogue_verified': True, 'adopted_existing': True}


def verify_retrieval(manifest_file, downloaded, provider):
    """Read-only exact-revision check; works with automatic accession disabled."""
    manifest = manifest_check(read(manifest_file))
    expected = manifest['payload']
    # Location is mutable; resolve the stable file ID and keep the original path
    # as historical evidence. Identity/revision/content verification is unchanged.
    provider_check(provider, expected['account_id'], provider.get('path'), manifest['size'])
    require(all(provider[key] == expected[key] for key in ('account_id', 'id', 'rev', 'size')),
            'requested provider revision changed; recover exact revision explicitly')
    raw = safe(downloaded).read_bytes()
    require(len(raw) == manifest['size'] and sha(raw) == manifest['sha256'],
            'retrieved bytes do not match exact artifact revision')
    return {'artifact_id': manifest['artifact_id'], 'revision': manifest['revision'],
            'provider': provider, 'verified': True, 'bytes': len(raw),
            'original_path': expected['path'], 'location_changed': provider['path'] != expected['path']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--services', type=Path)
    parser.add_argument('--registry', type=Path, default=Path(__file__).parent / 'config/services.json')
    commands = parser.add_subparsers(dest='action', required=True)
    prepare = commands.add_parser('prepare')
    prepare.add_argument('source', type=Path); prepare.add_argument('event_id'); prepare.add_argument('artifact_id')
    prepare.add_argument('metadata', type=Path); prepare.add_argument('--manual', action='store_true')
    prepare.add_argument('--filename', help='Selected descriptive name; original source stays unchanged')
    for action in ('verify-payload', 'complete'):
        command = commands.add_parser(action)
        command.add_argument('event_id'); command.add_argument('downloaded', type=Path)
        command.add_argument('provider', type=Path)
    commands.add_parser('status').add_argument('event_id', nargs='?')
    adopt = commands.add_parser('adopt-existing')
    adopt.add_argument('event_id'); adopt.add_argument('payload', type=Path)
    adopt.add_argument('payload_provider', type=Path); adopt.add_argument('manifest', type=Path)
    adopt.add_argument('catalogue_provider', type=Path)
    retrieval = commands.add_parser('verify-retrieval')
    retrieval.add_argument('manifest', type=Path); retrieval.add_argument('downloaded', type=Path)
    retrieval.add_argument('provider', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'verify-retrieval':
            result = verify_retrieval(args.manifest, args.downloaded, read(args.provider))
        else:
            require(args.state is not None and args.config is not None, '--state and --config required')
            services = Services(args.services, args.registry) if args.services else None
            store = ArtifactStore(args.state, args.config, services)
            if args.action == 'prepare':
                result = store.prepare(args.source, args.event_id, args.artifact_id,
                                       read(args.metadata), automatic=not args.manual, filename=args.filename)
            elif args.action == 'status':
                result = store.status(args.event_id)
            elif args.action == 'adopt-existing':
                result = store.adopt_existing(args.event_id, args.payload, read(args.payload_provider),
                                               args.manifest, read(args.catalogue_provider))
            else:
                fn = store.verify_payload if args.action == 'verify-payload' else store.complete
                result = fn(args.event_id, args.downloaded, read(args.provider))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ServiceError, OSError, ValueError, TypeError, KeyError) as error:
        print('Artifact store: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
