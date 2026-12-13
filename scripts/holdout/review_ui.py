"""Offline worksheet. Never set verdicts automatically or overwrite human review."""
import argparse
import csv
import json
import os
from pathlib import Path
import re

from score import REVIEW


def build(folder, raw):
    with (folder / 'review.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError('empty worksheet')
    links = {}
    for row in rows:
        for item in json.loads(row['evidence']):
            digest = item['sha256']
            if not re.fullmatch('[a-f0-9]{64}', digest):
                raise ValueError('PDF fingerprint')
            pdf = raw / 'bnk' / (digest + '.pdf')
            if pdf.is_file():
                links[digest] = os.path.relpath(pdf, folder)
    data = json.dumps(dict(rows=rows, fields=REVIEW, links=links), ensure_ascii=False).replace('<', r'\u003c')
    template = Path(__file__).with_name('review.html').read_text()
    (folder / 'review.html').write_text(template.replace('/*RECORDS*/', data))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--raw', type=Path, default=Path('data/raw'))
    args = parser.parse_args()
    build(args.folder, args.raw)
