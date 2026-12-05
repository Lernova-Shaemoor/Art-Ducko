"""Prepare a single booth request and evaluate recorded output observations."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


VINTAGE = 'profile.vintage_mall_photobooth'
VINTAGE_CHECKS = {
    'layout': 'one vertical print containing four distinct portrait photos in a 2×2 grid',
    'crop': 'every frame is head-and-shoulders to chest-up',
    'subjects': 'the same recognizable, live-action human subjects and count in all four frames',
    'sitting': 'four distinct expressions and moderate gestures across one continuous sitting',
    'wardrobe': 'complete modern booth clothing with each outfit consistent across frames',
    'finish': 'an aged color photobooth print with a plain booth backdrop and thin cream gutters',
    'exclusions': 'no illustration, full-body crop, duplicate frame, poster treatment, lettering, logo or stripes',
}
VINTAGE_SECTIONS = ('geometry', 'subject_translation', 'four_captures', 'wardrobe', 'print_finish', 'prohibitions')


def required_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'missing {label}')
    return value


def prepare(request):
    event = required_text(request.get('event_id'), 'event identity')
    profile = required_text(request.get('profile_id'), 'profile identity')
    if request.get('route') != 'transform' or request.get('area') != 'photobooths':
        raise ValueError('the current input is outside the active booth transform route')
    uploads = request.get('uploads')
    if not isinstance(uploads, list) or not uploads:
        raise ValueError('the current event contains no usable image')
    for upload in uploads:
        required_text(upload, 'current image identity')
    references = request.get('source_ids')
    if not isinstance(references, list) or not references or any(source not in uploads for source in references):
        raise ValueError('every renderer reference must come from the current event')

    mode = request.get('mode')
    if mode not in ('EVENT', 'DEV'):
        raise ValueError('the booth mode must be EVENT or DEV')
    released_vintage = profile == VINTAGE and mode == 'EVENT'
    if released_vintage:
        if references != uploads[-1:]:
            raise ValueError('Vintage Mall requires exactly the newest upload')
        profile_text = required_text(request.get('profile_text'), 'complete released profile')
        data = json.loads(profile_text[profile_text.index('{'):])
        definition = data['definition']
        if data['registry_metadata']['profile_version'] != '1.9':
            raise ValueError('no released Vintage Mall compiler for this profile version')
        if (definition['session']['frames'], definition['session']['layout'],
                definition['session']['output_artifacts']) != (4, '2x2', 1):
            raise ValueError('Vintage Mall profile geometry differs from its renderer brief')
        brief = data['renderer_brief']
        if set(brief) != set(VINTAGE_SECTIONS):
            raise ValueError('Vintage Mall renderer brief is missing required sections')
        prompt = '\n\n'.join(required_text(brief[key], key) for key in VINTAGE_SECTIONS)
        direction = required_text(request.get('subject_direction'), 'current subject and wardrobe resolution')
        prompt += '\n\nCurrent source and resolved attire: ' + direction
        checks = VINTAGE_CHECKS
    else:
        prompt = required_text(request.get('prompt'), 'profile-checked renderer instruction')
        checks = request.get('checks')
        if not isinstance(checks, dict) or not checks:
            raise ValueError('missing profile-specific output checks')
        for key, rule in checks.items():
            required_text(key, 'check identity')
            required_text(rule, 'observable check')

    return {'event_id': event, 'profile_id': profile, 'source_ids': references,
            'prompt': prompt, 'checks': checks}


def claim(packet, journal):
    journal.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(packet['event_id'].encode('utf-8')).hexdigest()
    path = journal / (key + '.claimed')
    try:
        path.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError('this event already reserved its renderer attempt') from None


def review(packet, evidence):
    checks = {**packet['checks'], 'artifact_count': 'one returned image artifact'}
    observed = dict(evidence)
    observed['artifact_count'] = (evidence['artifact_count'] == 1
                                  if type(evidence.get('artifact_count')) is int else None)
    failed = [rule for key, rule in checks.items() if observed.get(key) is False]
    unknown = [rule for key, rule in checks.items() if observed.get(key) is not True and observed.get(key) is not False]
    if failed:
        status = 'nonconforming'
    elif unknown:
        status = 'unverified'
    else:
        status = 'conforming'
    return {'status': status, 'failed': failed, 'unverified': unknown}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'claim', 'review'])
    parser.add_argument('request', help='use - to supply the request as JSON on stdin')
    parser.add_argument('--journal', type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()

    try:
        raw = sys.stdin.read() if args.request == '-' else Path(args.request).read_text(encoding='utf-8')
        packet = prepare(json.loads(raw))
        if args.action == 'claim':
            if args.journal is None:
                parser.error('claim requires --journal')
            claim(packet, args.journal)
        elif args.action == 'review':
            if args.evidence is None:
                parser.error('review requires --evidence')
            packet = review(packet, json.loads(args.evidence.read_text(encoding='utf-8')))
        print(json.dumps(packet, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
