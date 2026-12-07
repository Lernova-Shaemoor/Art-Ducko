"""Mirror an immutable independent app download into its GitHub Packages entry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def package_identity(repository, tag):
    match = re.fullmatch(r'art-ducko-app-([a-f0-9]+)-([0-9]{10}(?:[0-9]{9})?)-([a-f0-9]{64})', tag)
    if not match:
        raise ValueError('expected an independent app release tag')
    encoded, epoch, digest = match.groups()
    app = bytes.fromhex(encoded).decode('ascii')
    if not re.fullmatch(r'[a-z][a-z0-9_-]*', app) or app == 'system-builder':
        raise ValueError('expected an independent app ID')
    # Keep ordinary app names readable and reserve a separate namespace for escaped IDs.
    component = app if re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', app) else 'encoded/' + encoded
    image = f'ghcr.io/{repository.lower()}/{component}:sha256-{digest}'
    return f'art_ducko_app_{app}_{epoch}.zip', digest, image


def publish(repository, tag):
    name, digest, image = package_identity(repository, tag)
    raw = run('gh', 'api', f'repos/{repository}/releases/tags/{tag}', capture_output=True)
    release = json.loads(raw.stdout)
    if release['draft'] or release['prerelease'] or release['tag_name'] != tag:
        raise ValueError('expected a published stable release')
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        run('gh', 'release', 'download', tag, '--repo', repository, '--dir', folder)
        if sorted(p.name for p in folder.iterdir()) != sorted([name, 'SHA256SUMS']):
            raise ValueError('unexpected app assets')
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest or (
                folder / 'SHA256SUMS').read_text() != f'{digest}  {name}\n':
            raise ValueError('app ZIP does not match its immutable release')
        # No executable is needed inside this download-only image.
        recipe = 'FROM scratch\nCOPY ' + name + ' SHA256SUMS /\n'
        # Check authenticated registry state. Only a missing manifest permits creation.
        probe = subprocess.run(['docker', 'manifest', 'inspect', image], text=True, capture_output=True)
        if probe.returncode:
            if not re.search(r'manifest unknown|no such manifest|name unknown', probe.stderr, re.I):
                raise RuntimeError(probe.stderr)
            run('docker', 'build', '--label', f'org.opencontainers.image.source=https://github.com/{repository}',
                '--label', f'org.opencontainers.image.url={release["html_url"]}',
                '--label', f'org.opencontainers.image.description=Download {name} from {release["html_url"]}',
                '-t', image, '-f', '-', '.', input=recipe, cwd=folder)
            run('docker', 'push', image)
        run('docker', 'pull', image)
        container = run('docker', 'create', image, '/unused', capture_output=True).stdout.strip()
        try:
            for asset in (name, 'SHA256SUMS'):
                target = folder / ('verified-' + asset)
                run('docker', 'cp', f'{container}:/{asset}', target)
                if target.read_bytes() != (folder / asset).read_bytes():
                    raise ValueError('registry payload differs from the release download')
        finally:
            run('docker', 'rm', container)
        print(image)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('tag')
    publish(os.environ['GITHUB_REPOSITORY'], cli.parse_args().tag)
