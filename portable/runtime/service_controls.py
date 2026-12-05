"""Session service controls and execution receipts; never starts background work.

Registry is configuration. State is private session data. No prompts or artifacts
belong in receipts. All handlers, including future services, use this same gate.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid


class ServiceError(ValueError):
    pass


def stored_format(value, domain):
    return value == 'art-ducko-' + domain


def require(condition, message):
    if not condition:
        raise ServiceError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def safe(path):
    path = Path(path)
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'service path contains symlink')
    return path


def read(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, 'duplicate key: ' + key)
            value[key] = item
        return value
    try:
        return json.loads(safe(path).read_bytes(), object_pairs_hook=unique,
                          parse_constant=lambda x: require(False, 'nonfinite JSON'))
    except (OSError, ValueError, UnicodeError) as error:
        raise ServiceError('unavailable or invalid service file: ' + str(path)) from error


def now():
    return datetime.now(timezone.utc).isoformat()


class Services:
    def __init__(self, directory, registry):
        self.root = safe(directory)
        self.registry = read(registry)
        self.project_registry = self.registry
        ticket_path = os.environ.get('ART_DUCKO_SERVICE_TICKET')
        parent_registry = os.environ.get('ART_DUCKO_SERVICE_PARENT_REGISTRY')
        if parent_registry is not None:
            require(ticket_path is not None, 'parent receipt registry requires a scoped ticket')
            self.registry = read(parent_registry)
        require(type(self.registry) is dict and stored_format(self.registry.get('format'), 'services/1'),
                'unsupported service registry')
        entries = self.registry.get('services')
        require(type(entries) is list, 'invalid service registry')
        self.definitions = {}
        for entry in entries:
            require(type(entry) is dict and set(entry) == {
                'id', 'title', 'implemented', 'default_enabled', 'areas', 'events', 'handler', 'limitation'},
                'invalid service definition')
            identity = entry['id']
            require(type(identity) is str and re.fullmatch(r'[a-z][a-z0-9_-]*', identity)
                    and identity not in self.definitions, 'invalid or duplicate service ID')
            require(type(entry['implemented']) is bool and type(entry['default_enabled']) is bool,
                    'service settings must be boolean')
            require(entry['implemented'] or not entry['default_enabled'], 'unimplemented service cannot default on')
            for key in ('areas', 'events'):
                require(type(entry[key]) is list and (entry[key] or key == 'events') and
                        all(type(x) is str and x for x in entry[key]), 'invalid applicability')
            require(type(entry['handler']) is dict and set(entry['handler']) == {'area', 'record'} and
                    all(type(v) is str for v in entry['handler'].values()), 'invalid handler reference')
            require(not entry['implemented'] or all(entry['handler'].values()),
                    'implemented service requires an exact handler reference')
            self.definitions[identity] = entry
        areas = self.registry.get('area_operations', [])
        require(type(areas) is list and all(type(v) is str and re.fullmatch(r'[a-z][a-z0-9_-]*', v)
                for v in areas) and len(areas) == len(set(areas)), 'invalid installed operation areas')
        self.area_operations = set(areas)
        self.active_project = os.environ.get('ART_DUCKO_ACTIVE_PROJECT')
        if self.active_project is not None:
            require(self.active_project in self.area_operations, 'operation project is not an installed area')
        self.registry_hash = digest(self.registry)
        self.deployment = self.registry.get('deployment')
        self._check_deployment()
        self.ticket = read(ticket_path) if ticket_path is not None else None
        if ticket_path is not None:
            require(self.active_project is None and type(self.ticket) is dict, 'invalid or mixed child ticket')
            self._state()
            service = self.ticket['service']
            if self.deployment and service in self.deployment['workers']:
                worker = self.project_registry.get('deployment') or {}
                require(parent_registry is not None and worker == {
                    'host': 'work', 'app': self.deployment['workers'][service],
                    'local_services': [service], 'workers': {}} and
                    self.project_registry.get('area_operations') == [] and
                    [entry['id'] for entry in self.project_registry['services']] == [service],
                    'service ticket requires its own verified single-service worker app')
            else:
                require(parent_registry is None, 'local service does not accept a worker adapter')

    def _check_deployment(self):
        deployment = self.deployment
        if deployment is None:
            return
        require(type(deployment) is dict and set(deployment) == {
            'app', 'host', 'local_services', 'workers'} and
            type(deployment['app']) is str and re.fullmatch(r'[a-z][a-z0-9_-]*', deployment['app']) and
            deployment['host'] in ('chat', 'work'), 'invalid app deployment')
        local, workers = deployment['local_services'], deployment['workers']
        require(type(local) is list and type(workers) is dict and
                all(isinstance(i, str) for i in local) and len(local) == len(set(local)) and
                not set(local).intersection(workers) and set(local).union(workers) == set(self.definitions) and
                all(isinstance(app, str) and re.fullmatch(r'[a-z][a-z0-9_-]*', app) and
                    app != deployment['app'] for app in workers.values()) and
                len(set(workers.values())) == len(workers) and (deployment['host'] == 'work' or not workers),
                'service must have one app-scoped deployment')

    def _stored_state(self):
        state = read(self.root / 'state.json')
        require(type(state) is dict and stored_format(state.get('format'), 'service-state/1') and
                state.get('registry_sha256') == self.registry_hash and
                type(state.get('session_id')) is str and
                type(state.get('release')) is str and
                type(state.get('services')) is dict and
                set(state['services']) == set(self.definitions) and
                type(state.get('executions')) is dict, 'incompatible service state; do not reset or adopt silently')
        for identity, item in state['services'].items():
            require(type(item) is dict and type(item.get('enabled')) is bool and
                    item.get('availability') in {'unchecked', 'available', 'blocked', 'unavailable'} and
                    (self.definitions[identity]['implemented'] or not item['enabled']), 'invalid service state')
        for key, item in state['executions'].items():
            require(type(item) is dict and
                    (item.get('service') in self.area_operations and item.get('area') == item['service']
                     if item.get('direct_area') else item.get('service') in self.definitions) and
                    item.get('status') in {'pending', 'completed', 'blocked', 'failed', 'cancelled'} and
                    key == digest([item['service'], item.get('event_id')]), 'invalid service execution receipt')
        calls = state.get('calls', {})
        require(type(calls) is dict, 'invalid service call ledger')
        for key, call in calls.items():
            require(type(call) is dict and call.get('service') in self.definitions and
                    call.get('parent_id') == state['session_id'] and call.get('release') == state['release'] and
                    type(call.get('event_id')) is str and key == call.get('call_id') ==
                    digest([state['session_id'], state['release'], call['service'], call['event_id']]) and
                    call.get('mode') in ('explicit', 'automatic') and type(call.get('area')) is str and
                    type(call.get('event')) is str and type(call.get('request_sha256')) is str and
                    re.fullmatch(r'[0-9a-f]{64}', call['request_sha256']), 'invalid service call receipt')
            status = call.get('status')
            if status in ('prepared', 'ready'):
                require((call.get('child_id') is None if status == 'prepared' else
                         type(call.get('child_id')) is str and call['child_id'].strip()),
                        'invalid pending service call')
            else:
                keys = ('call_id', 'service', 'release', 'child_id', 'status', 'evidence', 'problem')
                require(status in ('completed', 'blocked', 'failed', 'cancelled') and
                        all(k in call for k in keys) and
                        call.get('return_sha256') == digest({k: call[k] for k in keys}),
                        'invalid terminal service call')
        reconciled_calls = set()
        for operation in state['executions'].values():
            if 'call_id' in operation:
                call = calls.get(operation['call_id'])
                require(call and operation['service'] == call['service'] and operation['area'] == call['area'],
                        'service operation lost its original parent call')
                if 'recovery_evidence' in operation:
                    require(type(operation['recovery_evidence']) is str and operation['recovery_evidence'].strip()
                            and operation['status'] in ('completed', 'cancelled')
                            and call.get('lost_child_host_status') in ('gone', 'incompatible'),
                            'invalid native recovery receipt')
                    reconciled_calls.add(call['call_id'])
        starts = state.get('worker_starts', {})
        require(type(starts) is dict and (not starts or self.deployment), 'invalid worker launch ledger')
        handles = set()
        for key, launch in starts.items():
            service = launch.get('service')
            require(launch.get('reservation_id') == key and service in self.deployment['workers'] and
                    launch.get('app') == self.deployment['workers'][service] and
                    launch.get('release') == state['release'] and launch.get('parent_id') == state['session_id'] and
                    launch.get('status') in ('starting', 'ready', 'failed', 'lost', 'stopped'), 'invalid worker reservation')
            handle = launch.get('child_id')
            if launch['status'] in ('ready', 'lost', 'stopped'):
                require(isinstance(handle, str) and handle.strip() and handle != state['session_id']
                        and handle not in handles, 'invalid or duplicate launched worker identity')
                handles.add(handle)
            else:
                require(handle is None, 'unverified worker handle')
        for identity, row in state['services'].items():
            require(type(row.get('suspended', False)) is bool and
                    (row.get('local_instance') is None or isinstance(row['local_instance'], str)),
                    'invalid logical service instance')
            retire = row.get('retirement')
            if retire:
                require(retire['operation'] in ('stop', 'restart') and
                        retire['child_id'] == row.get('worker', {}).get('child_id'),
                        'retirement does not identify the bound instance')
            if 'last_call' in row:
                require(calls.get(row['last_call'], {}).get('service') == identity,
                        'service history lost its original call')
            history = [call for call in calls.values() if call['service'] == identity]
            worker = row.get('worker')
            if 'worker' in row:
                require(type(worker) is dict and set(worker) == {'parent_id', 'release', 'service', 'child_id'}
                        and worker['parent_id'] == state['session_id'] and worker['release'] == state['release']
                        and worker['service'] == identity and type(worker['child_id']) is str
                        and worker['child_id'].strip() and worker['child_id'] != state['session_id'],
                        'invalid reusable service worker')
            launches = [v for v in starts.values() if v['service'] == identity]
            initialized = {v['child_id'] for v in launches if v['status'] in ('ready', 'lost', 'stopped')}
            retired = {v['child_id'] for v in launches if v['status'] in ('lost', 'stopped')}
            require(sum(v['status'] == 'starting' for v in launches) <= 1, 'duplicate worker reservation')
            active = [call for call in history if call['status'] in ('prepared', 'ready')]
            for call in history:
                if self.deployment and identity in self.deployment['local_services']:
                    require(call.get('backend') == 'local' and
                            call['child_id'] == self._local_target(identity) and
                            'expected_child_id' not in call, 'invalid local service invocation')
                if 'lost_child_host_status' in call:
                    require(call['call_id'] in reconciled_calls and call['child_id']
                            and call['status'] != 'prepared', 'service worker loss lacks native evidence')
                # Older receipts can finish under their original tickets. They do
                # not establish that any particular historical handle is reusable.
                if 'expected_child_id' not in call:
                    continue
                expected = call['expected_child_id']
                require(expected is None or (type(expected) is str and expected.strip()),
                        'invalid expected service child')
                child = call.get('child_id')
                if child is not None:
                    require(type(child) is str and child.strip() and child != state['session_id']
                            and expected in (None, child), 'invalid managed service call binding')
                    if expected is None:
                        require(child not in initialized, 'service worker was initialized twice')
                        initialized.add(child)
                if 'replaced_child_id' in call or 'replacement_host_status' in call:
                    require((expected is None or self.deployment and expected != call.get('replaced_child_id'))
                            and type(call.get('replaced_child_id')) is str
                            and call['replaced_child_id'] not in retired
                            and call.get('replacement_host_status') in ('gone', 'incompatible'),
                            'invalid service worker replacement')
                    retired.add(call['replaced_child_id'])
                if 'lost_child_host_status' in call:
                    require(child not in retired, 'service worker was retired twice')
                    retired.add(child)
                if call['status'] in ('prepared', 'ready'):
                    require(len(active) == 1, 'overlapping service worker reservations')
                    bound = worker['child_id'] if worker else None
                    if 'lost_child_host_status' in call:
                        require(bound is None, 'lost service worker is still bound')
                    else:
                        require(expected == bound if call['status'] == 'prepared' else
                                call['child_id'] == bound, 'pending call lost its reserved service worker')
            require(retired <= initialized and
                    initialized - retired == ({worker['child_id']} if worker else set()),
                    'reusable service worker does not match initialization and retirement receipts')
        return state

    def _state(self):
        state = self._stored_state()
        call = self._bound_call(state)
        if call:
            # Native handlers consult their original operations during multi-step
            # reconciliation. Expose only this call's pending work and same-scope history.
            state['services'] = {call['service']: state['services'][call['service']]}
            state['calls'] = {call['call_id']: call}
            state.pop('worker_starts', None)
            state['executions'] = {key: r for key, r in state['executions'].items()
                if not r.get('direct_area') and r['service'] == call['service'] and r['area'] == call['area'] and
                (r['status'] != 'pending' or r.get('call_id') == call['call_id'])}
        elif self.active_project is not None:
            state['executions'] = {k: r for k, r in state['executions'].items()
                                   if r.get('direct_area') and r['service'] == self.active_project}
        return state

    def _parent(self):
        require(self.active_project is None and self.ticket is None, 'parent session controls unavailable in a child call')

    def _bound_call(self, state):
        if self.ticket is None:
            return None
        call = state.get('calls', {}).get(self.ticket.get('call_id'))
        require(call and call['status'] == 'ready' and 'lost_child_host_status' not in call
                and call['parent_id'] == state['session_id'] and
                call['release'] == state['release'] and self.ticket == self._ticket(call),
                'child ticket does not match a ready call in this parent session')
        return call

    @staticmethod
    def _ticket(call):
        return {key: call[key] for key in ('call_id', 'service', 'parent_id', 'release', 'child_id',
                                           'request_sha256')}

    def initialize(self, release):
        self._parent()
        require(type(release) is str and re.fullmatch(r'[0-9a-f]{64}', release), 'verified package release required')
        if self.root.exists():
            require(self._state()['release'] == release, 'different release; keep installed session pinned')
            return self._boot_status()
        self.root.mkdir(parents=False)
        state = {'format': 'art-ducko-service-state/1', 'session_id': str(uuid.uuid4()),
                 'release': release, 'registry_sha256': self.registry_hash,
                 'services': {identity: {'enabled': entry['default_enabled'],
                    'availability': 'unchecked' if entry['implemented'] else 'unavailable',
                    'blocker': None, 'last_execution': None}
                    for identity, entry in self.definitions.items()}, 'executions': {}}
        if self.deployment:
            for service in self.deployment['local_services']:
                row = state['services'][service]
                row['local_instance'] = str(uuid.uuid4()) if row['enabled'] else None
        with (self.root / 'state.json').open('xb') as stream:
            stream.write(encoded(state))
        return self._boot_status()

    @contextmanager
    def _transaction(self):
        safe(self.root)
        lock = self.root / '.write-lock'
        try:
            lock.mkdir()
        except OSError as error:
            raise ServiceError('service state busy, unavailable or interrupted; inspect before recovery') from error
        try:
            state = self._stored_state()
            before = encoded(state)
            yield state
            raw = encoded(state)
            if raw != before:
                target = safe(self.root / 'state.json')
                temporary = self.root / ('.pending-' + str(uuid.uuid4()))
                try:
                    with temporary.open('xb') as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                finally:
                    if temporary.exists():
                        temporary.unlink()
        finally:
            lock.rmdir()

    def _definition(self, identity):
        require(identity in self.definitions, 'unknown service: ' + str(identity))
        return self.definitions[identity]

    def list(self, identity=None):
        state = self._state()
        call = self._bound_call(state)
        if identity is not None and identity != self.active_project:
            self._definition(identity)
            require(not call or identity == call['service'], 'cannot inspect another project in a scoped service call')
        rows = []
        for key, definition in self.definitions.items():
            if (identity is not None and identity != key) or (call and call['service'] != key):
                continue
            item = state['services'][key]
            pending = sum(e['service'] == key and not e.get('direct_area') and e['status'] == 'pending'
                          for e in state['executions'].values())
            status = ('unavailable' if not definition['implemented'] else
                      'disabled' if not item['enabled'] else
                      'running_or_interrupted' if pending else
                      'blocked' if item['availability'] == 'blocked' else 'idle')
            calls = [c for c in state.get('calls', {}).values() if c['service'] == key]
            open_calls = sum(c['status'] in ('prepared', 'ready') for c in calls)
            if item['enabled'] and open_calls:
                status = 'running_or_interrupted'
            last_call = state.get('calls', {}).get(item.get('last_call'))
            if last_call is not None:
                last_call = {k: last_call[k] for k in ('call_id', 'event_id', 'status', 'child_id')}
            rows.append({'id': key, 'title': definition['title'], 'enabled': item['enabled'],
                         'implemented': definition['implemented'], 'state': status,
                         'availability': item['availability'], 'blocker': item['blocker'],
                         'areas': definition['areas'], 'events': definition['events'],
                         'pending_executions': pending, 'last_execution': item['last_execution'],
                         'pending_calls': open_calls, 'last_call': last_call,
                         'limitation': definition['limitation']})
            if self.ticket is None and self.active_project is None:
                rows[-1]['worker'] = item.get('worker')
            if self.deployment and self.ticket is None:
                rows[-1]['backend'] = 'worker' if key in self.deployment['workers'] else 'local'
                launches = [v for v in state.get('worker_starts', {}).values() if v['service'] == key]
                rows[-1]['launches'] = launches
                instance = self._instance(item, key, launches, state.get('closed', False))
                rows[-1].update(configured=True, starts_on_boot=definition['default_enabled'],
                                instance=instance, retirement=item.get('retirement'),
                                last_response=item.get('last_response'), current_responsiveness='unverified')
            if call:
                rows[-1]['call_mode'] = call['mode']
            if call and key == call['service'] and call['mode'] == 'explicit':
                rows[-1].update(persistent_enabled=item['enabled'], enabled=True, call_mode='explicit')
        if identity is not None and identity == self.active_project:
            # Legacy native handlers ask their supplied controls whether they may
            # operate. This projection exists only inside an explicit active-area invocation.
            own = next((row for row in rows if row['id'] == self.active_project), None)
            if own is None:
                own = {'id': self.active_project, 'enabled': False}
                rows.append(own)
            own.update(persistent_enabled=own['enabled'], enabled=True, call_mode='active_area')
        return {'session_id': state['session_id'], 'release': state['release'], 'services': rows,
                'closed': state.get('closed', False),
                'background_execution': False, 'storage': 'host-session files; not durable cross-chat storage'}

    def _local_target(self, service):
        return 'local/' + self.deployment['app'] + '/' + service

    def _local_instance(self, row, identity):
        # Earlier installed ledgers used their logical route as the local instance.
        return row.get('local_instance', self._local_target(identity) if row['enabled'] else None)

    def _instance(self, row, identity, launches, closed):
        if identity in self.deployment['local_services']:
            handle = None if closed or row.get('suspended') else self._local_instance(row, identity)
            status = 'active' if handle else 'failed' if row.get('local_failure') else 'stopped'
            return {'state': status, 'id': handle}
        worker = row.get('worker')
        if worker:
            status = 'stopping' if closed or row.get('retirement') else 'bound'
            return {'state': status, 'id': worker['child_id']}
        if row.get('suspended') or closed:
            status = 'stopped'
        elif any(v['status'] == 'starting' for v in launches):
            status = 'starting'
        elif row.get('availability') == 'blocked':
            status = 'failed'
        else:
            status = 'stopped'
        return {'state': status, 'id': None}

    def _boot_status(self):
        result = self.list()
        if self.deployment:
            result['actions'] = [] if result['closed'] else self.deployment_start()['actions']
            # First boot records every launch before the host gets its actions.
            result.update(self.list())
        return result

    def _reserve_workers(self, state, identities, explicit=False):
        if not self.deployment:
            return []
        actions = []
        for identity in identities:
            row = state['services'][identity]
            if (identity not in self.deployment['workers'] or row.get('worker') or row.get('suspended')
                    or row.get('retirement') or not (row['enabled'] or explicit)):
                continue
            if any(v['service'] == identity and v['status'] == 'starting' for v in state.get('worker_starts', {}).values()):
                continue
            if any(c['service'] == identity and c['status'] == 'ready' for c in state.get('calls', {}).values()):
                continue
            reservation = {'service': identity, 'app': self.deployment['workers'][identity],
                           'parent_id': state['session_id'], 'release': state['release'],
                           'reservation_id': str(uuid.uuid4())}
            state.setdefault('worker_starts', {})[reservation['reservation_id']] = dict(reservation, status='starting')
            actions.append(dict(reservation, action='start_worker'))
        return actions

    def deployment_start(self, identity=None, explicit=False):
        """Reserve startup before asking the host. An outstanding reservation is never issued twice."""
        self._parent()
        require(self.deployment, 'installed app does not declare a deployment')
        if identity is not None:
            self._definition(identity)
        require(not explicit or identity is not None, 'explicit activation requires a single service')
        with self._transaction() as state:
            require(not state.get('closed'), 'app session is shut down')
            actions = self._reserve_workers(state, [identity] if identity else self.definitions, explicit)
        return {'actions': actions}

    def worker_ready(self, identity, report):
        """Bind the observed host handle to its independently verified ordinary worker app."""
        self._parent()
        keys = ('service', 'app', 'parent_id', 'release', 'reservation_id')
        require(type(report) is dict and set(report) == set(keys) | {'child_id', 'areas', 'services', 'workers'}
                and report['service'] == identity and report['areas'] == [] and
                report['services'] == [identity] and report['workers'] == [] and
                type(report['child_id']) is str and report['child_id'].strip(),
                'verified single-service worker app identity, topology and host handle required')
        with self._transaction() as state:
            launch = state.get('worker_starts', {}).get(report['reservation_id'])
            require(launch and all(launch[k] == report[k] for k in keys) and not state.get('closed'),
                    'unknown reservation or different worker app, session or release')
            handle = report['child_id']
            row = state['services'][identity]
            if launch['status'] == 'ready':
                require(handle == launch['child_id'] and row.get('worker', {}).get('child_id') == handle,
                        'worker reservation no longer binds this handle')
                return {'action': 'bound', 'worker': row['worker'], 'replayed': True}
            require(launch['status'] == 'starting' and handle != state['session_id'] and
                    not any(v.get('child_id') == handle for v in state['worker_starts'].values()),
                    'worker reservation needs a unique live handle')
            launch.update(status='ready', child_id=handle)
            worker = {k: report[k] for k in ('parent_id', 'release', 'service', 'child_id')}
            row.update(worker=worker, availability='available', blocker=None,
                       last_response={'instance': handle, 'at': now(), 'kind': 'boot'})
            for call in state.get('calls', {}).values():
                if call['service'] == identity and call['status'] == 'prepared':
                    require(call.get('replaced_child_id') and call['expected_child_id'] is None,
                            'pending call does not own this replacement')
                    call['expected_child_id'] = handle
        return {'action': 'bound', 'worker': worker, 'replayed': False}

    def worker_failed(self, identity, report):
        """Record launch uncertainty or definitively confirmed absence of the reserved process."""
        self._parent()
        require(type(report) is dict and set(report) == {'reservation_id', 'host_status', 'problem'}
                and report['host_status'] in ('unknown', 'not_started', 'terminated') and
                type(report['problem']) is str and report['problem'].strip(), 'explicit host launch outcome required')
        with self._transaction() as state:
            launch = state.get('worker_starts', {}).get(report['reservation_id'])
            require(launch and launch['service'] == identity and launch['status'] in ('starting', 'failed'),
                    'original outstanding worker launch reservation required')
            if launch['status'] == 'failed':
                require(launch.get('host_status') == report['host_status'] and launch.get('problem') == report['problem'],
                        'failed worker launch report cannot be rewritten')
                return {'status': 'failed', 'actions': [], 'replayed': True}
            if report['host_status'] != 'unknown':
                launch['status'] = 'failed'
            launch.update(host_status=report['host_status'], problem=report['problem'])
            state['services'][identity].update(availability='blocked', blocker=report['problem'])
        return {'status': launch['status'], 'actions': []}

    def worker_lost(self, identity, report):
        """Retire an idle worker only on positive host evidence about its exact handle."""
        self._parent()
        require(type(report) is dict and set(report) == {'child_id', 'host_status'} and
                isinstance(report['child_id'], str) and report['child_id'].strip() and
                report['host_status'] in ('gone', 'incompatible'), 'confirmed idle worker loss required')
        with self._transaction() as state:
            require(not state.get('closed'), 'use worker-stopped during shutdown')
            launch = next((v for v in state.get('worker_starts', {}).values()
                           if v['service'] == identity and v.get('child_id') == report['child_id']), None)
            require(launch and launch['status'] in ('ready', 'lost'), 'unknown worker loss acknowledgement')
            if launch['status'] == 'lost':
                require(launch['host_status'] == report['host_status'], 'worker loss evidence conflict')
                return {'status': 'lost', 'actions': [], 'replayed': True}
            row = state['services'][identity]
            require(not row.get('retirement'), 'use worker-stopped to settle this retirement')
            require(row.get('worker', {}).get('child_id') == report['child_id'] and
                    not any(c['service'] == identity and c['status'] in ('prepared', 'ready')
                            for c in state.get('calls', {}).values()) and
                    not any(e['service'] == identity and e['status'] == 'pending' and not e.get('direct_area')
                            for e in state['executions'].values()),
                    'reconcile the original active call or operation before idle replacement')
            del row['worker']
            launch.update(status='lost', host_status=report['host_status'])
            row.update(availability='blocked', blocker='Host confirmed loss of the service worker.')
            actions = self._reserve_workers(state, [identity])
        return {'status': 'lost', 'actions': actions, 'replayed': False}

    def shutdown(self):
        """Close dispatch and request host stops. The host confirms each stopped worker separately."""
        self._parent()
        require(self.deployment, 'installed app does not declare a deployment')
        with self._transaction() as state:
            require(all(c['status'] not in ('prepared', 'ready') for c in state.get('calls', {}).values())
                    and all(op['status'] != 'pending' for op in state['executions'].values())
                    and all(v['status'] != 'starting' for v in state.get('worker_starts', {}).values()),
                    'reconcile active calls, effects and worker launches before shutdown')
            bound = [row for row in state['services'].values() if row.get('worker')]
            pending = [row['worker'] for row in bound]
            actions = [] if state.get('closed') else [
                dict(action='stop_worker', **row['worker']) for row in bound if not row.get('retirement')]
            state['closed'] = True
        return {'closed': True, 'actions': actions, 'pending_stops': pending}

    def worker_stopped(self, identity, report):
        """A host observation of this handle completes the requested retirement."""
        self._parent()
        require(type(report) is dict and {'child_id', 'host_status'} <= set(report)
                <= {'child_id', 'host_status', 'slot_released'} and
                report['host_status'] in ('stopped', 'gone', 'unknown') and
                ('slot_released' not in report or type(report['slot_released']) is bool),
                'report host stop evidence for the exact worker')
        with self._transaction() as state:
            launch = next((v for v in state.get('worker_starts', {}).values() if
                           v['service'] == identity and v.get('child_id') == report['child_id']), None)
            require(launch and launch['status'] in ('ready', 'stopped'), 'unknown worker stop acknowledgement')
            if launch['status'] == 'stopped':
                require(report['host_status'] != 'unknown', 'worker retirement already confirmed')
                return {'status': 'stopped', 'child_id': report['child_id'], 'actions': [], 'replayed': True}
            row = state['services'][identity]
            retire = row.get('retirement') or {}
            require((state.get('closed') or retire.get('child_id') == report['child_id'])
                    and row.get('worker', {}).get('child_id') == report['child_id'],
                    'no matching retirement for current worker')
            if report['host_status'] == 'unknown':
                row.update(availability='blocked', blocker='Host has not confirmed worker retirement.')
                return {'status': 'unknown', 'child_id': report['child_id'], 'actions': []}
            del row['worker']
            row.pop('retirement', None)
            launch.update(status='stopped', host_status=report['host_status'],
                          slot_released=report.get('slot_released'), stopped_at=now())
            row.update(availability='unchecked', blocker=None)
            actions = []
            if retire.get('operation') == 'restart' and not state.get('closed'):
                row['suspended'] = False
                actions = self._reserve_workers(state, [identity], explicit=True)
        return {'status': 'stopped', 'child_id': report['child_id'], 'actions': actions}

    def lifecycle(self, identity, operation, request_id):
        """Reserve one scoped transition. Keep the original request ID across retries."""
        self._parent()
        definition = self._definition(identity)
        require(self.deployment and definition['implemented'], 'implemented installed service required')
        require(operation in ('start', 'stop', 'restart') and type(request_id) is str and
                0 < len(request_id.strip()) <= 200, 'supply a stable lifecycle request ID')
        with self._transaction() as state:
            require(not state.get('closed'), 'app session is shut down')
            ledger = state.setdefault('lifecycle_requests', {})
            key = digest([identity, request_id])
            if key in ledger:
                require(ledger[key] == operation, 'lifecycle request identity conflict')
                return {'action': 'reconcile', 'service': identity, 'actions': [], 'replayed': True}
            row = state['services'][identity]
            if row.get('retirement'):
                return {'action': 'reconcile_retirement', 'retirement': row['retirement'], 'actions': []}
            starting = any(v['service'] == identity and v['status'] == 'starting'
                           for v in state.get('worker_starts', {}).values())
            if starting:
                return {'action': 'reconcile_launch', 'service': identity, 'actions': []}
            if operation != 'start':
                require(not any(c['service'] == identity and c['status'] in ('prepared', 'ready')
                                for c in state.get('calls', {}).values()) and
                        not any(e['service'] == identity and not e.get('direct_area') and e['status'] == 'pending'
                                for e in state['executions'].values()),
                        'reconcile this service’s active call or effect before retirement')
            ledger[key] = operation
            actions = []
            worker = row.get('worker')
            if operation != 'start' and worker:
                row['retirement'] = {'child_id': worker['child_id'], 'operation': operation, 'request_id': request_id}
                row['suspended'] = True
                actions = [dict(worker, action='stop_worker')]
            else:
                row['suspended'] = operation == 'stop'
                if identity in self.deployment['local_services']:
                    old = self._local_instance(row, identity)
                    if operation == 'stop':
                        row.update(local_instance=None, availability='unchecked', blocker=None, local_failure=False)
                    elif operation == 'restart' or old is None:
                        row.update(local_instance=str(uuid.uuid4()), availability='unchecked', blocker=None, local_failure=False)
                        actions = [dict(action='initialize_local', service=identity, instance=row['local_instance'])]
                    else:
                        row['local_instance'] = old
                elif operation != 'stop':
                    actions = self._reserve_workers(state, [identity], explicit=True)
        return {'action': operation, 'service': identity, 'actions': actions, 'replayed': False}

    def local_failed(self, identity, report):
        """Record a failed Chat project reload against its exact logical instance."""
        self._parent()
        require(self.deployment and identity in self.deployment['local_services'] and type(report) is dict
                and set(report) == {'instance', 'problem'} and isinstance(report['instance'], str)
                and isinstance(report['problem'], str) and report['problem'].strip(), 'local initialization failure required')
        with self._transaction() as state:
            row = state['services'][identity]
            require(self._local_instance(row, identity) == report['instance'], 'local instance no longer current')
            require(not any(c['service'] == identity and c['status'] in ('ready', 'prepared')
                            for c in state.get('calls', {}).values()), 'settle pending local calls first')
            row.update(local_instance=None, suspended=True, local_failure=True,
                       availability='blocked', blocker=report['problem'])
        return {'service': identity, 'status': 'failed', 'actions': []}

    def set_instance_alias(self, alias):
        self._parent()
        if alias is not None:
            require(type(alias) is str and 0 < len(alias) <= 80 and alias.isprintable()
                    and alias == alias.strip(), 'alias must be a readable label of 1 to 80 characters')
        with self._transaction() as state:
            state['instance_alias'] = alias
        return {'instance_id': state['session_id'], 'alias': alias}

    def address(self, app, area, voice):
        require(all(type(value) is str and re.fullmatch(r'[a-z][a-z0-9_-]*', value)
                    for value in (app, area)), 'verified app and canonical area IDs required')
        require(type(voice) is str and voice.strip() == voice and voice and voice.isprintable(),
                'current display voice required')
        state = self._state()
        identity = state['session_id']
        require(str(uuid.UUID(identity)) == identity, 'invalid local instance UUID')
        return {'app': app, 'instance_id': identity, 'alias': state.get('instance_alias'),
                'area': area, 'voice': voice, 'address': f'{app}_{identity}-{area}/{voice}'}

    def set_enabled(self, identity, enabled):
        self._parent()
        definition = self._definition(identity)
        require(type(enabled) is bool, 'enabled must be boolean')
        require(not enabled or definition['implemented'], 'service implementation unavailable: ' + identity)
        with self._transaction() as state:
            require(not state.get('closed'), 'app session is shut down')
            item = state['services'][identity]
            if enabled and self.deployment:
                require(not item.get('retirement'), 'reconcile pending service retirement before enabling')
                if identity in self.deployment['local_services'] and not self._local_instance(item, identity):
                    item['local_instance'] = str(uuid.uuid4())
                    item.update(local_failure=False, availability='unchecked', blocker=None)
                item['suspended'] = False
            item['enabled'] = enabled
            actions = self._reserve_workers(state, [identity]) if enabled else []
        result = self.list(identity)
        if self.deployment:
            result['actions'] = actions
        return result

    def plan(self, event, area):
        self._parent()
        state = self._state()
        return [{'service': identity, 'project': identity, 'handler': entry['handler'],
                 'availability': state['services'][identity]['availability']}
                for identity, entry in self.definitions.items()
                if not state.get('closed') and entry['implemented'] and state['services'][identity]['enabled'] and
                not state['services'][identity].get('suspended') and
                event in entry['events'] and ('*' in entry['areas'] or area in entry['areas'])]

    def begin(self, identity, event_id, event, area, fingerprint):
        direct = self.active_project is not None
        if direct:
            require(identity == area == self.active_project, 'operation falls outside the active project')
        else:
            definition = self._definition(identity)
        require(type(event_id) is str and 0 < len(event_id) <= 200, 'stable event ID required')
        require(type(fingerprint) is str and re.fullmatch(r'[0-9a-f]{64}', fingerprint), 'input fingerprint required')
        key = digest([identity, event_id])
        with self._transaction() as state:
            require(not state.get('closed'), 'app session is shut down')
            call = self._bound_call(state)
            if call:
                require(call['service'] == identity and call['area'] == area,
                        'operation falls outside this service call or caller area')
            explicit = direct or (call and call['mode'] == 'explicit')
            if not explicit:
                if not state['services'][identity]['enabled']:
                    return {'status': 'disabled', 'replayed': False}
                require(definition['implemented'] and event in definition['events'] and
                        ('*' in definition['areas'] or area in definition['areas']), 'service not applicable')
            old = state['executions'].get(key)
            if 'area_operations' in self.registry and not direct and not call:
                require(old is not None and 'call_id' not in old,
                        'new service work in this app requires the ready child ticket')
            if old:
                require(bool(old.get('direct_area')) == direct, 'execution belongs to a different project role')
                if old['status'] == 'pending' and (call or 'call_id' in old):
                    require(call and old.get('call_id') == call['call_id'],
                            'another call owns this pending operation; reconcile its original call')
                require((old['event'], old['area'], old['fingerprint']) == (event, area, fingerprint),
                        'event identity conflict; reconcile rather than overwrite')
                return {**old, 'replayed': True}
            receipt = dict(service=identity, event_id=event_id, event=event, area=area,
                           fingerprint=fingerprint, status='pending', started_at=now(),
                           reference=None, problem=None)
            if call:
                receipt['call_id'] = call['call_id']
            if direct:
                receipt['direct_area'] = True
            else:
                state['services'][identity]['last_execution'] = receipt
            state['executions'][key] = receipt
        return {**receipt, 'replayed': False}

    def finish(self, identity, event_id, outcome, reference=None, problem=None):
        if self.active_project is None:
            self._definition(identity)
        else:
            require(identity == self.active_project, 'operation falls outside the active project')
        require(outcome in {'completed', 'blocked', 'failed', 'cancelled'}, 'invalid service outcome')
        require(reference is None or type(reference) is str, 'reference must be a locator, never content')
        require(problem is None or type(problem) is str, 'problem must describe the blocker, never input data')
        key = digest([identity, event_id])
        with self._transaction() as state:
            old = state['executions'].get(key)
            require(old is not None and bool(old.get('direct_area')) == (self.active_project is not None),
                    'unknown execution or different project role')
            call = self._bound_call(state)
            if call:
                require(identity == call['service'] and old['area'] == call['area'],
                        'operation falls outside this service call or caller area')
            if old['status'] == 'pending' and (call or 'call_id' in old):
                require(call and old.get('call_id') == call['call_id'], 'original child call required')
            if old['status'] != 'pending':
                require((old['status'], old['reference'], old['problem']) == (outcome, reference, problem),
                        'completed execution cannot be rewritten')
                return old
            old.update(status=outcome, reference=reference, problem=problem, finished_at=now())
            if self.active_project is None:
                item = state['services'][identity]
                item.update(availability='available' if outcome == 'completed' else 'blocked',
                            blocker=problem, last_execution=dict(old))
        return dict(old)

    def prepare_call(self, identity, request):
        """Reserve this project's worker and store only a digest of the bounded request."""
        self._parent()
        definition = self._definition(identity)
        require(type(request) is dict and set(request) == {'event_id', 'event', 'area', 'mode',
                'task', 'inputs', 'allowed_effects', 'expected_evidence'}, 'invalid service call request')
        require(request['mode'] in ('explicit', 'automatic'), 'explicit or automatic call required')
        for key in ('task', 'event', 'area', 'event_id'):
            require(type(request[key]) is str and request[key].strip(), 'missing call ' + key)
        require(len(request['event_id']) <= 200 and re.fullmatch(r'[a-z][a-z0-9_-]*', request['area']),
                'stable event ID and canonical caller area required')
        if 'area_operations' in self.registry:
            require(request['area'] == 'neutral' or request['area'] in self.area_operations,
                    'caller area is not installed in this app')
        for key in ('inputs', 'allowed_effects', 'expected_evidence'):
            values = request[key]
            require(type(values) is list and all(type(v) is str and v.strip() for v in values) and
                    len(set(values)) == len(values), 'distinct call ' + key + ' required')
        require(request['expected_evidence'], 'specify evidence required before accepting completion')
        require(definition['implemented'], 'service implementation unavailable')
        with self._transaction() as state:
            call_id = digest([state['session_id'], state['release'], identity, request['event_id']])
            envelope = {'call_id': call_id, 'release': state['release'], 'parent_id': state['session_id'],
                        'service': identity, 'request': request}
            fingerprint = digest(request)
            old = state.get('calls', {}).get(call_id)
            if old:
                require(old['request_sha256'] == fingerprint, 'service call event identity conflict')
                return {'action': 'reconcile', 'status': old['status'], 'call': envelope, 'replayed': True}
            require(not state.get('closed'), 'app session is shut down')
            row = state['services'][identity]
            if row.get('retirement'):
                return {'action': 'reconcile_retirement', 'service': identity, 'status': 'stopping'}
            if row.get('suspended'):
                return {'action': 'start_required' if request['mode'] == 'explicit' else 'none',
                        'service': identity, 'status': 'stopped'}
            if request['mode'] == 'automatic':
                if not row['enabled']:
                    return {'action': 'none', 'status': 'disabled', 'replayed': False}
                require(request['event'] in definition['events'] and
                        ('*' in definition['areas'] or request['area'] in definition['areas']),
                        'automatic service call not applicable')
            for active in state.get('calls', {}).values():
                if active['service'] == identity and active['status'] in ('prepared', 'ready'):
                    return {'action': 'wait_for_child', 'status': active['status'],
                            'active_event_id': active['event_id'], 'active_call_id': active['call_id'],
                            'replayed': False}
            row = state['services'][identity]
            worker = row.get('worker')
            if self.deployment and identity in self.deployment['workers'] and not worker:
                return {'action': 'worker_required', 'service': identity, 'status': 'unbound'}
            call = {k: v for k, v in envelope.items() if k != 'request'}
            call.update({k: request[k] for k in ('event_id', 'event', 'area', 'mode')})
            call.update(status='prepared', child_id=None, request_sha256=fingerprint, started_at=now(),
                        expected_child_id=worker['child_id'] if worker else None)
            state.setdefault('calls', {})[call_id] = call
            row['last_call'] = call_id
            if self.deployment and identity in self.deployment['local_services']:
                del call['expected_child_id']
                instance = self._local_instance(row, identity) or str(uuid.uuid4())
                row['local_instance'] = instance
                call.update(backend='local', instance=instance, status='ready', child_id=self._local_target(identity), ready_at=now())
                return {'status': 'ready', 'action': 'execute_local', 'call': envelope,
                        'ticket': self._ticket(call), 'replayed': False}
            if worker:
                return {'status': 'prepared', 'action': 'reuse_child', 'child_id': worker['child_id'],
                        'call': envelope, 'replayed': False}
        return {'status': 'prepared', 'action': 'initialize_child', 'call': envelope, 'replayed': False}

    def _original_call(self, state, envelope):
        require(type(envelope) is dict and set(envelope) == {'call_id', 'release', 'parent_id',
                'service', 'request'}, 'original parent call envelope required')
        call = state.get('calls', {}).get(envelope['call_id'])
        require(call and all(envelope[k] == call[k] for k in ('parent_id', 'release', 'service')) and
                call['parent_id'] == state['session_id'] and call['release'] == state['release'] and
                digest(envelope['request']) == call['request_sha256'],
                'foreign, changed or unknown service call')
        return call

    def ready_call(self, envelope, ready):
        """The host supplies this call's readiness from the initialized or resumed child."""
        self._parent()
        require(type(ready) is dict and set(ready) == {'call_id', 'service', 'release', 'child_id'},
                'child readiness identity required')
        with self._transaction() as state:
            call = self._original_call(state, envelope)
            require(call.get('backend') != 'local', 'local service calls do not bind host children')
            require(all(ready[k] == call[k] for k in ('call_id', 'service', 'release')) and
                    type(ready['child_id']) is str and ready['child_id'].strip() and
                    ready['child_id'] != call['parent_id'], 'different child project, call or release')
            require(call['status'] in ('prepared', 'ready'), 'terminal call cannot dispatch again')
            require('lost_child_host_status' not in call, 'confirmed lost worker cannot receive another ticket')
            if call['status'] == 'ready':
                require(call['child_id'] == ready['child_id'], 'call already bound to a different child')
                return {'status': 'ready', 'action': 'reconcile', 'ticket': self._ticket(call)}
            require(call['mode'] == 'explicit' or state['services'][call['service']]['enabled'],
                    'automatic call disabled before dispatch')
            if 'expected_child_id' in call:
                handle = ready['child_id']
                if call['expected_child_id'] is None:
                    require(not self.deployment, 'worker must complete its reserved app boot before call readiness')
                    require(not any(old.get('child_id') == handle for old in state['calls'].values()),
                            'initialization requires a fresh host child handle')
                    state['services'][call['service']]['worker'] = {
                        'parent_id': call['parent_id'], 'release': call['release'],
                        'service': call['service'], 'child_id': handle}
                else:
                    require(handle == call['expected_child_id'], 'readiness is from a different service worker')
            call.update(status='ready', child_id=ready['child_id'], ready_at=now())
        return {'status': 'ready', 'action': 'send_to_same_child', 'ticket': self._ticket(call)}

    def replace_child(self, envelope, report):
        """Authorize one cold restart after the host establishes this warm target is unusable."""
        self._parent()
        require(type(report) is dict and set(report) == {'child_id', 'host_status'}
                and type(report['child_id']) is str and report['child_id'].strip()
                and report['host_status'] in ('gone', 'incompatible'),
                'confirmed host loss or incompatibility and original child handle required')
        with self._transaction() as state:
            call = self._original_call(state, envelope)
            if 'replaced_child_id' in call:
                require(call['replaced_child_id'] == report['child_id'] and
                        call['replacement_host_status'] == report['host_status'],
                        'service worker replacement already recorded differently')
                return {'status': call['status'], 'action': 'reconcile', 'call': envelope, 'replayed': True}
            require(call['status'] == 'prepared' and call.get('expected_child_id') == report['child_id'],
                    'replacement requires an undispatched call reserved for this worker')
            row = state['services'][call['service']]
            require(call['mode'] == 'explicit' or row['enabled'], 'automatic call disabled before replacement')
            require(not any(item['service'] == call['service'] and not item.get('direct_area')
                            and item['status'] == 'pending' for item in state['executions'].values()),
                    'service handler work is pending; reconcile before replacement')
            del row['worker']
            call.update(expected_child_id=None, replaced_child_id=report['child_id'],
                        replacement_host_status=report['host_status'])
            if self.deployment:
                return self._reserve_workers(state, [call['service']], explicit=True)[0]
        return {'status': 'prepared', 'action': 'initialize_child', 'call': envelope, 'replayed': False}

    def reconcile_operation(self, envelope, report):
        """Record an independently verified native outcome after loss of its original child."""
        self._parent()
        require(type(report) is dict and set(report) == {'child_id', 'host_status', 'event_id',
                'fingerprint', 'outcome', 'evidence', 'reference'}
                and report['host_status'] in ('gone', 'incompatible') and report['outcome'] in ('completed', 'cancelled')
                and all(type(report[k]) is str and report[k].strip() for k in ('child_id', 'event_id', 'evidence'))
                and type(report['fingerprint']) is str and re.fullmatch(r'[0-9a-f]{64}', report['fingerprint']),
                'confirmed original child loss, operation identity and independently verified evidence required')
        reference = report['reference']
        outcome = report['outcome']
        require((type(reference) is str and reference.strip()) if outcome == 'completed' else reference is None,
                'completed native outcome requires its verified reference; verified no effect requires null')
        with self._transaction() as state:
            call = self._original_call(state, envelope)
            require(call.get('backend') != 'local', 'local call has no lost worker')
            require(call['child_id'] == report['child_id'] and
                    call.get('lost_child_host_status', report['host_status']) == report['host_status'],
                    'recovery does not match the original child or its confirmed loss')
            operation = state['executions'].get(digest([call['service'], report['event_id']]))
            require(operation and operation.get('call_id') == call['call_id']
                    and operation['fingerprint'] == report['fingerprint'],
                    'original call, native operation and fingerprint required')
            if 'recovery_evidence' in operation:
                require((operation['status'], operation['reference'], operation['recovery_evidence'])
                        == (outcome, reference, report['evidence']), 'native recovery cannot be rewritten')
                return dict(operation, replayed=True)
            require(call['status'] == 'ready' and operation['status'] == 'pending',
                    'recovery requires pending native work in its original ready call')
            row = state['services'][call['service']]
            if 'lost_child_host_status' not in call and 'expected_child_id' in call:
                del row['worker']
            call['lost_child_host_status'] = report['host_status']
            problem = None if outcome == 'completed' else 'Host verified that the native effect did not occur.'
            operation.update(status=outcome, reference=reference, problem=problem,
                             recovery_evidence=report['evidence'], finished_at=now())
            row.update(last_execution=dict(operation), availability='available' if outcome == 'completed'
                       else 'blocked', blocker=problem)
        return dict(operation, replayed=False)

    def return_call(self, envelope, result):
        """Accept the host-checked return. A missing host/result is never proof of completion."""
        self._parent()
        require(type(result) is dict and set(result) == {'call_id', 'service', 'release', 'child_id',
                'status', 'evidence', 'problem'}, 'invalid child return')
        with self._transaction() as state:
            call = self._original_call(state, envelope)
            require(all(result[k] == call[k] for k in ('call_id', 'service', 'release', 'child_id')),
                    'return does not match original child and call')
            status = result['status']
            require(status in ('completed', 'blocked', 'failed', 'cancelled'), 'invalid call outcome')
            evidence = result['evidence']
            expected = set(envelope['request']['expected_evidence'])
            require(type(evidence) is dict and set(evidence) <= expected and
                    all(type(v) is str and v.strip() for v in evidence.values()),
                    'return evidence must map requested labels to verified locators')
            if status == 'completed':
                require(set(evidence) == expected and result['problem'] is None and
                        call['child_id'] is not None, 'completed call requires child and all verified evidence')
            else:
                require(type(result['problem']) is str and result['problem'].strip(),
                        'blocked, failed or cancelled call requires a reason')
            if call['status'] not in ('prepared', 'ready'):
                require(call['return_sha256'] == digest(result), 'terminal call return cannot be rewritten')
                return dict(call, replayed=True)
            native = [r['status'] for r in state['executions'].values() if r.get('call_id') == call['call_id']]
            require('pending' not in native, 'original handler work is pending; reconcile before closing call')
            require(status != 'completed' or all(outcome == 'completed' for outcome in native),
                    'child cannot claim completion with failed handler work')
            call.update(status=status, evidence=dict(evidence), problem=result['problem'],
                        return_sha256=digest(result), finished_at=now())
            if status == 'completed' and self.deployment and 'lost_child_host_status' not in call:
                state['services'][call['service']]['last_response'] = {
                    'instance': call.get('instance', call['child_id']), 'at': call['finished_at'], 'kind': 'call'}
            state['services'][call['service']].update(last_call=call['call_id'],
                availability='available' if status == 'completed' else 'blocked', blocker=result['problem'])
        return dict(call, replayed=False)

    def call_status(self, identity, event_id):
        self._parent()
        self._definition(identity)
        state = self._state()
        call_id = digest([state['session_id'], state['release'], identity, event_id])
        call = state.get('calls', {}).get(call_id)
        require(call is not None, 'unknown service call')
        operations = [r for r in state['executions'].values() if r.get('call_id') == call_id]
        return {**call, 'operations': operations}


