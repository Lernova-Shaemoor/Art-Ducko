#!/usr/bin/env python3
"""Wayfinder Portable State 1.0/1.1. Python 3.10+, standard library only.

Validates and transports data. Never executes imported content or activates work.
"""
from __future__ import annotations
import argparse
import copy
import csv
import hashlib
import html
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tempfile
from datetime import datetime, timezone
import uuid
import zipfile
from urllib.parse import quote

FORMAT = 'wayfinder-portable-state'
VERSION = '1.0'  # Legacy transport remains readable/writable.
CAREER_VERSION = '1.1'
LIMIT = 256 * 1024 * 1024
MANIFEST_LIMIT = 16 * 1024 * 1024
MAX_FILES = 10000
CATEGORIES = ('sources', 'evidence', 'map', 'directions', 'strategy', 'campaign',
              'week_plan', 'itinerary', 'deadlines', 'networking', 'opportunities',
              'search_history', 'outcomes', 'job_ledger', 'mitigation_ledger',
              'representations', 'continuity', 'pending_changes')
MISSING = {'not_created', 'unknown', 'withheld', 'unavailable'}
KINDS = {'source_evidence', 'historical_fact', 'user_assertion',
         'external_observation', 'market_feedback', 'normalization', 'inference',
         'hypothesis', 'counterevidence', 'unresolved_question', 'opportunity',
         'outcome', 'ledger_entry', 'pending_change', 'search', 'networking',
         'deadline', 'decision', 'selection'}
ARTIFACT_ROLES = set(CATEGORIES) | {'question_frontier', 'market_report',
    'representation_master', 'representation_derived', 'formatting_template',
    'workbook', 'archive', 'system_archive'}
STATUS = {'current', 'provisional', 'supported', 'contested', 'superseded',
          'unresolved', 'archived', 'draft', 'submitted', 'published', 'parked',
          'rejected', 'active', 'completed'}
HEX = re.compile(r'[0-9a-f]{64}\Z')

class StateError(ValueError):
    pass

def need(condition, message):
    if not condition:
        raise StateError(message)

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def seal(manifest):
    manifest = copy.deepcopy(manifest)
    manifest.pop('manifest_sha256', None)
    manifest['manifest_sha256'] = digest(canonical(manifest))
    return manifest

def strict_json(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            need(key not in out, 'duplicate JSON key: ' + key)
            out[key] = value
        return out
    def bad_constant(value):
        raise StateError('nonfinite JSON number: ' + value)
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad_constant)
    except (ValueError, UnicodeError) as exc:
        raise StateError('invalid JSON: ' + str(exc)) from exc

def fields(value, required, optional=()):
    need(isinstance(value, dict), 'expected an object')
    need(set(required) <= value.keys(), 'missing fields: ' + str(set(required) - value.keys()))
    need(value.keys() <= set(required) | set(optional), 'unsupported fields: ' + str(value.keys() - set(required) - set(optional)))

def text(value):
    need(isinstance(value, str) and bool(value.strip()), 'expected nonempty text')

def uid(value):
    text(value)
    try:
        need(str(uuid.UUID(value)) == value, 'UUID must be lowercase canonical text')
    except ValueError as exc:
        raise StateError('invalid UUID: ' + value) from exc

def timestamp(value):
    text(value)
    try:
        need(value.endswith('Z'), 'timestamp must be UTC with Z suffix')
        datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError as exc:
        raise StateError('invalid timestamp: ' + value) from exc

def strings(value):
    need(isinstance(value, list), 'expected an array')
    for item in value:
        text(item)
    need(len(set(value)) == len(value), 'duplicate array entry')

def safe_path(value):
    text(value)
    need(not any(ord(c) < 32 for c in value), 'control character in path')
    p = PurePosixPath(value)
    need(not p.is_absolute() and '\\' not in value and ':' not in value
         and str(p) == value and all(x not in ('.', '..') for x in p.parts),
         'unsafe path: ' + value)
    need(value == 'manifest.json' or value.startswith('files/'), 'unexpected archive path: ' + value)
    return value

def date_value(value):
    fields(value, ('precision', 'text', 'value'))
    need(value['precision'] in {'exact', 'approximate', 'range', 'unknown'}, 'invalid date precision')
    text(value['text'])
    need(value['value'] is None or isinstance(value['value'], str), 'invalid date value')
    if value['precision'] == 'unknown':
        need(value['value'] is None, 'unknown date cannot have a value')

def descriptor(m):
    return {k: m[k] for k in ('package_id', 'revision', 'parents', 'manifest_sha256')}

