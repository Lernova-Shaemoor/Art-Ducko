"""Private, portable provenance sidecars bound to actual artifact/source bytes.

Capture leaves every artifact byte unchanged. Context comes from the caller's
observed execution; this helper cannot authenticate an assistant's assertions or
infer missing host metadata. Exact definition snapshots and any authorized prompt
are private data, not public image metadata. No remote calls or background work.
"""
import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import re
import sys

from service_controls import stored_format, ServiceError, encoded, read, require, safe


FORMAT = 'art-ducko-artifact-provenance/1'
CONTEXT_FIELDS = ('runtime_release', 'area', 'project', 'session_reference',
                  'run_id', 'generated_at', 'tool', 'provider', 'input_references')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def optional_text(value, field):
    require(value is None or type(value) is str and bool(value.strip()),
            'expected nonempty text or unknown: ' + field)


def hash_check(value):
    require(type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value),
            'expected SHA-256')


def context_check(context):
    require(type(context) is dict and set(context) == {'outcome', *CONTEXT_FIELDS},
            'invalid provenance context')
    require(context['outcome'] == 'succeeded', 'only successful artifact outcomes can be captured')
    for field in CONTEXT_FIELDS:
        if field != 'input_references':
            optional_text(context[field], field)
    if context['runtime_release'] is not None:
        hash_check(context['runtime_release'])
    if context['generated_at'] is not None:
        try:
            stamp = datetime.fromisoformat(context['generated_at'])
        except ValueError as error:
            raise ServiceError('invalid observed generation timestamp') from error
        require(stamp.tzinfo is not None, 'observed generation timestamp requires timezone')
    refs = context['input_references']
    require(refs is None or type(refs) is list and all(type(x) is str and x.strip() for x in refs),
            'input references must be a list of observed references or unknown')


def definition_capture(definition):
    require(type(definition) is dict and {'id', 'role'} <= set(definition) and
            set(definition) <= {'id', 'role', 'version', 'source_text', 'source_file'},
            'definition requires id, role and exact text or source file')
    require(('source_text' in definition) != ('source_file' in definition),
            'supply exactly one definition source')
    if 'source_text' in definition:
        text = definition['source_text']
        require(type(text) is str, 'definition source_text must be exact UTF-8 text')
        raw = text.encode('utf-8')
    else:
        raw = safe(definition['source_file']).read_bytes()
        try:
            text = raw.decode('utf-8')
        except UnicodeError as error:
            raise ServiceError('definition source must be UTF-8 text') from error
    return {'id': definition['id'], 'role': definition['role'],
            'version': definition.get('version'), 'sha256': sha(raw),
            'size': len(raw), 'snapshot': text}


def validate(record, output_sha256=None, output_size=None):
    """Validate a private sidecar, optionally binding it to a manifest's bytes."""
    require(type(record) is dict and set(record) == {
        'format', 'output', 'context', 'definitions', 'prompt'} and stored_format(record['format'], 'artifact-provenance/1'),
        'unsupported provenance record')
    output = record['output']
    require(type(output) is dict and set(output) == {'sha256', 'size'},
            'invalid output identity')
    hash_check(output['sha256'])
    require(type(output['size']) is int and output['size'] >= 0, 'invalid output byte size')
    if output_sha256 is not None:
        hash_check(output_sha256)
        require(output['sha256'] == output_sha256, 'provenance output hash mismatch')
    if output_size is not None:
        require(type(output_size) is int and output_size >= 0 and output['size'] == output_size,
                'provenance output size mismatch')
    context_check(record['context'])
    definitions = record['definitions']
    require(definitions is None or type(definitions) is list, 'invalid definition records')
    for definition in definitions or []:
        require(type(definition) is dict and set(definition) == {
            'id', 'role', 'version', 'sha256', 'size', 'snapshot'}, 'invalid definition record')
        require(type(definition['id']) is str and definition['id'].strip() and
                type(definition['role']) is str and definition['role'] in {'workflow', 'skill'},
                'invalid definition identity or role')
        optional_text(definition['version'], 'definition version')
        require(type(definition['snapshot']) is str and definition['snapshot'].strip(),
                'exact nonempty definition snapshot required')
        raw = definition['snapshot'].encode('utf-8')
        hash_check(definition['sha256'])
        require(type(definition['size']) is int and definition['size'] == len(raw) and
                definition['sha256'] == sha(raw), 'definition snapshot hash or size mismatch')
    prompt = record['prompt']
    require(type(prompt) is dict and set(prompt) == {'status', 'text', 'sha256'} and
            type(prompt['status']) is str and
            prompt['status'] in {'captured', 'not_retained', 'unavailable'}, 'invalid prompt record')
    if prompt['status'] == 'captured':
        require(type(prompt['text']) is str and prompt['text'].strip(), 'captured prompt text required')
        hash_check(prompt['sha256'])
        require(sha(prompt['text'].encode('utf-8')) == prompt['sha256'], 'prompt hash mismatch')
    else:
        require(prompt['text'] is None and prompt['sha256'] is None,
                'uncaptured prompt must not retain text or hash')
    return record


