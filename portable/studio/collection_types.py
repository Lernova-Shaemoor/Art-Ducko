"""Validate personal Studio definitions and their declared procedure dependencies."""
import re


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


FIELDS = {
    'style': ('image-form marks edges value color hierarchy texture finish avoid',
              'ground shape-fill light-shadow complex-form geometry focal supporting peripheral atmosphere'),
    'logic': ('construction proportion major-masses abstraction recognition avoid',
              'ontology shape-language form-relationships human-face eyes nose-mouth human-anatomy hair-fibrous '
              'extremities non-human objects-architecture natural-forms asymmetry simplification'),
}


FAMILIES = {
    'style': {'drw': 'Drawing', 'ink': 'Ink', 'gfx': 'Graphic', 'pnt': 'Painting', 'pho': 'Photography'},
    'logic': {'ill': 'Illustration', 'str': 'Structural', 'mat': 'Material', 'fig': 'Figure'},
}


def visual(row, *, new=False):
    kind = row['kind']
    lines = row['value']['definition'].strip().splitlines()
    prefix = '%' if kind == 'style' else '#'
    require(len(lines) > 7 and lines[0] == 'BEGIN VISUAL DEFINITION' and lines[-1] == 'END VISUAL DEFINITION',
            'complete delimited visual definition required')
    require(lines[1].startswith('token: ') and lines[2] == 'class: ' + kind, 'invalid visual header')
    token = lines[1][len('token: '):]
    match = re.fullmatch(prefix + r'([a-z]{3})_[a-z0-9]+', token)
    if match and match[1] in FAMILIES[kind]:
        family = FAMILIES[kind][match[1]]
        label = 'display_name: ' + family + ' — '
        require(lines[3].startswith(label) and lines[3][len(label):].strip(), 'invalid visual display name')
        alias_index = 4
    else:
        # Previously saved revisions keep their exact bytes and selectors.
        require(not new and re.fullmatch(prefix + kind + r'_[a-z0-9]+(?:_[a-z0-9]+)*', token),
                'visual definition needs a canonical family selector')
        alias_index = 3
    alias = lines[alias_index].removeprefix('short_alias: ')
    require(re.fullmatch(prefix + r'[a-z0-9]{2,6}', alias) and lines[alias_index] == 'short_alias: ' + alias
            and row['aliases'] == [token, alias] and lines[alias_index + 1:alias_index + 3] ==
            ['legacy_aliases: none', 'rules:'], 'invalid visual header or aliases')
    required, optional = (set(fields.split()) for fields in FIELDS[kind])
    found = set()
    for line in lines[alias_index + 3:-1]:
        match = re.fullmatch(r'- ([a-z-]+): (.+)', line)
        require(match and match[2].strip() and match[1] in required | optional and match[1] not in found,
                'invalid or duplicate visual rule')
        found.add(match[1])
    require(required <= found, 'missing required visual rules')


def validate_new(row, catalogue):
    if row['kind'] in FIELDS:
        visual(row, new=True)


def invocations(row):
    if row['kind'] == 'skill':
        return [step['operation'] for step in row['value']['steps']]
    if row['kind'] == 'workflow':
        return row['value']['invocations']
    return []


def validate(row, catalogue):
    kind, value = row['kind'], row['value']
    if kind in FIELDS:
        visual(row)
        return
    if kind == 'workflow':
        # Keep the editor's complete text, including ordinary reasoning, operands, branches and gaps.
        # Only resolved procedure invocations appear in the separately reviewed dependency list.
        require('art-ducko.studio-workflow/v1' in value['artifact'], 'expected a Studio workflow artifact')
    elif kind == 'skill':
        require(value['steps'] and all(isinstance(step, dict) and set(step) == {'operation', 'instructions'}
                and isinstance(step['instructions'], str) and step['instructions'].strip()
                and isinstance(step['operation'], str) for step in value['steps']),
                'a skill step needs an operation and instructions')
    for target in invocations(row):
        require(target in row['requires'], 'invocations require a declared procedure dependency')
        if target in catalogue.builtin:
            require(catalogue.base['records'][catalogue.builtin[target]]['kind'] in ('skill', 'workflow'),
                    'operation is not a runnable procedure')


def validate_catalogue(selectors, catalogue):
    """Studio reserves a visual name across its style and logic prefixes."""
    names = {alias[1:].casefold() for alias in catalogue.builtin if alias.startswith(('%', '#'))}
    for alias in selectors:
        if alias.startswith(('%', '#')):
            name = alias[1:].casefold()
            require(name not in names, 'visual name collision: ' + alias)
            names.add(name)


def validate_selection(row, items, selectors, catalogue):
    for target in invocations(row):
        if target not in catalogue.builtin:
            require(target in selectors and items[selectors[target]]['kind'] in ('skill', 'workflow'),
                    'invocation must resolve to an installed or selected procedure')