def validate(m, files):
    fields(m, ('format', 'schema_version', 'kind', 'package_id', 'revision',
               'created_at', 'source_system', 'user', 'parents', 'history',
               'compatibility', 'artifacts', 'records', 'current', 'coverage',
               'manifest_sha256'), ('presentation',))
    need(m['format'] == FORMAT and m['schema_version'] in (VERSION, CAREER_VERSION), 'unsupported state format/version')
    career = m['schema_version'] == CAREER_VERSION
    need(('presentation' in m) == career, 'presentation/version mismatch')
    need(m['kind'] == 'full', 'only full snapshots are supported; never append one to a ledger')
    need(m['manifest_sha256'] == seal(m)['manifest_sha256'], 'manifest digest mismatch')
    uid(m['package_id']); timestamp(m['created_at'])
    need(type(m['revision']) is int and m['revision'] > 0, 'invalid package revision')
    fields(m['source_system'], ('generation', 'producer'))
    need(type(m['source_system']['generation']) is int and m['source_system']['generation'] in (7, 8, 9, 10), 'unsupported source generation')
    text(m['source_system']['producer'])
    fields(m['user'], ('id', 'label'))
    uid(m['user']['id']); text(m['user']['label'])
    fields(m['compatibility'], ('required_features',))
    need(m['compatibility']['required_features'] == (['wps-1.1', 'career-layout-1'] if career else ['wps-1.0']), 'unsupported required features')
    strings(m['parents'])
    need(isinstance(m['history'], list), 'invalid package history')
    history = {}
    for h in m['history']:
        fields(h, ('package_id', 'revision', 'parents', 'manifest_sha256'))
        uid(h['package_id']); strings(h['parents'])
        need(h['package_id'] not in history and h['package_id'] != m['package_id'], 'duplicate package identity')
        need(type(h['revision']) is int and h['revision'] > 0, 'invalid history revision')
        need(isinstance(h['manifest_sha256'], str) and HEX.fullmatch(h['manifest_sha256']), 'invalid history digest')
        history[h['package_id']] = h
    history[m['package_id']] = descriptor(m)
    for h in history.values():
        for parent in h['parents']:
            need(parent in history and history[parent]['revision'] < h['revision'], 'invalid/cyclic package ancestry')
        need(h['revision'] == 1 + max((history[p]['revision'] for p in h['parents']), default=0), 'nonsequential package ancestry')
    reached = set()
    def visit(key):
        if key not in reached:
            reached.add(key)
            for parent in history[key]['parents']:
                visit(parent)
    visit(m['package_id'])
    need(reached == set(history), 'history contains unrelated packages')
    need(isinstance(m['artifacts'], list) and isinstance(m['records'], list), 'invalid entry inventory')
    entries = {}; artifact_ids = set(); paths = set(); folded = set()
    for is_artifact, items in ((True, m['artifacts']), (False, m['records'])):
        for entry in items:
            required = ('id', 'entity_id', 'revision', 'role', 'status', 'parents', 'refs')
            fields(entry, required + (('path', 'media_type', 'bytes', 'sha256') if is_artifact else ('data', 'provenance')), ('ledger',) if is_artifact else ())
            uid(entry['id']); uid(entry['entity_id']); strings(entry['parents']); strings(entry['refs'])
            need(entry['id'] not in entries, 'duplicate entry identity')
            need(type(entry['revision']) is int and entry['revision'] > 0, 'invalid entry revision')
            need(entry['status'] in STATUS, 'invalid entry status')
            need(entry['role'] in (ARTIFACT_ROLES if is_artifact else KINDS), 'invalid entry role')
            entries[entry['id']] = entry
            if is_artifact:
                artifact_ids.add(entry['id'])
                path = safe_path(entry['path'])
                need(path != 'manifest.json' and path.casefold() not in folded, 'duplicate artifact path')
                paths.add(path); folded.add(path.casefold())
                text(entry['media_type'])
                need(type(entry['bytes']) is int and entry['bytes'] >= 0, 'invalid byte count')
                need(path in files and len(files[path]) == entry['bytes'], 'missing file/byte mismatch: ' + path)
                need(digest(files[path]) == entry['sha256'], 'file digest mismatch: ' + path)
                if entry['role'] in ('job_ledger', 'mitigation_ledger'):
                    need('ledger' in entry, 'ledger schema metadata required')
                if 'ledger' in entry:
                    ledger = entry['ledger']
                    fields(ledger, ('purpose', 'schema_id', 'format', 'columns', 'encoding', 'delimiter', 'presentation_refs', 'row_ids'))
                    need(ledger['purpose'] in ('job', 'mitigation'), 'invalid ledger purpose')
                    if entry['role'] in ('job_ledger', 'mitigation_ledger'):
                        need(entry['role'] == ledger['purpose'] + '_ledger', 'ledger purpose mismatch')
                    text(ledger['schema_id']); strings(ledger['columns']); strings(ledger['presentation_refs']); strings(ledger['row_ids'])
                    need(ledger['format'] in ('csv', 'workbook'), 'invalid ledger format')
                    need(ledger['encoding'] is None or isinstance(ledger['encoding'], str), 'invalid encoding')
                    need(ledger['delimiter'] is None or isinstance(ledger['delimiter'], str), 'invalid delimiter')
                    if ledger['format'] == 'csv':
                        need(ledger['encoding'] is not None and ledger['delimiter'] is not None and len(ledger['delimiter']) == 1, 'CSV dialect required')
                        try:
                            rows = list(csv.reader(io.StringIO(files[path].decode(ledger['encoding']), newline=''), delimiter=ledger['delimiter'], strict=True))
                        except (ValueError, UnicodeError, LookupError, csv.Error) as exc:
                            raise StateError('invalid ledger CSV: ' + path) from exc
                        need(bool(rows) and rows[0] == ledger['columns'], 'ledger header/order mismatch')
                        need(all(len(row) == len(rows[0]) for row in rows), 'ledger column count mismatch')
                        need(len(ledger['row_ids']) == len(rows) - 1, 'ledger row identity count mismatch')
                    for row_id in ledger['row_ids']:
                        uid(row_id)
            else:
                need(isinstance(entry['data'], dict), 'record data must be an object')
                p = entry['provenance']
                fields(p, ('authority', 'source_refs', 'source_location', 'event_time', 'reported_at', 'uncertainty'))
                need(p['authority'] in KINDS - {'opportunity', 'ledger_entry', 'search', 'networking', 'deadline', 'pending_change', 'decision', 'selection', 'outcome'}, 'invalid evidence authority')
                strings(p['source_refs']); text(p['source_location']); text(p['uncertainty'])
                date_value(p['event_time']); date_value(p['reported_at'])
                need(p['source_refs'] or entry['role'] == 'unresolved_question', 'record provenance source required')
                if entry['role'] == 'opportunity':
                    d = entry['data']
                    need({'aliases', 'capability', 'desirability', 'trajectory', 'search_classification', 'application_status', 'user_disposition', 'disposition_reason'} <= d.keys(), 'incomplete opportunity axes/status')
                    strings(d['aliases']); need(d['aliases'], 'opportunity alias required')
                    for k in ('capability', 'desirability', 'trajectory', 'search_classification', 'application_status', 'user_disposition', 'disposition_reason'):
                        text(d[k])
    if career:
        fields(m['presentation'], ('profile', 'files'))
        fields(m['presentation']['files'], NAV_PATHS)
        need(not paths.intersection(NAV_PATHS), 'navigation path is reserved')
        paths |= set(NAV_PATHS)
    need(paths == set(files), 'unlisted payload files')
    need(len(files) <= MAX_FILES and sum(map(len, files.values())) <= LIMIT, 'payload exceeds supported limit')
    entities = {}; parent_ids = set()
    for e in entries.values():
        entities.setdefault(e['entity_id'], []).append(e)
        for ref in e['refs'] + (e['provenance']['source_refs'] if e['id'] not in artifact_ids else e.get('ledger', {}).get('presentation_refs', [])):
            need(ref in entries, 'missing dependency: ' + ref)
        for parent in e['parents']:
            need(parent in entries, 'missing revision parent')
            old = entries[parent]
            need(old['entity_id'] == e['entity_id'] and old['role'] == e['role'] and old['revision'] < e['revision'], 'invalid revision lineage')
            need((parent in artifact_ids) == (e['id'] in artifact_ids), 'entry kind changed')
            parent_ids.add(parent)
        need(e['revision'] == 1 + max((entries[p]['revision'] for p in e['parents']), default=0), 'nonsequential entry revision')
    heads = {entity: [e['id'] for e in es if e['id'] not in parent_ids] for entity, es in entities.items()}
    need(all(len(ids) == 1 for ids in heads.values()), 'conflicting current versions; reconcile entity heads explicitly')
    need(isinstance(m['current'], dict), 'invalid current selections')
    for slot, ref in m['current'].items():
        text(slot); need(ref in entries and ref not in parent_ids, 'current selection must resolve to an entity head')
        need(entries[ref]['role'] != 'system_archive', 'archived machinery cannot be selected as current authority')
    need('continuity' in m['current'] and m['current']['continuity'] in artifact_ids, 'current continuity artifact required')
    continuity = entries[m['current']['continuity']]
    need(continuity['role'] == 'continuity' and continuity['media_type'] in ('text/markdown', 'text/plain'), 'continuity must be readable text')
    try:
        text(files[continuity['path']].decode('utf-8'))
    except UnicodeError as exc:
        raise StateError('continuity is not UTF-8') from exc
    fields(m['coverage'], CATEGORIES)
    for category, coverage in m['coverage'].items():
        fields(coverage, ('state', 'refs', 'reason', 'gaps'))
        need(coverage['state'] in MISSING | {'included'}, 'invalid coverage state')
        strings(coverage['refs']); text(coverage['reason'])
        need(isinstance(coverage['gaps'], list), 'invalid coverage gaps')
        for gap in coverage['gaps']:
            fields(gap, ('state', 'description'))
            need(gap['state'] in MISSING, 'invalid gap state'); text(gap['description'])
        need(all(ref in entries for ref in coverage['refs']), 'coverage dependency missing')
        need(bool(coverage['refs']) == (coverage['state'] == 'included'), 'coverage state/ref mismatch')
    for slot, ref in m['current'].items():
        category = ('directions' if slot.startswith('direction:') else
                    'representations' if slot.startswith('representation:') else slot)
        if category in CATEGORIES:
            need(ref in m['coverage'][category]['refs'], 'current authority missing from category coverage: ' + slot)
        if category in {'map', 'directions', 'strategy', 'campaign', 'week_plan', 'itinerary',
                        'continuity', 'job_ledger', 'mitigation_ledger'}:
            need(entries[ref]['role'] == category, 'current slot role mismatch: ' + slot)
    need(m['current']['continuity'] in m['coverage']['continuity']['refs'], 'continuity coverage mismatch')
    aliases = {}
    for es in entities.values():
        e = entries[heads[es[0]['entity_id']][0]]
        if e['role'] == 'opportunity':
            for alias in e['data']['aliases']:
                key = alias.strip().casefold()
                need(key not in aliases or aliases[key] == e['entity_id'], 'opportunity alias collision: ' + alias)
                aliases[key] = e['entity_id']
    if career:
        validate_presentation(m, files, paths - set(NAV_PATHS))
    return m


