"""Validate a workspace Lounge roster and compose its opening."""
import re


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(row, catalogue):
    v = row['value']
    members = v['members']
    require(members, 'roster needs a member')
    ids, labels = set(), set()
    for member in members:
        require(isinstance(member, dict), 'invalid roster member')
        if set(member) == {'installed'}:
            ref = member['installed']
            require(isinstance(ref, str) and ref.startswith('persona:') and ref in catalogue.reader._metadata(catalogue.scope)['activation'],
                    'unknown installed resident')
            name = ref.split(':', 1)[1]
            ident = ref
        else:
            require(set(member) == {'id', 'name', 'portrayal', 'voice'} and
                    all(isinstance(s, str) and s.strip() for s in member.values())
                    and re.fullmatch(r'[a-z][a-z0-9_-]*', member['id']), 'incomplete personal portrayal')
            name, ident = member['name'], 'personal:' + member['id']
        require(ident not in ids and name.casefold() not in labels, 'duplicate resident identity or name')
        ids.add(ident)
        labels.add(name.casefold())
    for rel in v['relationships']:
        require(isinstance(rel, dict) and set(rel) == {'participants', 'known_to', 'fact'}
                and isinstance(rel['fact'], str) and rel['fact'].strip(), 'invalid relationship')
        for field in ('participants', 'known_to'):
            require(isinstance(rel[field], list) and all(isinstance(p, str) and p in ids for p in rel[field])
                    and len(set(rel[field])) == len(rel[field]), 'unknown or repeated participant')
        require(rel['participants'], 'relationship needs a participant')


def opening(row, plan, catalogue):
    seats = row['value']['members']
    installed = [m['installed'] for m in seats if 'installed' in m]
    for key in ('activation', 'opening'):
        plan[key] = [s for s in plan[key] if not s.startswith('persona:')] + installed
    plan['roster'] = seats
    plan['relationships'] = row['value']['relationships']
    plan['artifact_references'] = row['value']['artifacts']
