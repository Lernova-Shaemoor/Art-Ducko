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

from author_common import stage_source
from build import ROOT, archive, build_core, construct
from loader import CORE, Reader, require


def invoke(*args, expect=0):
    run = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    require(run.returncode == expect, f'Unexpected exit {run.returncode}: {run.stderr or run.stdout}')
    return run.stdout if expect == 0 else run.stderr


def check_entry(reader, host):
    plan = reader.startup()
    require(plan['host'] == host and plan['initial_area'] == 'milton' and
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
    routes = {s for s in reader.index()['routes'] if s.startswith('renderer:')}
    require(routes == {'renderer:runware'}, 'unexpected external renderer')
    for selector in ('!select-class', '!make-artifact', '!change-artifact', '!check-artifact',
                     '!finish-artifact', 'workflow:author-project', 'workflow:author-app',
                     '!renderer', '!change-renderer', 'renderer:runware'):
        require(reader.resolve(selector, 'milton')['records'], 'empty operation: ' + selector)


def check_example(folder, official_core):
    checkout = folder / 'recipient'
    stage_source(ROOT, checkout)
    for name in ('author.py', 'author_app.py', 'author_common.py', 'author_project.py'):
        shutil.copyfile(ROOT / 'tools' / name, checkout / 'tools' / name)
    (checkout / 'examples').mkdir()
    shutil.copyfile(ROOT / 'examples/line-counter.json', checkout / 'examples/line-counter.json')
    args = [checkout / 'tools/author.py', 'project', '--root', checkout, '--spec', checkout / 'examples/line-counter.json']
    require(json.loads(invoke(*args))['status'] in ('created', 'unchanged'), 'project creation failed')
    require(json.loads(invoke(*args))['status'] == 'unchanged', 'repeat authoring changed the project')
    sample = folder / 'line-counter.zip'
    sample.write_bytes(archive(construct(checkout, project_id='line-counter')))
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


def qualify(output):
    require(not output.exists() and output.parent.is_dir(), 'choose a new output directory')
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        release = folder / 'release'
        release.mkdir()
        core = build_core(ROOT)
        (release / CORE).write_bytes(core)
        package = release / 'art_ducko_milton.zip'
        package.write_bytes(archive(construct(ROOT, app_id='milton', core=core)))
        shutil.copyfile(ROOT / 'BOOT.txt', release / 'BOOT.txt')
        shutil.copyfile(ROOT / 'LICENSE.txt', release / 'LICENSE.txt')
        notice = (release / 'LICENSE.txt').read_text(encoding='utf-8')
        require(json.loads(core)['runtime'].endswith('\n\n' + notice), 'embedded notice differs from download')
        reader_script = folder / 'embedded_reader.py'
        reader_script.write_text(json.loads(core)['loader_source'], encoding='utf-8')
        require(json.loads(invoke(reader_script, release / CORE, 'core'))['core_verified'], 'standalone Core')
        for host, path in [('chat', package), ('work', Reader(package).deploy('work', folder / 'work.zip'))]:
            with ZipFile(path) as opened:
                require(opened.read(CORE) == core, f'{host} package differs from the distributed Core')
            require(json.loads(invoke(reader_script, path, 'boot'))['package_verified'], 'package failed to open')
            check_entry(Reader(path), host)
        check_example(folder, core)
        sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in sorted(release.iterdir())]
        (release / 'SHA256SUMS').write_text(''.join(sums), encoding='ascii')
        release.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    qualify(parser.parse_args().output.resolve())
