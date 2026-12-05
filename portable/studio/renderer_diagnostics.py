"""Retain exact renderer_prompt_NNN session evidence; never invokes a renderer.

The directory is host-session storage, not a durable service or backend trace.
Prompt files and capture metadata are create-only; observations are append-only.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from service_controls import Services, ServiceError, digest


class DiagnosticError(ValueError):
    pass


FORMAT = 'art-ducko/renderer-prompt-retention/1'
READABLE_FORMATS = (FORMAT,)
NAME = re.compile(r'renderer_prompt_([0-9]{3,})\Z')
OUTCOMES = {'SUCCESS', 'REFUSAL', 'TOOL_ERROR', 'NO_RESULT', 'CANCELLED', 'UNKNOWN'}
METADATA = {'area', 'procedure', 'style', 'logic', 'handling', 'source_bindings',
            'renderer', 'planned_call'}


def _require(test, message):
    if not test:
        raise DiagnosticError(message)


def _now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, indent=2).encode('utf-8') + b'\n'


def _safe_path(path):
    # These are private session files, not aliases to unrelated filesystem data.
    path = Path(path)
    _require(not any(part.is_symlink() for part in (path, *path.parents)),
             'evidence path must not contain symlinks')
    return path


def _read_json(path):
    path = _safe_path(path)
    def unique(pairs):
        value = {}
        for key, item in pairs:
            _require(key not in value, 'duplicate JSON key: ' + key)
            value[key] = item
        return value
    try:
        return json.loads(path.read_bytes().decode('utf-8'), object_pairs_hook=unique,
                          parse_constant=lambda x: (_ for _ in ()).throw(
                              DiagnosticError('nonfinite JSON: ' + x)))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise DiagnosticError('unavailable or invalid evidence: ' + str(path)) from error


def _create(path, raw):
    # Exclusive creation prevents a later command from replacing existing evidence.
    with _safe_path(path).open('xb') as stream:
        stream.write(raw)
        stream.flush()


def _session(directory):
    root = _safe_path(directory)
    session = _read_json(root / 'session.json')
    _require(type(session) is dict and session.get('format') in READABLE_FORMATS and
             type(session.get('initial_enabled')) is bool and
             type(session.get('session_id')) is str, 'invalid session evidence')
    return root, session


def _numbered(root, prefix, suffix):
    found = []
    pattern = re.compile(re.escape(prefix) + r'([0-9]{3,})' + re.escape(suffix) + r'\Z')
    for path in root.iterdir():
        match = pattern.fullmatch(path.name)
        if match:
            ordinal = int(match.group(1))
            _require(ordinal > 0 and match.group(1) == f'{ordinal:03d}',
                     'noncanonical ordinal: ' + path.name)
            _require(not path.is_symlink(), 'evidence must not be a symlink')
            found.append((ordinal, path))
    return sorted(found)


def _setting(root, session):
    enabled = session['initial_enabled']
    for _, path in _numbered(root, 'setting_', '.json'):
        value = _read_json(path)
        _require(type(value) is dict and type(value.get('enabled')) is bool,
                 'invalid setting evidence')
        enabled = value['enabled']
    return enabled


def _append(root, prefix, value):
    # Contending writers reserve distinct names, without changing earlier files.
    while True:
        entries = _numbered(root, prefix, '.json')
        ordinal = entries[-1][0] + 1 if entries else 1
        target = root / f'{prefix}{ordinal:03d}.json'
        try:
            _create(target, _json(value))
            return
        except FileExistsError:
            continue


def initialize(directory, enabled=True):
    _require(type(enabled) is bool, 'enabled must be boolean')
    root = _safe_path(directory)
    if root.exists():
        # Re-entry is not a new boot or permission to reset settings/ordinals.
        return status(root)
    root.mkdir(parents=False)
    _create(root / 'session.json', _json(dict(format=FORMAT,
            session_id=str(uuid.uuid4()), created_at=_now(), initial_enabled=enabled)))
    return status(root)


def set_enabled(directory, enabled):
    _require(type(enabled) is bool, 'enabled must be boolean')
    root, session = _session(directory)
    if _setting(root, session) != enabled:
        _append(root, 'setting_', dict(enabled=enabled, recorded_at=_now()))
    return status(root)


def status(directory):
    root, session = _session(directory)
    entries = _numbered(root, 'renderer_prompt_', '')
    last = entries[-1] if entries else None
    inspectable = False
    outcome = 'NO_ATTEMPT'
    problem = None
    if last:
        try:
            selected = inspect(root, last[1].name)
            inspectable = True
            outcome = selected['outcome']
        except (DiagnosticError, OSError, UnicodeError, TypeError, KeyError) as error:
            problem = str(error)
            outcome = 'UNKNOWN'
    return dict(enabled=_setting(root, session), last_ordinal=last[0] if last else 0,
                last_prompt=last[1].name if last else None,
                last_prompt_inspectable=inspectable, last_outcome=outcome,
                evidence_problem=problem, session_id=session['session_id'],
                scope='host-session files only; no provider-internal prompt visibility')


def capture(directory, prompt, metadata):
    """Low-level journal primitive. Automatic callers must use retain()."""
    root, session = _session(directory)
    _require(type(prompt) is str and bool(prompt.strip()), 'prompt must be nonempty exact text')
    _require(type(metadata) is dict and set(metadata) == METADATA,
             'metadata requires exactly: ' + ', '.join(sorted(METADATA)))
    _require(type(metadata['procedure']) is str and bool(metadata['procedure']),
             'procedure must be a resolved invocation or NATIVE_REQUEST')
    _require(type(metadata['area']) is str and bool(metadata['area']),
             'area must be the actual operation area or neutral')
    for key in ('style', 'logic', 'handling'):
        _require(type(metadata[key]) is list and all(type(x) is str for x in metadata[key]),
                 key + ' must be a list of resolved identities')
    for key in ('source_bindings', 'renderer', 'planned_call'):
        _require(type(metadata[key]) is dict, key + ' must be a factual object')
    raw = prompt.encode('utf-8')
    digest = hashlib.sha256(raw).hexdigest()
    # Validate JSON before reserving an ordinal. No shell evaluation or tool call.
    _json(metadata)
    while True:
        entries = _numbered(root, 'renderer_prompt_', '')
        ordinal = entries[-1][0] + 1 if entries else 1
        name = f'renderer_prompt_{ordinal:03d}'
        attempt = root / name
        try:
            attempt.mkdir()
            break
        except FileExistsError:
            continue
    # An interrupted capture remains reserved and is reported uninspectable;
    # neither a future attempt nor init may reuse its ordinal.
    record = dict(name=name, ordinal=ordinal, session_id=session['session_id'],
                  captured_at=_now(), stage='PRE_DISPATCH',
                  prompt_sha256=digest, prompt_bytes=len(raw), metadata=metadata)
    _create(attempt / (name + '.txt'), raw)
    _create(attempt / 'capture.json', _json(record))
    _require(inspect(root, name)['prompt'].encode('utf-8') == raw,
             'exact prompt readback failed; do not dispatch')
    return {key: record[key] for key in ('name', 'ordinal', 'prompt_sha256', 'prompt_bytes')}


def retain(services, directory, event_id, prompt, metadata):
    """One automatic capture through the common service gate; never renders.

    A replay can return existing evidence but is never permission to dispatch
    again. Disabled calls do not inspect/create the journal or retain inputs.
    """
    if not services.list('prompt-retention')['services'][0]['enabled']:
        return dict(status='disabled', retained=False, replayed=False)
    fingerprint = digest({'journal': str(Path(directory).absolute()),
                          'prompt': prompt, 'metadata': metadata})
    receipt = services.begin('prompt-retention', event_id, 'before-image',
                             metadata.get('area'), fingerprint)
    if receipt['status'] == 'disabled':
        return dict(status='disabled', retained=False, replayed=False)
    if receipt['replayed']:
        _require(receipt['status'] == 'completed', 'prior service execution unresolved; reconcile without dispatch')
        previous = inspect(directory, receipt['reference'])
        _require(previous['prompt'] == prompt and previous['metadata'] == metadata,
                 'replayed capture does not match exact existing evidence')
        return dict(status='completed', retained=True, replayed=True,
                    **{key: previous[key] for key in ('name', 'ordinal', 'prompt_sha256', 'prompt_bytes')})
    try:
        saved = capture(directory, prompt, metadata)
    except (DiagnosticError, OSError, ValueError, TypeError) as error:
        services.finish('prompt-retention', event_id, 'blocked', problem='Exact journal capture/read-back failed')
        raise DiagnosticError('capture blocked; inspect the journal before a new event') from error
    # If this receipt cannot be committed, leave the event pending. Do not retry
    # the renderer or blindly capture again after an ambiguous acknowledgement.
    services.finish('prompt-retention', event_id, 'completed', reference=saved['name'])
    return dict(status='completed', retained=True, replayed=False, **saved)


def inspect(directory, selector=None):
    root, session = _session(directory)
    if selector is None:
        entries = _numbered(root, 'renderer_prompt_', '')
        _require(bool(entries), 'NO_ATTEMPT')
        selector = entries[-1][1].name
    _require(type(selector) is str and NAME.fullmatch(selector), 'invalid existing prompt selector')
    ordinal = int(NAME.fullmatch(selector).group(1))
    _require(ordinal > 0 and selector == f'renderer_prompt_{ordinal:03d}', 'noncanonical prompt selector')
    attempt = root / selector
    _require(not attempt.is_symlink(), 'evidence must not be a symlink')
    record = _read_json(attempt / 'capture.json')
    _require(type(record) is dict and record.get('name') == selector and
             record.get('ordinal') == ordinal and record.get('stage') == 'PRE_DISPATCH' and
             record.get('session_id') == session['session_id'],
             'invalid capture evidence')
    target = _safe_path(attempt / (selector + '.txt'))
    try:
        raw = target.read_bytes()
    except OSError as error:
        raise DiagnosticError('exact prompt unavailable: ' + selector) from error
    _require(len(raw) == record.get('prompt_bytes') and
             hashlib.sha256(raw).hexdigest() == record.get('prompt_sha256'),
             'exact prompt integrity failure: ' + selector)
    observations = []
    for _, path in _numbered(attempt, 'observation_', '.json'):
        observed = _read_json(path)
        _require(type(observed) is dict and observed.get('outcome') in OUTCOMES and
                 type(observed.get('evidence')) is dict, 'invalid observation evidence')
        observations.append(observed)
    return dict(**record, prompt=raw.decode('utf-8'), observations=observations,
                outcome=observations[-1]['outcome'] if observations else 'NO_RESULT')


def observe(directory, selector, outcome, evidence):
    current = inspect(directory, selector)
    _require(type(outcome) is str and outcome in OUTCOMES, 'unsupported observed outcome')
    _require(type(evidence) is dict, 'observation evidence must be a factual object')
    _append(Path(directory) / current['name'], 'observation_',
            dict(outcome=outcome, recorded_at=_now(), evidence=evidence))
    return inspect(directory, selector)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('journal', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('init').add_argument('--off', action='store_true')
    for action in ('on', 'off', 'status'):
        sub.add_parser(action)
    cap = sub.add_parser('capture')
    cap.add_argument('prompt_file', type=Path)
    cap.add_argument('metadata_file', type=Path)
    cap.add_argument('--services', type=Path, required=True)
    cap.add_argument('--event-id', required=True)
    cap.add_argument('--registry', type=Path,
                     default=Path(__file__).resolve().parents[1] / 'runtime/config/services.json')
    obs = sub.add_parser('observe')
    obs.add_argument('name')
    obs.add_argument('outcome', choices=sorted(OUTCOMES))
    obs.add_argument('evidence_file', type=Path)
    read = sub.add_parser('inspect')
    read.add_argument('name', nargs='?')
    read.add_argument('--prompt-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.action == 'init':
            result = initialize(args.journal, enabled=not args.off)
        elif args.action in ('on', 'off'):
            result = set_enabled(args.journal, args.action == 'on')
        elif args.action == 'status':
            result = status(args.journal)
        elif args.action == 'capture':
            services = Services(args.services, args.registry)
            if not services.list('prompt-retention')['services'][0]['enabled']:
                # Do not even open prompt/metadata inputs when automatic retention is off.
                result = dict(status='disabled', retained=False, replayed=False)
            else:
                result = retain(services, args.journal, args.event_id,
                                _safe_path(args.prompt_file).read_bytes().decode('utf-8'),
                                _read_json(args.metadata_file))
        elif args.action == 'observe':
            result = observe(args.journal, args.name, args.outcome, _read_json(args.evidence_file))
        else:
            result = inspect(args.journal, args.name)
            if args.prompt_only:
                sys.stdout.buffer.write(result['prompt'].encode('utf-8'))
                return 0
        sys.stdout.buffer.write(_json(result))
        return 0
    except (DiagnosticError, ServiceError, OSError, UnicodeError, ValueError, TypeError) as error:
        print('Renderer diagnostics: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