def capture(source, context, definitions=None, *, retain_prompt=False):
    """Bind supplied successful-run observations and selected definitions to bytes.

Unknown values remain null. An empty definitions list means the caller explicitly
supplied no workflow/Skill definitions; null means unavailable. Turning prompt
retention off removes both prompt text and its hash, even if context supplied it.
"""
    require(type(retain_prompt) is bool, 'retain_prompt must be boolean')
    require(type(context) is dict and set(context) <= {
        'outcome', 'generation_prompt', *CONTEXT_FIELDS}, 'unsupported capture context fields')
    observed = {'outcome': context.get('outcome'),
                **{key: context.get(key) for key in CONTEXT_FIELDS}}
    context_check(observed)  # Reject failed/refused outcomes before reading any artifact.
    if observed['input_references'] is not None:
        observed['input_references'] = list(observed['input_references'])
    require(definitions is None or type(definitions) is list, 'definitions must be a list or unknown')
    prompt_text = context.get('generation_prompt') if retain_prompt else None
    optional_text(prompt_text, 'generation prompt')
    raw = safe(source).read_bytes()
    result = {'format': FORMAT, 'output': {'sha256': sha(raw), 'size': len(raw)},
              'context': observed,
              'definitions': None if definitions is None else [definition_capture(d) for d in definitions],
              'prompt': {'status': 'not_retained' if not retain_prompt else
                         'unavailable' if prompt_text is None else 'captured',
                         'text': prompt_text,
                         'sha256': None if prompt_text is None else sha(prompt_text.encode('utf-8'))}}
    return validate(result)


def verify(record, source):
    """Check sidecar identities against actual local/downloaded artifact bytes."""
    raw = safe(source).read_bytes()
    validate(record, sha(raw), len(raw))
    return {'verified': True, 'sha256': sha(raw), 'size': len(raw),
            'context_authenticated': False}


def restore_definition(record, index, destination):
    """Recover an exact selected definition as data; never install or overwrite it."""
    validate(record)
    definitions = record['definitions']
    require(type(index) is int and definitions is not None and 0 <= index < len(definitions),
            'select a captured definition index')
    definition = definitions[index]
    target = safe(destination)
    with target.open('xb') as stream:
        stream.write(definition['snapshot'].encode('utf-8'))
    require(sha(target.read_bytes()) == definition['sha256'], 'restored definition read-back mismatch')
    return {'path': str(target), 'sha256': definition['sha256'], 'size': definition['size']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    creation = sub.add_parser('capture')
    creation.add_argument('source', type=Path); creation.add_argument('context', type=Path)
    creation.add_argument('destination', type=Path)
    creation.add_argument('--definitions', type=Path)
    creation.add_argument('--retain-prompt', action='store_true')
    check = sub.add_parser('verify')
    check.add_argument('sidecar', type=Path); check.add_argument('source', type=Path)
    restore = sub.add_parser('restore-definition')
    restore.add_argument('sidecar', type=Path); restore.add_argument('index', type=int)
    restore.add_argument('destination', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'capture':
            record = capture(args.source, read(args.context),
                             read(args.definitions) if args.definitions else None,
                             retain_prompt=args.retain_prompt)
            target = safe(args.destination)
            with target.open('xb') as stream:
                stream.write(encoded(record))
            validate(read(target))
            result = {'path': str(target), 'sha256': sha(target.read_bytes()),
                      'output': record['output']}
        elif args.action == 'verify':
            result = verify(read(args.sidecar), args.source)
        else:
            result = restore_definition(read(args.sidecar), args.index, args.destination)
        print(encoded(result).decode('utf-8'))
        return 0
    except (ServiceError, OSError, ValueError, TypeError, KeyError) as error:
        print('Artifact provenance: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
