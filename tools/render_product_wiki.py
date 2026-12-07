"""Render the six product Wiki pages from a checked-out Art Ducko public revision."""
import argparse
from pathlib import Path
import re
import subprocess

PAGES = {
    'art-ducko': 'Home', 'art-ducko-system': 'Framework', 'studio': 'Studio',
    'photobooths': 'Photobooths', 'system-builder': 'System-Builder', 'reference': 'Reference',
}


def render(source, destination, repository):
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repository):
        raise ValueError('Supply the public owner/repository.')
    source = source.resolve()
    revision = subprocess.check_output(['git', '-C', source, 'rev-parse', 'HEAD'], text=True).strip()
    base = f'https://github.com/{repository}'
    pages = {}
    for stem, title in PAGES.items():
        path = f'docs/{stem}.md'
        content = subprocess.check_output(['git', '-C', source, 'show', f'{revision}:{path}']).decode()
        def target(match):
            href, fragment = match[1], match[2] or ''
            key = href.removesuffix('.md')
            if key in PAGES:
                return '](' + PAGES[key] + fragment + ')'
            resolved = (source / 'docs' / href).resolve().relative_to(source)
            return f']({base}/blob/{revision}/{resolved.as_posix()}{fragment})'
        rendered = re.sub(r'\]\(([^():#\s]+\.md)(#[^()\s]+)?\)', target, content)
        pages[title] = rendered.rstrip() + f'\n\n[Source at {revision[:12]}]({base}/blob/{revision}/{path})\n'
    destination.mkdir(parents=True, exist_ok=True)
    for title, content in pages.items():
        (destination / (title + '.md')).write_text(content, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--repository', required=True)
    args = parser.parse_args()
    render(args.source, args.destination, args.repository)
