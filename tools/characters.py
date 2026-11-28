"""Compile role-independent Markdown character files and their explicit source excerpts."""
from dataclasses import dataclass
import re

from loader import parse, require


SLUG = r'[a-z][a-z0-9_-]*'
KEY = r'[a-z][a-z0-9_.-]*'
REFERENCE = re.compile(r'\{\{character:(' + SLUG + ')#(' + KEY + r')\}\}')
REGISTER = re.compile(r'\{\{voice:(' + SLUG + ')#(' + KEY + r')\}\}')
PART = re.compile(r'<!-- (part|scoped-part): (' + KEY + r') -->')
ARTIST_FIELDS = ('Hair color', 'Eye color', 'Skin color', 'Ethnicity', 'Symmetry', 'Notable features')
CAST_SELECTORS = ('character:', 'persona:', 'voice:', 'voice-alias:')
SECTIONS = ('Identity', 'Physical description', 'Measurements and fit', 'Wardrobe',
            'History and relationships', 'Tastes and habits', 'Voice and behavior')


def validate_bindings(bindings):
    require(type(bindings) is dict and
            bindings.keys() <= {'voice', 'system', 'ensemble', 'guests', 'references', 'voice_on_entry'},
            'invalid character role fields')
    if 'voice_on_entry' in bindings:
        require(type(bindings['voice_on_entry']) is bool and 'voice' in bindings,
                'voice_on_entry requires a bound voice and a boolean')
    for role, value in bindings.items():
        if role == 'voice_on_entry':
            continue
        slugs = [value] if role == 'voice' else value
        require(type(slugs) is list and all(type(slug) is str and re.fullmatch(SLUG, slug)
                for slug in slugs) and len(set(slugs)) == len(slugs), 'invalid character binding: ' + role)
    return bindings


@dataclass
class Character:
    slug: str
    name: str
    aliases: list
    human: bool
    text: str
    parts: dict

    def module(self):
        identity = 'character.' + self.slug
        record = dict(id=identity, kind='rule', requires=['rule.character-age'] if self.human else [],
                      text=self.text, selectors=['character:' + self.slug], description=self.name)
        return dict(id=identity, title=self.name, description=self.name, related=[],
                    bundles={'default': [identity]}, records={identity: record}, resources=[], resource_paths={},
                    character_aliases=self.aliases)


def read_character(root, slug, source):
    require(type(slug) is str and re.fullmatch(SLUG, slug), 'invalid character ID')
    path = source(root, 'characters/' + slug + '.md')
    lines = path.read_bytes().decode('utf-8').splitlines(keepends=True)
    require(lines and re.fullmatch(r'# ([^#\n].*)', lines[0].rstrip('\n')), 'character title: ' + slug)
    name = lines[0][2:].strip()
    require(name, 'empty character name: ' + slug)
    i = 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    match = re.fullmatch(r'<!-- character: (\{.*\}) -->', lines[i].rstrip('\n')) if i < len(lines) else None
    require(match, 'missing character metadata: ' + slug)
    metadata = parse(match[1])
    require(type(metadata) is dict and set(metadata) == {'aliases', 'human'} and
            type(metadata['human']) is bool, 'invalid character metadata: ' + slug)
    aliases = metadata['aliases']
    require(type(aliases) is list and all(type(a) is str and a.strip() == a and a for a in aliases)
            and len({a.casefold() for a in [name, *aliases]}) == len(aliases) + 1,
            'invalid character aliases: ' + slug)

    public, parts, sections = [lines[0]], {}, {}
    physical = []
    heading = None
    i += 1
    while i < len(lines):
        line = lines[i]
        i += 1
        token = line.rstrip('\n')
        marker = PART.fullmatch(token)
        if marker:
            kind, key = marker.groups()
            require(key not in parts, 'duplicate character part: ' + slug + '#' + key)
            start = i
            while i < len(lines) and lines[i].rstrip('\n') != '<!-- /part -->':
                require(not PART.fullmatch(lines[i].rstrip('\n')), 'nested character part: ' + slug)
                i += 1
            require(i < len(lines), 'unclosed character part: ' + slug + '#' + key)
            body = ''.join(lines[start:i]).removesuffix('\n')
            require(body.strip(), 'empty character part: ' + slug + '#' + key)
            parts[key] = body
            i += 1
            if kind == 'scoped-part':
                continue
            line = body + '\n'
        else:
            require(not re.match(r'\s*<!--\s*(?:/?part\b|scoped-part\b|character:)', token),
                    'invalid character marker: ' + slug)
            if token.startswith('## '):
                heading = token[3:].strip()
                require(heading and heading not in sections, 'duplicate character heading: ' + slug + '/' + heading)
                sections[heading] = False
                public.append(line)
                continue
        if heading is not None and line.strip():
            sections[heading] = True
        public.append(line)
        if heading == 'Physical description':
            physical.append(line)
    require(all(sections.get(h) for h in SECTIONS), 'missing or empty character section: ' + slug)
    fields = set()
    for line in ''.join(physical).splitlines():
        bullet = re.fullmatch(r'[-*+] +([^:]+):(.*)', line)
        if bullet and bullet[1] in ARTIST_FIELDS:
            label, value = bullet.groups()
            require(label not in fields, f'duplicate physical description field: {slug}/{label}')
            require(value.strip(), f'empty physical description field: {slug}/{label}')
            fields.add(label)
    missing = [label for label in ARTIST_FIELDS if label not in fields]
    require(not missing, 'missing public physical description fields: ' + slug + '/' + ', '.join(missing))
    return Character(slug, name, aliases, metadata['human'], ''.join(public).rstrip() + '\n', parts)