NAV_PATHS = ('files/00_INDEX.html', 'files/00_README.txt')
UUID_STEM = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)
DEFAULT_NAMES = {'map': '14_WAYFINDER_MAP', 'continuity': '16_CONTINUITY',
                 'job_ledger': 'JobHunt-ledger', 'mitigation_ledger': 'Mitigation-ledger'}

def navigation_bytes(m):
    entries = {e['id']: e for e in m['artifacts'] + m['records']}
    selected = {}
    for slot, ref in sorted(m['current'].items()):
        selected.setdefault(ref, []).append(slot)
    parent_ids = {p for e in entries.values() for p in e['parents']}
    def link(a):
        return '<a href="' + quote(a['path'][6:], safe='/') + '">' + html.escape(a['path'][6:]) + '</a>'
    current = []
    readme = [m['user']['label'] + ' - CAREER PACKAGE', '',
              'Open 00_INDEX.html for clickable navigation.',
              'Scope: career state and relevant supporting material only.',
              'Package revision: ' + str(m['revision']), 'Package ID: ' + m['package_id'], '',
              'CURRENT SELECTIONS (authority comes from manifest.current)']
    for slot, ref in sorted(m['current'].items()):
        e = entries[ref]
        target = e.get('path', 'manifest.json record ' + ref)
        readme.append(slot + ': ' + target + ' [revision ' + str(e['revision']) + '; ' + e['status'] + ']')
        rendered = link(e) if 'path' in e else '<a href="../manifest.json">Structured record ' + html.escape(ref) + '</a>'
        current.append('<li>' + html.escape(slot) + ': ' + rendered + ' (revision ' + str(e['revision']) + '; ' + html.escape(e['status']) + ')</li>')
    rows = []
    for a in sorted(m['artifacts'], key=lambda a: (a['path'].casefold(), a['id'])):
        state = ('CURRENT: ' + ', '.join(selected[a['id']]) if a['id'] in selected else
                 'HISTORICAL' if a['id'] in parent_ids or a['status'] in ('archived', 'superseded') else 'UNSELECTED: ' + a['status'])
        rows.append('<tr><td>' + link(a) + '</td><td>' + html.escape(state) + '</td><td>' + html.escape(a['role']) + '</td><td>' + str(a['revision']) + '</td><td>' + html.escape(a['id']) + '</td></tr>')
    readme.extend(['', 'FOLDERS', 'Numbered career documents: familiar working files; numbering does not select authority.',
                   'history/: superseded versions and retained career provenance.',
                   'ledgers/: exact ledgers, appends, workbooks and relevant receipts.',
                   'supporting/: relevant career sources and formatting material.', '',
                   'Resume from the current continuity selection above.',
                   'The index is a derived view; manifest.json owns IDs, lineage, coverage and current selections.',
                   'A current selection can still be draft or provisional. Export is not submission.', '', 'COVERAGE AND GAPS'])
    gaps = []
    for category, c in sorted(m['coverage'].items()):
        line = category + ': ' + c['state'] + ' - ' + c['reason']
        readme.append(line); gaps.append('<li>' + html.escape(line) + '</li>')
        for gap in c['gaps']:
            line = gap['state'] + ': ' + gap['description']
            readme.append('  ' + line); gaps.append('<li>' + html.escape(line) + '</li>')
    page = ('<!doctype html><html lang="en"><meta charset="utf-8"><title>' + html.escape(m['user']['label']) + ' - career package</title>'
            '<style>body{font:16px/1.5 system-ui;max-width:1100px;margin:32px auto;padding:20px;color:#183044;background:#faf8f2}td,th{padding:8px;text-align:left;border-bottom:1px solid #ddd;overflow-wrap:anywhere}table{width:100%}a{color:#18578b}</style>'
            '<h1>' + html.escape(m['user']['label']) + ': career package</h1><p><a href="00_README.txt">Read me</a> · <a href="../manifest.json">Structured manifest</a></p>'
            '<h2>Current selections</h2><ul>' + ''.join(current) + '</ul><h2>Files</h2>'
            '<p>Current selection and authored status are separate. Historical files remain evidence, not competing current versions.</p>'
            '<table><tr><th>File</th><th>Selection</th><th>Kind</th><th>Revision</th><th>Version ID</th></tr>' + ''.join(rows) + '</table>'
            '<h2>Coverage and gaps</h2><ul>' + ''.join(gaps) + '</ul></html>')
    return {NAV_PATHS[0]: page.encode('utf-8'), NAV_PATHS[1]: ('\n'.join(readme) + '\n').encode('utf-8')}

