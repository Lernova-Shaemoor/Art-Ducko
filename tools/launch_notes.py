"""Generate Work installation instructions from the verified apps in a release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from build_release import package_path
from build import repository_spec, spec_roster

from loader import Reader, require


def instructions(repository, tag, commit, app):
    return (
        f"On the first message in each new Work conversation, start {app} from {repository}.\n"
        f"Installed tag {tag}, commit {commit}. Use the authenticated GitHub connector to GET "
        f"/repos/{repository}/releases/tags/{tag}. Require that exact tag_name, a nonempty published_at, "
        "draft false and prerelease false. Through the same connection read the exact tag ref, peel "
        "annotated tags by object SHA and require the installed commit. If a check fails, stop before "
        f"boot and report it. Read LAUNCH.md at that commit and follow it for app/{app}. "
        "Keep this pin until I choose an upgrade or rollback."
    )


def qualify_service_startup(reader):
    plan = reader.startup()
    if 'runtime.services' not in plan['app_capabilities']['libraries']:
        require(not plan['service_directory'] and not plan['local_services'] and not plan['workers'],
                'service assignments have no runtime controls')
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        reader.materialize(reader.service_controls(), root)
        ledger = root / 'ledger'
        process = subprocess.run([sys.executable, root / 'runtime/service_controls.py', ledger,
                                  'init', '--release', reader.release], capture_output=True, text=True)
        require(process.returncode == 0, 'service initialization failed: ' + process.stderr)
        starts = json.loads(process.stdout)['actions']
        require(sorted(row['service'] for row in starts) == sorted(plan['workers']),
                'worker reservations differ from startup assignments')
        services = json.loads((ledger / 'state.json').read_bytes())['services']
        require(set(services) == set(plan['service_directory']), 'service registry differs from startup')
        require({key for key, row in services.items() if row.get('local_instance')} == set(plan['local_services']),
                'local service instances differ from startup assignments')


def qualify_app(source, path, app):
    spec = repository_spec(source, app)
    roster = spec_roster(spec)
    chat = Reader(path, expected_project=app)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        work = Reader(chat.deploy('work', folder / 'work.zip'), expected_project=app)
        enabled = roster['enabled_at_boot']
        for host, reader in [('chat', chat), ('work', work)]:
            plan = reader.startup()
            require(reader.app_config() == roster and reader.release == chat.release
                    and plan['entry_kind'] == 'main' and plan['host'] == host
                    and plan['initial_area'] == spec.get('initial_area'), 'unexpected app deployment')
            require(plan['local_services'] == (enabled if host == 'chat' else [])
                    and set(plan['workers']) == (set(enabled) if host == 'work' else set()),
                    'unexpected startup assignments')
            qualify_service_startup(reader)
            for area in roster['areas']:
                require(reader.activate(area)['workspace'] == area and reader.voice('default', area)['voice'],
                        'missing area entry or voice')
        require(set(work.deployment()['workers']) == set(roster['services']), 'missing service package')
        for service, identity in work.deployment()['workers'].items():
            child = Reader(work.deploy(service, folder / (identity + '.zip')), expected_project=identity)
            require(child.release == work.release and child.startup()['entry_kind'] == 'worker'
                    and child.service_project(service)['profile']['id'] == service, 'invalid service package')
    first = spec.get('initial_area')
    return chat.voice('default', first)['voice'] if first else None


def notes(source, release, repository, tag, commit, run, *, selected=None):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*', repository)
            and re.fullmatch(r'art-ducko-[a-z0-9]+(?:[.-][a-z0-9]+)*', tag)
            and re.fullmatch(r'[a-f0-9]{40}', commit) and re.fullmatch(r'[1-9][0-9]*', run),
            'invalid qualification identity')
    config = json.loads((source / 'release.json').read_bytes())
    product_names = config.get('product_names', {})
    version = config.get('version')
    product_versions = config.get('product_versions', {})
    require(isinstance(product_versions, dict) and product_versions.keys() <= product_names.keys(),
            'product versions must name declared products')
    if product_names:
        number = r'(?:0|[1-9][0-9]*)'
        require(all(isinstance(value, str) and re.fullmatch(rf'{number}\.{number}\.{number}', value)
                    for value in (version, *product_versions.values())),
                'official products require a numeric release version')
    expected = {}
    for manifest in sorted((source / 'apps').glob('*/app.json')):
        app = manifest.parent.name
        require(re.fullmatch(r'[a-z0-9][a-z0-9_-]*', app)
                and json.loads(manifest.read_bytes())['id'] == app, 'invalid app identity')
        if selected is not None and app not in selected:
            continue
        expected[package_path(release, 'app', app).name] = app
    actual = {p.name for p in release.glob('art_ducko_app_*.zip')}
    require(actual == set(expected), 'qualified downloads and declared apps differ')
    sections = ['## Start an app', 'Copy the block for your app into **Project settings → Instructions**. '
                'Save it, open a new conversation in that project and send `start` or `.`.']
    if not expected:
        return '## Start an app\n\nThis release contains no apps.\n'
    rows = ['| App | Release asset | Bytes | SHA-256 |', '| --- | --- | --- | --- |']
    checksums = {name: digest for digest, name in (line.split('  ', 1) for line in
                 (release / 'SHA256SUMS').read_text(encoding='ascii').splitlines())}
    for name, app in expected.items():
        path = release / name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(checksums.get(name) == digest, 'release checksum differs for ' + name)
        speaker = qualify_app(source, path, app)
        title = product_names.get(app, app.replace('-', ' ').replace('_', ' ').title())
        if app in product_names:
            title = f'{title} {product_versions.get(app, version)}'
        sections.append(f'### {title}')
        guide = {'art-ducko-studio': 'studio', 'art-ducko-photobooths': 'photobooths', 'system-builder': 'system-builder'}.get(app)
        if guide and (source / 'docs' / (guide + '.md')).is_file():
            sections.append(f'[Read the app guide](https://github.com/{repository}/blob/{commit}/docs/{guide}.md)')
        if speaker:
            sections.append(f'Open {title} to work with {speaker}.')
        sections.append('```text\n' + instructions(repository, tag, commit, app) + '\n```')
        rows.append(f'| `app/{app}` | `{name}` | {path.stat().st_size} | `{digest}` |')
    sections.extend(['### Package qualification',
                     f'All listed apps were built and qualified at `{commit}` by workflow run `{run}` '
                     f'in `{repository}`. Each app has an Actions artifact named `launch-<app-id>`.',
                     '\n'.join(rows)])
    sections.extend(['## Upgrade an existing repository',
                     'Give your current Milton your repository link and paste this request:',
                     f'> Upgrade my repository to {tag} on a draft branch. Verify my starting upstream '
                     'edition, apply the upstream changes to my current head, preserve my edits and '
                     'deletions, and flag conflicts for me before merging.'])
    return '\n\n'.join(sections) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    for name in ('repository', 'tag', 'commit', 'run'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    print(notes(Path(__file__).resolve().parents[1], args.release, args.repository,
                args.tag, args.commit, args.run), end='')
