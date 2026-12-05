"""Verify release and tag metadata returned by the authenticated repository connection."""
import argparse
import json
from pathlib import Path
import re


def verify(tag, commit, release, ref, annotated_tags):
    if not re.fullmatch(r'art-ducko-[a-z0-9]+(?:[.-][a-z0-9]+)*', tag) or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('invalid installation pin')
    if (release.get('tag_name') != tag or release.get('draft') is not False or
            release.get('prerelease') is not False or not isinstance(release.get('published_at'), str)
            or not release['published_at'].strip()):
        raise ValueError('release is missing, unpublished or differs from the installed stable release')
    if ref.get('ref') != 'refs/tags/' + tag:
        raise ValueError('tag ref differs from installed tag')
    target = ref.get('object')
    seen = set()
    for annotation in annotated_tags:
        if not isinstance(target, dict) or target.get('type') != 'tag':
            raise ValueError('unexpected annotated tag')
        sha = target.get('sha')
        if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{40}', sha) or sha in seen or annotation.get('sha') != sha:
            raise ValueError('unverified or repeated tag object')
        seen.add(sha)
        target = annotation.get('object')
    if not isinstance(target, dict) or target.get('type') != 'commit' or target.get('sha') != commit:
        raise ValueError('tag does not resolve to the installed commit')
    return commit


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('commit')
    parser.add_argument('release', type=Path)
    parser.add_argument('ref', type=Path)
    parser.add_argument('annotations', type=Path, nargs='*',
                        help='Each authenticated Git tag response in peel order')
    args = parser.parse_args()
    try:
        print(verify(args.tag, args.commit, json.loads(args.release.read_bytes()),
                     json.loads(args.ref.read_bytes()), [json.loads(p.read_bytes()) for p in args.annotations]))
    except (AttributeError, OSError, TypeError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