def attach_navigation(m):
    m = copy.deepcopy(m)
    m['schema_version'] = CAREER_VERSION
    m['compatibility'] = {'required_features': ['wps-1.1', 'career-layout-1']}
    nav = navigation_bytes(m)
    m['presentation'] = {'profile': 'career-layout-1', 'files': {
        name: {'bytes': len(raw), 'sha256': digest(raw)} for name, raw in nav.items()}}
    return seal(m), nav

def validate_presentation(m, files, artifact_paths):
    fields(m['presentation'], ('profile', 'files'))
    need(m['presentation']['profile'] == 'career-layout-1', 'unsupported presentation profile')
    fields(m['presentation']['files'], NAV_PATHS)
    expected = navigation_bytes(m)
    for name in NAV_PATHS:
        need(name not in artifact_paths, 'navigation path is reserved')
        item = m['presentation']['files'][name]; fields(item, ('bytes', 'sha256'))
        need(files.get(name) == expected[name], 'missing or stale navigation: ' + name)
        need(item == {'bytes': len(expected[name]), 'sha256': digest(expected[name])}, 'navigation integrity mismatch')
    selected = set(m['current'].values())
    parents = {p for e in m['artifacts'] + m['records'] for p in e['parents']}
    for a in m['artifacts']:
        path = PurePosixPath(a['path'])
        need(len(path.parts) == 2 or (len(path.parts) == 3 and path.parts[1] in ('history', 'ledgers', 'supporting')), 'invalid career folder layout')
        if a['id'] in selected:
            need(len(path.parts) == 2 or path.parts[1] == 'ledgers', 'current authority hidden in supporting/history')
        if a['id'] in parents:
            need(len(path.parts) == 3 and path.parts[1] in ('history', 'ledgers'), 'historical version must be separated')
        need(a['role'] != 'system_archive', 'system machinery belongs in a separate recovery archive')
        need(PurePosixPath(a['path']).suffix.lower() != '.zip', 'nested ZIP belongs outside the career package')
        need(not UUID_STEM.fullmatch(PurePosixPath(a['path']).stem), 'recognizable filename required')

