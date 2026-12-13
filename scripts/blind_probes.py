"""Build shuffled, blind paired comparisons of answers to identical disclosure passages."""
import argparse
import json
from pathlib import Path
import secrets


def compare(paths):
    def load(path):
        return [row for row in map(json.loads, path.read_text().splitlines()) if row['stage'] == 'C']
    pairs, key = [], []
    for n, (left, right) in enumerate(zip(*map(load, paths), strict=True), 1):
        if left['given'] != right['given']:
            raise ValueError("mismatched question or evidence")
        a = secrets.randbelow(2)
        values = [left['output'], right['output']]
        pairs.append(dict(id=n, **left['given'], A=values[a], B=values[1-a]))
        key.append(dict(id=n, A=paths[a].name, B=paths[1-a].name))
    if not pairs:
        raise ValueError("missing evidence reading probes")
    return pairs, key


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('probes', type=Path, nargs=2)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    for suffix, records in zip(('.jsonl', '-key.jsonl'), compare(args.probes)):
        with args.out.with_name(args.out.name + suffix).open('x') as out:
            for row in records:
                print(json.dumps(row, ensure_ascii=False), file=out)