def match_recipient(current, intended):
    """Compare declared routing metadata without inferring identity from a label."""
    require(type(intended) is dict, 'recipient must be an object')
    identity = intended.get('instance_id')
    try:
        valid_id = type(identity) is str and str(uuid.UUID(identity)) == identity
    except ValueError:
        valid_id = False
    if not valid_id or not all(type(intended.get(key)) is str and
                               re.fullmatch(r'[a-z][a-z0-9_-]*', intended[key])
                               for key in ('app', 'area')):
        return 'unresolved'
    keys = ('app', 'instance_id', 'area')
    return 'matches' if all(current[key] == intended[key] for key in keys) else 'different'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--registry', type=Path, default=Path(__file__).parent / 'config/services.json')
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('init').add_argument('--release', required=True)
    sub.add_parser('list')
    start = sub.add_parser('deployment-start')
    start.add_argument('service', nargs='?')
    start.add_argument('--explicit', action='store_true')
    sub.add_parser('shutdown')
    for action in ('worker-ready', 'worker-failed', 'worker-lost', 'worker-stopped', 'local-failed'):
        worker = sub.add_parser(action)
        worker.add_argument('service')
        worker.add_argument('report', type=Path)
    for action in ('address', 'check-recipient'):
        participant = sub.add_parser(action)
        participant.add_argument('--app', required=True)
        participant.add_argument('--area', required=True)
        participant.add_argument('--voice', required=True)
        if action == 'check-recipient':
            participant.add_argument('recipient', type=Path)
    alias = sub.add_parser('instance-alias')
    setting = alias.add_mutually_exclusive_group(required=True)
    setting.add_argument('--set', dest='label')
    setting.add_argument('--clear', action='store_true')
    status = sub.add_parser('status'); status.add_argument('service')
    for action in ('start', 'stop', 'restart'):
        control = sub.add_parser(action)
        control.add_argument('service')
        control.add_argument('--request-id', required=True)
    for action in ('on', 'off'):
        sub.add_parser(action).add_argument('service')
    plan = sub.add_parser('plan'); plan.add_argument('event'); plan.add_argument('--area', required=True)
    prepare = sub.add_parser('call-prepare')
    prepare.add_argument('service')
    prepare.add_argument('request', type=Path)
    for action in ('call-ready', 'call-return', 'call-replace-child', 'call-reconcile-operation'):
        command = sub.add_parser(action)
        command.add_argument('call', type=Path, help='The original call envelope')
        command.add_argument('report', type=Path)
    check = sub.add_parser('call-status')
    check.add_argument('service')
    check.add_argument('event_id')
    args = parser.parse_args(argv)
    try:
        services = Services(args.directory, args.registry)
        if args.action == 'init': result = services.initialize(args.release)
        elif args.action == 'deployment-start': result = services.deployment_start(args.service, args.explicit)
        elif args.action in ('start', 'stop', 'restart'):
            result = services.lifecycle(args.service, args.action, args.request_id)
        elif args.action == 'local-failed': result = services.local_failed(args.service, read(args.report))
        elif args.action == 'worker-ready': result = services.worker_ready(args.service, read(args.report))
        elif args.action == 'worker-failed': result = services.worker_failed(args.service, read(args.report))
        elif args.action == 'worker-lost': result = services.worker_lost(args.service, read(args.report))
        elif args.action == 'shutdown': result = services.shutdown()
        elif args.action == 'worker-stopped': result = services.worker_stopped(args.service, read(args.report))
        elif args.action in ('on', 'off'): result = services.set_enabled(args.service, args.action == 'on')
        elif args.action == 'instance-alias':
            result = services.set_instance_alias(args.label)
        elif args.action in ('address', 'check-recipient'):
            result = services.address(args.app, args.area, args.voice)
            if args.action == 'check-recipient':
                result = {'current': result, 'recipient_match': match_recipient(result, read(args.recipient))}
        elif args.action == 'call-prepare':
            result = services.prepare_call(args.service, read(args.request))
        elif args.action == 'call-ready':
            result = services.ready_call(read(args.call), read(args.report))
        elif args.action == 'call-return':
            result = services.return_call(read(args.call), read(args.report))
        elif args.action == 'call-replace-child':
            result = services.replace_child(read(args.call), read(args.report))
        elif args.action == 'call-reconcile-operation':
            result = services.reconcile_operation(read(args.call), read(args.report))
        elif args.action == 'call-status':
            result = services.call_status(args.service, args.event_id)
        elif args.action == 'plan': result = services.plan(args.event, args.area)
        else: result = services.list(args.service if args.action == 'status' else None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ServiceError, OSError, ValueError, TypeError, KeyError) as error:
        print('Services: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