def career_layout(m, files, names=None):
    """Relocate exact payload bytes. Names map version/entity UUIDs to reviewed basenames.

    Scope is reviewed by Wayfinder; this function neither classifies prose nor
    deletes unrelated payloads. A contaminated ancestor needs an authorized root.
    """
    m = copy.deepcopy(m); names = names or {}
    expected_paths = {a['path'] for a in m['artifacts']}
    if m['schema_version'] == CAREER_VERSION:
        expected_paths |= set(NAV_PATHS)
    need(set(files) == expected_paths, 'unlisted or missing source payload; scope repair must be explicit')
    need(isinstance(names, dict), 'names must map entry/entity IDs to basenames')
    known = {a[k] for a in m['artifacts'] for k in ('id', 'entity_id')}
    need(set(names) <= known, 'unknown naming identity')
    parents = {p for e in m['artifacts'] + m['records'] for p in e['parents']}
    selected = set(m['current'].values())
    used = {p.casefold() for p in NAV_PATHS}; out = {}
    # Current selections claim their familiar names first, independent of array order.
    for a in sorted(m['artifacts'], key=lambda a: (a['id'] not in selected, a['id'])):
        old = a['path']; base = names.get(a['id'], names.get(a['entity_id'], PurePosixPath(old).name))
        text(base)
        need(PurePosixPath(base).name == base and '/' not in base, 'name must be a basename')
        if UUID_STEM.fullmatch(PurePosixPath(base).stem):
            need(a['role'] in DEFAULT_NAMES, 'supply a recognizable name for ' + a['id'])
            base = DEFAULT_NAMES[a['role']] + PurePosixPath(base).suffix
        need(base not in ('.', '..'), 'invalid basename')
        historical = a['id'] not in selected and (a['id'] in parents or a['status'] in ('archived', 'superseded') or old.startswith('files/history/'))
        if a['role'] in ('job_ledger', 'mitigation_ledger', 'workbook') or old.startswith('files/ledgers/'):
            folder = 'files/ledgers/'
        elif historical or base in ('00_INDEX.html', '00_README.txt'):
            folder = 'files/history/'
        elif a['id'] in selected or re.match(r'^\d{2}_', base):
            folder = 'files/'
        else:
            folder = 'files/supporting/'
        path = safe_path(folder + base)
        if path.casefold() in used:
            q = PurePosixPath(base)
            path = safe_path(folder + q.stem + '__r' + str(a['revision']) + '_' + a['id'] + q.suffix)
        need(path.casefold() not in used, 'unresolved presentation collision')
        used.add(path.casefold()); out[path] = files[old]; a['path'] = path
    m, nav = attach_navigation(m); out.update(nav)
    validate(m, out)
    return m, out

def write_career_bundle(m, files, output, names=None):
    m, files = career_layout(m, files, names)
    return write_bundle(m, files, output)

def merge_storage(m, files):
    # Internal merge-only addresses eliminate presentation collisions. Exact data
    # and metadata remain immutable; canonical layout is regenerated afterwards.
    m = copy.deepcopy(m); out = {}
    for a in m['artifacts']:
        old = a['path']; a['path'] = 'files/' + a['id'] + '.payload'
        out[a['path']] = files[old]
    return m, out

def merge_names(left, right):
    names = {}
    # Caller supplies original snapshots, preserving reviewed recognizable names.
    for m in (left, right):
        for a in m['artifacts']:
            base = PurePosixPath(a['path']).name
            if not UUID_STEM.fullmatch(PurePosixPath(base).stem):
                if a['id'] in names:
                    need(names[a['id']] == base, 'conflicting export names; reconcile explicitly')
                names[a['id']] = base
    return names