def expand_parts(text, character):
    def replace(match):
        slug, key = match.groups()
        parts = character(slug).parts
        require(key in parts, 'unknown character part: ' + slug + '#' + key)
        return parts[key]
    require('{{character:' not in REFERENCE.sub('', text), 'invalid character part reference')
    return REFERENCE.sub(replace, text)


def bind_project(manifest, character):
    roles = validate_bindings(manifest['characters'])
    slugs = [slug for role, value in roles.items() if role != 'voice_on_entry'
             for slug in ([value] if role == 'voice' else value)]
    people = [character(slug) for slug in dict.fromkeys(slugs)]
    modules = ['character.' + person.slug for person in people]
    if any(person.human for person in people):
        modules.append('cast.chronology')
    manifest['modules'] = list(dict.fromkeys([*manifest['modules'], *modules]))
    ensemble = ['persona:' + slug for slug in roles.get('ensemble', [])]
    activation = list(manifest.get('activation', []))
    if 'voice' in roles:
        manifest['voice'] = character(roles['voice']).name
        if roles.get('voice_on_entry', True):
            activation.append('character:' + roles['voice'])
    manifest['activation'] = list(dict.fromkeys([*activation, *ensemble]))
    manifest['opening'] = list(dict.fromkeys([*manifest['opening'], *ensemble]))


def role_selectors(manifest, module, record):
    """Route a role to a stable compiled record without changing its content hash."""
    selectors = record['selectors']
    if 'characters' not in manifest:
        return selectors
    roles = manifest['characters']
    if 'character_aliases' in module:
        slug = module['id'].removeprefix('character.')
        selectors = list(selectors)
        if slug in roles.get('system', []):
            selectors.append('voice:' + record['description'])
            selectors.extend('voice-alias:' + alias for alias in module['character_aliases'])
        if slug in roles.get('ensemble', []) or slug in roles.get('references', []):
            selectors.append('persona:' + slug)
        return selectors

    # Retained native IDs stay available for old save states and qualified lookup.
    # Once an adapter requires a card, the project bindings own its public roles.
    dependencies = [key.removeprefix('character.') for key in record['requires'] if key.startswith('character.')]
    if dependencies:
        active_personas = {*roles.get('ensemble', []), *roles.get('references', [])}
        return [s for s in selectors if not s.startswith(('voice:', 'voice-alias:')) and
                not any(s == 'persona:' + slug and slug in active_personas for slug in dependencies)]
    return selectors


def project_entry(template, manifest, character):
    """Render an explicitly project-bound register. A different person supplies their own voice."""
    voice = manifest.get('characters', {}).get('voice')
    default = 'Use the voice configured for this project.'
    def replace(match):
        slug, key = match.groups()
        if slug != voice:
            return default
        return expand_parts('{{character:' + slug + '#' + key + '}}', character)
    require('{{voice:' not in REGISTER.sub('', template), 'invalid project voice part')
    return REGISTER.sub(replace, template).replace('{{project-voice}}', manifest['voice'])


def service_entry(text):
    """Remove the generated area-speaking register and its immediately following examples."""
    return re.sub(r'(?ms)^## Working voice\n.*?(?=^## |\Z)(?:^## Examples\n.*?(?=^## |\Z))?', '', text)


def specialize_entries(modules, projects, templates, character, service_owners):
    """Share a native library unless two owners configure different entry projections."""
    variants = {}
    # Assign the operational definition its native module name even when also cast as an
    # area, so a Chat local call and its isolated worker address the same stable record.
    for owner in sorted(projects, key=lambda key: key not in service_owners):
        manifest = projects[owner]
        service = owner in service_owners
        roles = manifest.get('characters', {})
        for position, name in enumerate(manifest['modules']):
            if name not in templates:
                continue
            rendered = []
            for identity, source in templates[name].items():
                template = source['text']
                entry = identity == manifest['entry']
                if service:
                    text = source.get('service_text')
                    if text is None:
                        text = service_entry(template) if entry else template
                    text = REGISTER.sub('', text).replace('Voice: {{project-voice}}.', '').replace(
                        '{{project-voice}}', 'the service')
                else:
                    text = project_entry(template, manifest, character)
                if '{{character:' in text:
                    text = expand_parts(text, character)
                omitted = {dep for slug, subset in source.get('voice_dependencies', {}).items() for dep in subset
                           if slug != roles.get('voice')}
                if service and entry:
                    omitted.add('rule.character-age')
                selected = source.get('service_requires', source['requires']) if service else source['requires']
                requires = [dep for dep in selected if dep not in omitted]
                if not service:
                    requires.extend('character.' + slug for slug in source.get('character_dependencies', []))
                rendered.append((identity, text, tuple(requires)))
                if (identity == manifest['entry'] and 'voice' in roles
                        and not roles.get('voice_on_entry', True)
                        and not any(m[1] == roles['voice'] for m in REGISTER.finditer(template))):
                    selector = 'character:' + roles['voice']
                    if selector not in manifest['activation']:
                        manifest['activation'].append(selector)

            edition = tuple(rendered)
            editions = variants.setdefault(name, {})
            if edition not in editions:
                prefix = 'binding.service.' if service else 'binding.'
                target = prefix + manifest['id'] + '.' + name if editions else name
                if editions:
                    require(target not in modules, 'project-specific module name collision: ' + target)
                original = modules[name]
                records = dict(original['records'])
                for identity, text, requires in edition:
                    records[identity] = {**records[identity], 'text': text, 'requires': list(requires)}
                modules[target] = {**original, 'id': target, 'records': records}
                editions[edition] = target
            manifest['modules'][position] = editions[edition]
