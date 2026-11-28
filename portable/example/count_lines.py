"""Count nonblank lines in the supplied UTF-8 text file."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='UTF-8 text file')
    args = parser.parse_args()
    try:
        text = args.input.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as error:
        parser.exit(2, f'Cannot read input: {error}\n')
    print(sum(bool(line.strip()) for line in text.splitlines()))


if __name__ == '__main__':
    main()