def read_bundle(path):
    path = Path(path)
    files = {}
    if path.is_dir():
        candidates = list(path.rglob('*'))
        need(not any(p.is_symlink() for p in candidates), 'symlinks not permitted')
        ordinary = [p for p in candidates if p.is_file()]
        need(len(ordinary) <= MAX_FILES + 1, 'too many files')
        need(sum(p.stat().st_size for p in ordinary) <= LIMIT + MANIFEST_LIMIT, 'bundle too large')
        for p in ordinary:
            name = safe_path(p.relative_to(path).as_posix())
            files[name] = p.read_bytes()
    else:
        need(path.stat().st_size <= LIMIT + MANIFEST_LIMIT, 'archive too large')
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                need(len(infos) <= MAX_FILES + 1, 'too many ZIP entries')
                need(sum(i.file_size for i in infos) <= LIMIT + MANIFEST_LIMIT, 'expanded archive too large')
                folded = set()
                for i in infos:
                    name = safe_path(i.filename)
                    need(name.casefold() not in folded, 'duplicate ZIP path')
                    folded.add(name.casefold())
                    mode = stat.S_IFMT(i.external_attr >> 16)
                    need(not i.is_dir() and mode in (0, stat.S_IFREG) and not i.flag_bits & 1, 'nonordinary/encrypted ZIP entry')
                    need(i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), 'unsupported ZIP compression')
                    files[name] = archive.read(i)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise StateError('invalid ZIP: ' + str(exc)) from exc
    raw = files.pop('manifest.json', None)
    need(raw is not None and len(raw) <= MANIFEST_LIMIT, 'manifest missing/too large')
    manifest = strict_json(raw)
    validate(manifest, files)
    return manifest, files

