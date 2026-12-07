"""Stage one pinned Art Ducko app ZIP from a release download or a GitHub Actions artifact."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import re
import tempfile
import zipfile


def stage(incoming, destination, member, size, digest, wrapper_digest=None):
    # The existing reader limits the uncompressed package inventory to 16 MB.
    if not 0 < size <= 17_000_000 or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('invalid release size or digest')
    if not re.fullmatch(r'art_ducko_app_[a-z0-9][a-z0-9_-]*_[0-9]{10}(?:[0-9]{9})?\.zip', member):
        raise ValueError('invalid package member')
    with incoming.open('rb') as stream:
        data = stream.read(32_000_001)
    if len(data) > 32_000_000:
        raise ValueError('download exceeds the prototype limit')
    if wrapper_digest is not None:
        if hashlib.sha256(data).hexdigest() != wrapper_digest:
            raise ValueError('GitHub Actions artifact SHA-256 mismatch')
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            matches = [entry for entry in archive.infolist() if entry.filename == member]
            if len(matches) != 1 or matches[0].file_size != size:
                raise ValueError('expected one package member of the pinned size')
            with archive.open(matches[0]) as stream:
                data = stream.read(size + 1)
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('release package identity mismatch')
    # Publish only complete, checked bytes. Never replace an existing file.
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        ready = Path(folder) / 'verified.zip'
        ready.write_bytes(data)
        os.link(ready, destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incoming', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('member')
    parser.add_argument('size', type=int)
    parser.add_argument('sha256')
    parser.add_argument('--wrapper-sha256')
    args = parser.parse_args()
    stage(args.incoming, args.destination, args.member, args.size, args.sha256, args.wrapper_sha256)
