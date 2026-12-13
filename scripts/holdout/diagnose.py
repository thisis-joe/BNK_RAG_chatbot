"""Read-only, post-run error attribution. Never supplies expected answers to the server."""
import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path

import app
import clause_index
from checks import source_match
from corpus import BANKS, load, require
from run import corpus_hash


def diagnose(folder):
    cases, facts, snapshot = load()
    meta = json.loads((folder / 'run.json').read_text())
    require(meta['corpus'] == corpus_hash() and meta['catalogue'] == snapshot['sha256'], 'wrong validation data')

    def read(name):
        with (folder / name).open() as stream:
            return [json.loads(line) for line in stream]

    turns = {(case['id'], n): turn for case in cases for n, turn in enumerate(case['turns'], 1)}
    checks = {(r['id'], r['turn']):r for r in read('checks.jsonl')}
    logs = defaultdict(deque)
    for entry in read('stages.jsonl'):
        logs[entry['key']].append(entry)
    catalog = {b: clause_index.index(b, app.fetch_documents(b)) for b in BANKS}
    totals, by_bank, by_group = Counter(), defaultdict(Counter), defaultdict(Counter)
    group = {case['id']:case['group'] for case in cases}
    for row in read('results.jsonl'):
        pair = (row['id'], row['turn'])
        turn, check = turns[pair], checks[pair]
        key = hashlib.sha256((row['sessionId'] + '\n' + turn['question']).encode()).hexdigest()
        obs = logs[key].popleft() if logs[key] else {}
        if obs:
            require(obs['bank'] == row['bank'], 'trace bank')
        citations = (row.get('response') or {}).get('citations', [])
        for fid, hit in check['hits']['bank_top5'].items():
            fact = facts[fid]
            product = fact['product']
            cited = any(source_match(c, fact) for c in citations)
            clauses = catalog[row['bank']].get(product, {})
            available = any(source_match(s.citation(), fact) for c in clauses.values() for s in c.spans)
            if hit is None:
                stage = "bank_rank_unobserved"
            elif hit:
                stage = 'top5_and_cited' if cited else 'top5_not_cited'
            elif cited:
                stage = 'cited_outside_top5'
            elif not obs.get('query_products'):
                stage = 'no_recorded_rank_request'
            elif product not in obs['query_products']:
                stage = 'other_product_ranked'
            elif not available:
                stage = 'not_in_structured_index'
            else:
                stage = 'topic_or_rank'
            for record in (totals, by_bank[row['bank']], by_group[group[row['id']]]):
                record[stage] += 1
    require(not any(logs.values()), 'unmatched observations')
    return dict(revision=meta['revision'], corpus=meta['corpus'], total=sum(totals.values()),
                counts=totals, by_bank=by_bank, by_group=by_group)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(diagnose(args.folder), ensure_ascii=False, indent=2))