def write_bundle(m, files, output):
    m = seal(m); validate(m, files)
    output = Path(output)
    need(not output.exists(), 'output already exists: ' + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.wps-', dir=output.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in [('manifest.json', canonical(m) + b'\n'), *sorted(files.items())]:
                    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100600 << 16
                    archive.writestr(info, raw)
            stream.flush(); os.fsync(stream.fileno())
        read_bundle(tmp)
        os.link(tmp, output)  # exclusive publication, no overwrite race
    finally:
        Path(tmp).unlink(missing_ok=True)
    return m

def pack_folder(folder, output):
    folder = Path(folder)
    raw = (folder / 'manifest.json').read_bytes()
    need(len(raw) <= MANIFEST_LIMIT, 'manifest too large')
    m = strict_json(raw)
    files = {}
    need(len(m['artifacts']) <= MAX_FILES, 'too many artifacts')
    total = 0
    for a in m['artifacts']:
        path = safe_path(a['path']); p = folder / path
        need(not p.is_symlink() and p.resolve().is_relative_to(folder.resolve()), 'unsafe source file')
        need(p.stat().st_size <= LIMIT, 'source too large')
        total += p.stat().st_size
        need(total <= LIMIT, 'payload exceeds supported limit')
        files[path] = p.read_bytes()
        a['bytes'] = len(files[path]); a['sha256'] = digest(files[path])
    if m['schema_version'] == CAREER_VERSION:
        for name in m['presentation']['files']:
            p = folder / safe_path(name)
            need(not p.is_symlink() and p.resolve().is_relative_to(folder.resolve()), 'unsafe navigation file')
            files[name] = p.read_bytes()
        m, nav = attach_navigation(m)
        files.update(nav)
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    need(actual == set(files) | {'manifest.json'}, 'unlisted source files')
    need(not any(p.is_symlink() for p in folder.rglob('*')), 'symlink in source')
    return write_bundle(m, files, output)

def unpack_bundle(source, destination):
    m, files = read_bundle(source)
    destination = Path(destination)
    need(not destination.exists(), 'destination already exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='.wps-', dir=destination.parent))
    try:
        for name, raw in [('manifest.json', canonical(m) + b'\n'), *files.items()]:
            p = tmp / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(raw)
        os.rename(tmp, destination)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
    return m

def extend_history(parents):
    out = {}
    for m in parents:
        for h in [*m['history'], descriptor(m)]:
            need(h['package_id'] not in out or out[h['package_id']] == h, 'conflicting package history')
            out[h['package_id']] = h
    return sorted(out.values(), key=lambda h: (h['revision'], h['package_id']))

def next_manifest(m, generation=10):
    out = copy.deepcopy(m)
    out.update(package_id=str(uuid.uuid4()), revision=m['revision'] + 1,
               parents=[m['package_id']], history=extend_history([m]),
               created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
               source_system={'generation': generation, 'producer': 'Art Ducko Wayfinder WPS'})
    return seal(out)

def retained(old, new):
    need(not (old['schema_version'] == CAREER_VERSION and new['schema_version'] == VERSION), 'cannot downgrade a career-layout lineage')
    for field in ('artifacts', 'records'):
        incoming = {e['id']: e for e in new[field]}
        for e in old[field]:
            candidate = incoming.get(e['id'])
            if field == 'artifacts' and new['schema_version'] == CAREER_VERSION and candidate is not None:
                candidate = {**candidate, 'path': e['path']}
            need(candidate == e, 'history loss/mutated entry: ' + e['id'])

def is_descendant(old, new):
    return descriptor(old) in new['history']

def import_bundle(source, store, user_id):
    m, files = read_bundle(source)
    uid(user_id); need(m['user']['id'] == user_id, 'user identity mismatch')
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True)
    lock = store / '.import-lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise StateError('another import holds the store lock; investigate interrupted writer before recovery') from exc
    try:
        os.close(fd)
        return _commit_import(m, files, store, user_id)
    finally:
        lock.unlink()

def _commit_import(m, files, store, user_id):
    store = Path(store); active = store / 'active.json'
    if active.exists():
        pointer = strict_json(active.read_bytes())
        fields(pointer, ('manifest_sha256', 'user_id'))
        need(isinstance(pointer['manifest_sha256'], str) and HEX.fullmatch(pointer['manifest_sha256']), 'invalid active pointer')
        need(pointer['user_id'] == user_id, 'active pointer user mismatch')
        old_path = store / (pointer['manifest_sha256'] + '.zip')
        old, _ = read_bundle(old_path)
        need(old['user']['id'] == user_id, 'active user identity mismatch')
        if old['manifest_sha256'] == m['manifest_sha256']:
            return {'status': 'unchanged', **resume(m)}
        if old['package_id'] == m['package_id']:
            raise StateError('same package ID with different content')
        if is_descendant(m, old):
            retained(m, old)
            return {'status': 'already_in_history', **resume(old)}
        need(is_descendant(old, m), 'divergent/unrelated packages; reconcile before import')
        retained(old, m)
    store.mkdir(parents=True, exist_ok=True)
    target = store / (m['manifest_sha256'] + '.zip')
    if target.exists():
        cached, _ = read_bundle(target)
        need(cached == m, 'cached snapshot differs')
    else:
        write_bundle(m, files, target)
    fd, name = tempfile.mkstemp(prefix='.active-', dir=store)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(canonical({'manifest_sha256': m['manifest_sha256'], 'user_id': user_id}) + b'\n')
            stream.flush(); os.fsync(stream.fileno())
        os.replace(name, active)
    finally:
        Path(name).unlink(missing_ok=True)
    return {'status': 'restored', **resume(m)}

def resume(m):
    entries = {e['id']: e for e in m['artifacts'] + m['records']}
    return {'user': m['user'], 'package_id': m['package_id'],
            'artifact_count': len(m['artifacts']), 'record_count': len(m['records']),
            'read_before_resume': {slot: entries[ref].get('path', 'record:' + ref) for slot, ref in m['current'].items()},
            'coverage': m['coverage'], 'external_actions': 'none'}

def merge_bundles(base_path, left_path, right_path, output):
    b, _ = read_bundle(base_path); l, lf = read_bundle(left_path); r, rf = read_bundle(right_path)
    career = CAREER_VERSION in (l['schema_version'], r['schema_version'])
    names = merge_names(l, r) if career else {}
    need(b['user']['id'] == l['user']['id'] == r['user']['id'], 'merge user mismatch')
    need(is_descendant(b, l) and is_descendant(b, r), 'supplied base is not a common ancestor')
    retained(b, l); retained(b, r)
    if career:
        l, lf = merge_storage(l, lf)
        r, rf = merge_storage(r, rf)
    m = copy.deepcopy(b)
    if career:
        m['schema_version'] = CAREER_VERSION
    def choose(base, left, right, label):
        if left == right: return copy.deepcopy(left)
        if left == base: return copy.deepcopy(right)
        if right == base: return copy.deepcopy(left)
        raise StateError('unresolved branch conflict: ' + label)
    m['user'] = choose(b['user'], l['user'], r['user'], 'user label')
    for field in ('artifacts', 'records'):
        union = {}
        for e in l[field] + r[field]:
            need(e['id'] not in union or union[e['id']] == e, 'same entry ID has different contents')
            union[e['id']] = e
        m[field] = sorted(union.values(), key=lambda e: e['id'])
    m['current'] = {}
    for slot in sorted(set(b['current']) | set(l['current']) | set(r['current'])):
        ref = choose(b['current'].get(slot), l['current'].get(slot), r['current'].get(slot), 'current.' + slot)
        if ref is not None: m['current'][slot] = ref
    m['coverage'] = {}
    for category in CATEGORIES:
        bc, lc, rc = (x['coverage'][category] for x in (b, l, r))
        # Independent additions to an included category are unioned; competing
        # omission decisions or revised explanations need human reconciliation.
        if lc['state'] == rc['state'] == 'included' and lc['reason'] == rc['reason'] and lc['gaps'] == rc['gaps']:
            m['coverage'][category] = {**lc, 'refs': sorted(set(lc['refs']) | set(rc['refs']))}
        else:
            m['coverage'][category] = choose(bc, lc, rc, 'coverage.' + category)
    files = dict(lf)
    for name, raw in rf.items():
        need(name not in files or files[name] == raw, 'payload path collision; preserve both under unique paths')
        files[name] = raw
    m.update(package_id=str(uuid.uuid4()), parents=sorted({l['package_id'], r['package_id']}),
             history=extend_history([l, r]), revision=1 + max(l['revision'], r['revision']),
             created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
             source_system={'generation': 10, 'producer': 'Art Ducko Wayfinder WPS merge'})
    if career:
        m, nav = attach_navigation(m)
        files.update(nav)
        return write_career_bundle(m, files, output, names)
    return write_bundle(m, files, output)

def initialize(folder, label, generation=10, user_id=None):
    folder = Path(folder); need(not folder.exists(), 'folder already exists')
    user_id = user_id or str(uuid.uuid4()); uid(user_id)
    artifact_id = str(uuid.uuid4())
    raw = ('# Continuity\n\nIncomplete initial state. Inventory supplied sources before making claims.\n'
           '\nCurrent understanding: not yet established.\nRecent corrections: unknown.\n'
           'Unresolved tensions: unknown.\nPending changes: source inventory and discovery.\n'
           'Paused work: unknown.\nNext action: inspect supplied sources.\n').encode()
    path = 'files/16_CONTINUITY.md'
    m = {'format': FORMAT, 'schema_version': VERSION, 'kind': 'full',
         'package_id': str(uuid.uuid4()), 'revision': 1,
         'created_at': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
         'source_system': {'generation': generation, 'producer': 'Art Ducko Wayfinder WPS'},
         'user': {'id': user_id, 'label': label}, 'parents': [], 'history': [],
         'compatibility': {'required_features': ['wps-1.0']},
         'artifacts': [{'id': artifact_id, 'entity_id': str(uuid.uuid4()), 'revision': 1,
            'role': 'continuity', 'status': 'provisional', 'parents': [], 'refs': [],
            'path': path, 'media_type': 'text/markdown', 'bytes': len(raw), 'sha256': digest(raw)}],
         'records': [], 'current': {'continuity': artifact_id},
         'coverage': {c: {'state': 'unknown', 'refs': [], 'reason': 'Not inventoried yet.', 'gaps': []} for c in CATEGORIES}}
    m['coverage']['continuity'] = {'state': 'included', 'refs': [artifact_id], 'reason': 'Initial provisional continuity.', 'gaps': []}
    m = seal(m); validate(m, {path: raw})
    (folder / 'files').mkdir(parents=True)
    (folder / path).write_bytes(raw)
    (folder / 'manifest.json').write_bytes(canonical(m) + b'\n')
    return m

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('init'); p.add_argument('folder'); p.add_argument('--label', required=True); p.add_argument('--user-id'); p.add_argument('--generation', type=int, choices=(7, 8, 9, 10), default=10)
    for name in ('validate', 'inspect'):
        p = sub.add_parser(name); p.add_argument('source')
    p = sub.add_parser('pack'); p.add_argument('folder'); p.add_argument('output')
    p = sub.add_parser('unpack'); p.add_argument('source'); p.add_argument('folder')
    p = sub.add_parser('fork'); p.add_argument('source'); p.add_argument('folder'); p.add_argument('--generation', type=int, choices=(7, 8, 9, 10), default=10)
    p = sub.add_parser('import'); p.add_argument('source'); p.add_argument('store'); p.add_argument('--user-id', required=True)
    p = sub.add_parser('export'); p.add_argument('store'); p.add_argument('output'); p.add_argument('--names')
    p = sub.add_parser('present'); p.add_argument('source'); p.add_argument('output'); p.add_argument('--names')
    p = sub.add_parser('merge'); p.add_argument('base'); p.add_argument('left'); p.add_argument('right'); p.add_argument('output')
    args = parser.parse_args(argv)
    try:
        if args.command == 'init': result = resume(initialize(args.folder, args.label, args.generation, args.user_id))
        elif args.command in ('validate', 'inspect'):
            m, _ = read_bundle(args.source); result = {'status': 'valid', **resume(m)}
        elif args.command == 'pack': result = resume(pack_folder(args.folder, args.output))
        elif args.command == 'unpack': result = resume(unpack_bundle(args.source, args.folder))
        elif args.command == 'fork':
            m = unpack_bundle(args.source, args.folder)
            m = next_manifest(m, args.generation)
            if m['schema_version'] == CAREER_VERSION:
                m, navigation = attach_navigation(m)
                for name, raw in navigation.items():
                    (Path(args.folder) / name).write_bytes(raw)
            (Path(args.folder) / 'manifest.json').write_bytes(canonical(m) + b'\n')
            result = resume(m)
        elif args.command == 'import': result = import_bundle(args.source, args.store, args.user_id)
        elif args.command == 'export':
            pointer = strict_json((Path(args.store) / 'active.json').read_bytes())
            m, files = read_bundle(Path(args.store) / (pointer['manifest_sha256'] + '.zip'))
            names = strict_json(Path(args.names).read_bytes()) if args.names else {}
            result = resume(write_career_bundle(next_manifest(m), files, args.output, names))
        elif args.command == 'present':
            m, files = read_bundle(args.source)
            names = strict_json(Path(args.names).read_bytes()) if args.names else {}
            result = resume(write_career_bundle(next_manifest(m), files, args.output, names))
        elif args.command == 'merge': result = resume(merge_bundles(args.base, args.left, args.right, args.output))
        print(json.dumps(result, ensure_ascii=False, indent=2)); return 0
    except (StateError, OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        print(json.dumps({'status': 'held', 'error': str(exc), 'active_state_changed': False}), file=sys.stderr)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
