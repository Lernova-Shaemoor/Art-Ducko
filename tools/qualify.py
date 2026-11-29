"""Build the Core and Milton from this source and exercise their installed entries."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from author_common import stage_projects, stage_source
from build import ROOT, archive, build_core, construct
from loader import CORE, Reader, require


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
    selector = 'workflow:connect-repository'
    require(opening['opening'] == [selector], 'repository setup is missing from first entry')
    workflow = reader.resolve(selector, 'milton')['records'][0]
    require(workflow in opening['records'] and workflow['text'] ==
            (ROOT / 'adapters/github/repository.md').read_text(encoding='utf-8'),
            'installed first entry differs from the repository walkthrough')
    require('In Chat, introduce yourself as Faster Milton' in workflow['text'] and
            'in the first greeting' in workflow['text'] and 'System Builder app in Work' in workflow['text']
            and 'In Work, introduce yourself as Milton' in workflow['text'], 'missing host greeting')
    routes = {s for s in reader.index()['routes'] if s.startswith('renderer:')}
    require(routes == {'renderer:runware'}, 'unexpected external renderer')
    for selector in ('!select-class', '!make-artifact', '!change-artifact', '!check-artifact',
                     '!finish-artifact', 'workflow:author-project', 'workflow:author-app',
                     '!renderer', '!change-renderer', 'renderer:runware'):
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
    template = Path('adapters/github/recipient-build.yml')
    shutil.copyfile(ROOT / template, checkout / template)
    workflow = invoke(actions, 'workflow', '1234567')
    require("github.repository_id == '1234567'" in workflow and '__RECIPIENT_ID__' not in workflow and
            'github.event.repository.default_branch' in workflow and 'contents: read' in workflow and
            'recipient_actions.py targets' in workflow and 'recipient_actions.py package' in workflow and
            'actions/upload-artifact@' in workflow, 'recipient workflow is not bound to the build and upload')
    for invalid in ('', 'abc', '1468925489'):
        require('verified numeric ID' in invoke(actions, 'workflow', invalid, expect=1), 'invalid destination accepted')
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
    stage_projects(ROOT, checkout, ['milton'])
    app_spec = json.loads((ROOT / 'apps/system-builder/app.json').read_bytes())
    app_spec['areas'].append('line-counter')
    spec_path = checkout / 'apps/system-builder/app.json'
    spec_path.parent.mkdir(parents=True)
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
    standalone = folder / 'standalone-milton.zip'
    standalone.write_bytes(archive(construct(checkout, project_id='milton', core=official_core)))
    require(Reader(standalone).app_config()['areas'] == ['milton'], 'standalone inherited app areas')


def qualify(output):
    require(not output.exists() and output.parent.is_dir(), 'choose a new output directory')
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        release = folder / 'release'
        release.mkdir()
        core = build_core(ROOT)
        (release / CORE).write_bytes(core)
        epoch = json.loads((ROOT / 'release.json').read_bytes())['build_epoch']
        require(isinstance(epoch, str) and len(epoch) == 19 and epoch.isascii() and
                epoch.isdecimal() and epoch[0] != '0', 'expected a 19-digit build epoch')
        app = release / f'art_ducko_app_system-builder_{epoch}.zip'
        app.write_bytes(archive(construct(ROOT, app_id='system-builder', core=core)))
        project = release / f'art_ducko_project_milton_{epoch}.zip'
        project.write_bytes(archive(construct(ROOT, project_id='milton', core=core)))
        shutil.copyfile(ROOT / 'BOOT.txt', release / 'BOOT.txt')
        shutil.copyfile(ROOT / 'LICENSE.txt', release / 'LICENSE.txt')
        notice = (release / 'LICENSE.txt').read_text(encoding='utf-8')
        require(json.loads(core)['runtime'].endswith('\n\n' + notice), 'embedded notice differs from download')
        reader_script = folder / 'embedded_reader.py'
        reader_script.write_text(json.loads(core)['loader_source'], encoding='utf-8')
        require(json.loads(invoke(reader_script, release / CORE, 'core'))['core_verified'], 'standalone Core')
        for package, identity in [(app, 'system-builder'), (project, 'milton')]:
            work = Reader(package, expected_project=identity).deploy('work', folder / f'{identity}-work.zip')
            for host, path in [('chat', package), ('work', work)]:
                with ZipFile(path) as opened:
                    require(opened.read(CORE) == core, f'{identity} on {host} differs from the distributed Core')
                receipt = json.loads(invoke(reader_script, path, 'boot'))
                require(receipt['package_verified'] and receipt['project'] == identity, 'wrong package opened')
                check_entry(Reader(path), host, identity)
        check_example(folder, core)
        sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in sorted(release.iterdir())]
        (release / 'SHA256SUMS').write_text(''.join(sums), encoding='ascii')
        release.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    qualify(parser.parse_args().output.resolve())
