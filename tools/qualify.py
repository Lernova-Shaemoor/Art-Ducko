"""Build the Core and Milton from this source and exercise their installed entries."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from author_common import stage_projects, stage_source
from build import ROOT, archive, construct
from build_release import build_release, package_path
from loader import CORE, Reader, require
from launch_notes import qualify_app, qualify_service_startup


def invoke(*args, expect=0):
    run = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    require(run.returncode == expect, f'Unexpected exit {run.returncode}: {run.stderr or run.stdout}')
    return run.stdout if expect == 0 else run.stderr


def check_entry(reader, host, identity):
    plan = reader.startup()
    require(plan['app'] == identity and plan['host'] == host and plan['initial_area'] == 'milton' and
            not plan['workers'] and not plan['local_services'], 'unexpected startup roster')
    for statement in ('vision', 'mission', 'session_rules'):
        require(reader.statement(statement).strip(), 'missing ' + statement)
    require(reader.voice('default', 'milton')['voice'] == 'Milton', 'missing Milton voice')
    opening = reader.activate('milton')
    records = {record['id']: record['text'] for record in opening['records']}
    require('workflow.connect-repository' not in records and
            not set(opening['opening']) & {'setup', 'workflow:connect-repository'},
            'repository setup loaded on first entry')
    greeting = records['context.milton']
    require('In Chat, introduce yourself as Faster Milton' in greeting and
            'in the first greeting' in greeting and 'System Builder app in Work' in greeting and
            'In Work, introduce yourself as Milton' in greeting, 'missing host greeting')
    walkthrough = (ROOT / 'adapters/github/repository.md').read_text(encoding='utf-8')
    for selector in ('setup', 'workflow:connect-repository'):
        workflow = reader.resolve(selector, 'milton')['records'][0]
        require(workflow['id'] == 'workflow.connect-repository' and workflow['text'] == walkthrough,
                'installed setup differs from the repository walkthrough')
    routes = {s for s in reader.index()['routes'] if s.startswith('renderer:')}
    require(routes == {'renderer:runware'}, 'unexpected external renderer')
    for selector in ('!select-class', '!make-artifact', '!change-artifact', '!check-artifact',
                     '!finish-artifact', 'workflow:author-project', 'workflow:author-app',
                     '!renderer', '!change-renderer', 'renderer:runware',
                     '!check-handoff', '!make-handoff-brief', '!make-handoff-response'):
        require(reader.resolve(selector, 'milton')['records'], 'empty operation: ' + selector)


def check_example(folder, official_core):
    checkout = folder / 'recipient'
    stage_source(ROOT, checkout)
    for name in ('author.py', 'author_app.py', 'author_common.py', 'author_project.py', 'recipient_actions.py'):
        shutil.copyfile(ROOT / 'tools' / name, checkout / 'tools' / name)
    (checkout / 'examples').mkdir()
    shutil.copyfile(ROOT / 'examples/line-counter.json', checkout / 'examples/line-counter.json')
    args = [checkout / 'tools/author.py', 'project', '--root', checkout, '--spec', checkout / 'examples/line-counter.json']
    require(json.loads(invoke(*args))['status'] in ('created', 'unchanged'), 'project creation failed')
    require(json.loads(invoke(*args))['status'] == 'unchanged', 'repeat authoring changed the project')
    actions = checkout / 'tools/recipient_actions.py'
    require(json.loads(invoke(actions, 'targets').removeprefix('targets=')) ==
            {'include': [{'kind': 'project', 'id': 'line-counter'}]}, 'new project absent from Actions')
    output = folder / 'project-artifact'
    invoke(actions, 'package', 'project', 'line-counter', output)
    sample, = output.glob('*.zip')
    for package in (sample, Reader(sample).deploy('work', folder / 'line-counter-work.zip')):
        with ZipFile(package) as opened:
            require(opened.read(CORE) == official_core, 'shared project changed the distributed Core or its notice')
        reader = Reader(package)
        require(reader.startup()['initial_area'] == 'line-counter', 'wrong sample entry')
        require(reader.voice('default', 'line-counter')['voice'] == 'Art Ducko', 'wrong neutral voice')
        require('workflow:connect-repository' not in reader.activate('line-counter')['opening'],
                'sample inherited Milton repository setup')
        reader.resolve('!renderer', 'line-counter')
        selected = reader.resolve('!count-lines', 'line-counter')
        require({r['id'] for r in selected['records']} ==
                {'contract.nonblank-lines', 'skill.count-lines', 'resource.count-lines'}, 'wrong skill closure')
        files = reader.materialize(selected, folder / 'extracted')
        require(len(files) == 1, 'expected one executable')
        for text, count in [('A\n\nB\n', '2'), ('One\n \t\nTwo\nThree', '3'), ('', '0')]:
            input_file = folder / 'input.txt'
            input_file.write_text(text, encoding='utf-8')
            require(invoke(files[0], input_file).strip() == count, 'wrong count')
        require('required' in invoke(files[0], expect=2), 'missing-input behavior')
        require('Cannot read input' in invoke(files[0], folder / 'absent.txt', expect=2), 'unreadable-input behavior')

    # Extend the app in the recipient's source and check that Milton still builds independently.
    app_spec = json.loads((ROOT / 'apps/system-builder/app.json').read_bytes())
    stage_projects(ROOT, checkout, app_spec['areas'] + app_spec['services'])
    app_spec['areas'].append('line-counter')
    spec_path = checkout / 'apps/system-builder/app.json'
    shutil.copytree(ROOT / 'apps/system-builder', spec_path.parent)
    spec_path.write_text(json.dumps(app_spec), encoding='utf-8')
    result = json.loads(invoke(checkout / 'tools/author.py', 'app', '--root', checkout,
                               '--spec', spec_path, '--output', folder / 'extended-builder'))
    targets = json.loads(invoke(actions, 'targets').removeprefix('targets='))['include']
    require({'kind': 'app', 'id': 'system-builder'} in targets and
            {'kind': 'project', 'id': 'line-counter'} in targets, 'Actions lost a declared target')
    app_output = folder / 'app-artifact'
    invoke(actions, 'package', 'app', 'system-builder', app_output)
    app_archive, = app_output.glob('*.zip')
    extended = Reader(app_archive, expected_project='system-builder')
    require(extended.release == Reader(result['archive']).release, 'Actions built a different roster')
    work = Reader(extended.deploy('work', folder / 'extended-work.zip'), expected_project='system-builder')
    for reader in (extended, work):
        require(reader.app_config()['areas'] == ['milton', 'line-counter'] and
                reader.startup()['initial_area'] == 'milton', 'extended app lost its roster or entry')
        reader.resolve('!count-lines', 'line-counter')
    # Build a whole release in an independent recipient checkout with a new project.
    for name in ('BOOT.txt', 'release.json'):
        shutil.copyfile(ROOT / name, checkout / name)
    downloads = folder / 'recipient-release'
    build_release(checkout, downloads, record_timestamps=True)
    expected = package_path(downloads, 'project', 'line-counter')
    require(Reader(expected).release == Reader(sample).release, 'recipient release omitted the authored project')
    packaged_app = package_path(downloads, 'app', 'system-builder')
    require(Reader(packaged_app).release == extended.release, 'recipient release omitted the changed app')
    standalone = folder / 'standalone-milton.zip'
    standalone.write_bytes(archive(construct(checkout, project_id='milton', core=official_core)))
    require(Reader(standalone).app_config()['areas'] == ['milton'], 'standalone inherited app areas')

    # An author can add issue handoffs to one project without enabling them for its neighbours.
    handoff_spec = folder / 'handoff-desk.json'
    handoff_spec.write_text(json.dumps(dict(id='handoff-desk', title='Handoff Desk',
        description='Share work across a user-selected repository.', mission='Prepare a handoff when requested.',
        modules=['github.issue-handoffs'])), encoding='utf-8')
    invoke(checkout / 'tools/author.py', 'project', '--root', checkout, '--spec', handoff_spec)
    test_app = dict(app_spec, areas=[*app_spec['areas'], 'handoff-desk'])
    (checkout / 'apps/system-builder/app.json').write_text(json.dumps(test_app), encoding='utf-8')
    path = folder / 'opt-in.zip'
    path.write_bytes(archive(construct(checkout, app_id='system-builder', core=official_core)))
    chat = Reader(path)
    for reader in (chat, Reader(chat.deploy('work', folder / 'opt-in-work.zip'))):
        for command in ('!check-handoff', '!make-handoff-brief', '!make-handoff-response'):
            require(reader.resolve(command, 'handoff-desk')['workspace'] == 'handoff-desk',
                    'recipient issue handoff did not resolve')
            require(command not in reader.project_catalogue('line-counter')['selectors'],
                    'issue handoff leaked into a neighbouring project')
            require(reader.resolve(command, 'milton')['workspace'] == 'milton',
                    'Milton lost the engineering repository handoff')


def check_release(release):
    core = (release / CORE).read_bytes()
    app = package_path(release, 'app', 'system-builder')
    require(not list(release.glob('art_ducko_project_milton_*.zip')), 'unexpected separate Milton download')
    for manifest in sorted((ROOT / 'apps').glob('*/app.json')):
        identity = manifest.parent.name
        qualify_app(ROOT, package_path(release, 'app', identity), identity)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        notices = {name: (ROOT / name).read_text(encoding='utf-8') for name in ('LICENSE.txt', 'NOTICE.txt')}
        for name, contents in notices.items():
            require((release / name).read_bytes() == contents.encode('utf-8'), 'release notice differs from source')
        require(Reader(app).index()['notices'] == notices, 'package notices differ from source')
        reader_script = folder / 'embedded_reader.py'
        reader_script.write_text(json.loads(core)['loader_source'], encoding='utf-8')
        require(json.loads(invoke(reader_script, release / CORE, 'core'))['core_verified'], 'standalone Core')
        identity = 'system-builder'
        work = Reader(app, expected_project=identity).deploy('work', folder / 'system-builder-work.zip')
        for host, path in [('chat', app), ('work', work)]:
            with ZipFile(path) as opened:
                require(opened.read(CORE) == core, f'{identity} on {host} differs from the distributed Core')
            receipt = json.loads(invoke(reader_script, path, 'boot'))
            require(receipt['package_verified'] and receipt['project'] == identity, 'wrong package opened')
            reader = Reader(path)
            check_entry(reader, host, identity)
            require(set(reader.startup()['service_directory']) == {'bradley'}, 'missing on-demand reviewer')
        worker = Reader(Reader(work).deploy('bradley', folder / 'bradley.zip'))
        review = worker.service_project('bradley', '!check-pr')
        require('skill.check-pr' in {r['id'] for r in review['records']}, 'review procedure unavailable')
        check_example(folder, core)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument('--output', type=Path, help='build and qualify the edition')
    route.add_argument('--check-release', type=Path, help='qualify existing release downloads')
    args = parser.parse_args()
    if args.output:
        build_release(ROOT, args.output)
    check_release((args.output or args.check_release).resolve())
