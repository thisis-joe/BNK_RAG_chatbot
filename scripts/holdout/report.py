"""Publish only run metrics and failing case IDs. Leave conversations and reviews local."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path


def aggregate(root):
    data = json.loads((root / 'summary.json').read_text())
    cases = data.pop('cases')
    checks = [json.loads(s) for s in (root / 'checks.jsonl').read_text().splitlines()]
    with (root / 'review.csv').open(encoding='utf-8-sig', newline='') as f:
        route = {(r['id'], r['turn']) for r in csv.DictReader(f) if r['generation'] == 'True'}
    assert len(checks) == len({(r['id'], r['turn']) for r in checks}) and len(route) == 40
    data.update(turns=len(checks), trace_complete=sum(r['trace_complete'] for r in checks),
                designated_routes=dict(Counter(r['route'] for r in checks if (r['id'], str(r['turn'])) in route)),
                failed_cases=[s['id'] for s in cases if s['passed'] is False],
                pending_cases=[s['id'] for s in cases if s['passed'] is None],
                errors=dict(Counter(e.split(':')[0] for r in checks for e in r['errors'])),
                corpus=json.loads((root / 'run.json').read_text())['corpus'])
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    print(json.dumps(aggregate(parser.parse_args().folder), ensure_ascii=False, indent=2))
