"""Compose an application from native projects and publish its verified package."""
import errno
from pathlib import Path
import shutil
import tempfile

import build
from author_common import stage_app, stage_projects, stage_source
from loader import Reader, parse, require


def existing_epoch(output):
    index = output / 'dist/RELEASES.json'
    if index.is_file():
        require(not index.is_symlink() and not index.parent.is_symlink(), 'symlink in app output')
        release = parse(index.read_bytes())
        require(type(release) is dict and type(release.get('epoch')) is int, 'invalid app output index')
        return release['epoch']
    return None


def same_output(candidate, output):
    def inventory(folder):
        entries = {}
        for item in folder.rglob('*'):
            require(not item.is_symlink() and (item.is_dir() or item.is_file()),
                    'unexpected link or special file in app output')
            entries[item.relative_to(folder)] = item.is_dir()
        return entries

    expected = inventory(candidate)
    return expected == inventory(output) and all(
        (candidate / path).stat().st_size == (output / path).stat().st_size
        and (candidate / path).read_bytes() == (output / path).read_bytes()
        for path, directory in expected.items() if not directory)


def create_app(root, spec, output, epoch=None, *, core=None):
    root, output = Path(root).resolve(), Path(output).absolute()
    require(not any(p.is_symlink() for p in (output, *output.parents)), 'unsafe app output symlink')
    output = output.resolve()
    protected = ('apps', 'characters', 'core', 'config', 'tools', 'projects', 'libraries', 'portable', 'tests', 'docs', 'dist')
    require(not root.is_relative_to(output) and
            not any(output.is_relative_to(root / name) for name in protected), 'unsafe app output directory')
    require(not output.exists() or output.is_dir(), 'app output must be a directory')
    output.parent.mkdir(parents=True, exist_ok=True)

    with build.prepared_core(root, core) as core, tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        work = Path(temporary)
        source, candidate = work / 'source', work / 'candidate'
        stage_source(root, source)
        config = stage_app(source, spec)
        stage_projects(root, source, config['areas'] + config['services'])
        candidate.mkdir()
        (candidate / 'config').mkdir()
        shutil.copyfile(source / 'config/app.json', candidate / 'config/app.json')
        shutil.copyfile(source / 'config/initial_area.json', candidate / 'config/initial_area.json')
        for name in ('MISSION.md', 'VISION.md'):
            shutil.copyfile(source / 'core' / name, candidate / 'config' / name)
        rules = build.instructions(source, build.instruction_path(source, 'core', 'SESSION_RULES.md'))
        (candidate / 'config/SESSION_RULES.md').write_text(rules, encoding='utf-8')

        # The editable source retains app-local statements and resolves shared doctrine upon rebuild.
        authored = candidate / 'apps' / spec['id']
        authored.mkdir(parents=True)
        binding = dict(spec)
        effective = build.spec_statements(spec, '', build.shared_vision(root))
        for key, filename in build.APP_INSTRUCTIONS.items():
            if key == 'mission' or key in spec:
                path = authored / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(build.RUNTIME_SCOPE + spec.get(key, effective[key]), encoding='utf-8')
                binding[key] = {'file': filename}
        (authored / 'app.json').write_bytes(build.encoded(binding))

        dist = candidate / 'dist'
        build_epoch = existing_epoch(output) if epoch is None else epoch
        build.build(dist, root=source, epoch=build_epoch, core=core)
        release = parse((dist / 'RELEASES.json').read_bytes())
        installed = Reader(dist / release['archive']['file'], expected_project=config['id'])
        require(installed.app_config() == config, 'packaged app config differs from the specification')
        work_app = Reader(installed.deploy('work', work / 'work.zip'), expected_project=config['id'])
        # deploy verifies each target's release, universal Runtime, reader and
        # ordinary app configuration before returning its standalone ZIP.
        for service in work_app.deployment()['workers']:
            work_app.deploy(service, work / 'workers' / (service + '.zip'))

        try:
            candidate.rename(output)
            status = 'created'
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY) or not output.is_dir() or output.is_symlink():
                raise
            # Simultaneous identical calls can independently choose a new epoch.
            # Compare the canonical distribution at the winner's epoch.
            winner_epoch = existing_epoch(output)
            if epoch is None and winner_epoch is not None and winner_epoch != release['epoch']:
                build.build(dist, root=source, epoch=winner_epoch, core=core)
                release = parse((dist / 'RELEASES.json').read_bytes())
            require(same_output(candidate, output), 'app output differs; choose a new destination')
            status = 'unchanged'
    return {'id': config['id'], 'status': status, 'config': str(output / 'config/app.json'),
            'archive': str(output / 'dist' / release['archive']['file']),
            'release': release['release'], 'epoch': release['epoch']}
