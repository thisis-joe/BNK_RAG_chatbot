"""Aggregate the public controlled measurements. Do not treat latency as quality."""
import argparse
import json
import math
from pathlib import Path
from statistics import median
from collections import Counter

ROOT = Path(__file__).resolve().parents[1] / 'docs/results/08'


def rows(name):
    return [json.loads(r) for r in (ROOT / (name + '.jsonl')).read_text().splitlines()]


def distribution(sample):
    values = sorted(sample)
    if not values:
        return dict(n=0)
    return dict(n=len(values), median=median(values), p95=values[math.ceil(.95 * len(values))-1], max=values[-1])


def dev(name, trace_name):
    turns = rows(name)
    logs = {r['key']: r for r in rows(trace_name)}
    seen = [logs[t['key']] for t in turns if t['key'] in logs]
    missing = [t for t in turns if t['key'] not in logs]
    if any(t['status'] != 'DIRECT' for t in missing):
        raise ValueError("missing Python observation")
    result = dict(turns=len(turns), cases=len({t['case'] for t in turns}),
                  status=Counter(t['status'] for t in turns), elapsed_ms=distribution(t['ms'] for t in turns),
                  spring_direct=len(missing), llm_calls=sum(len(r['calls']) for r in seen),
                  model_turns=sum(bool(r['calls']) for r in seen), direct_rows=sum(bool(r.get('direct')) for r in seen),
                  accepted_sentences=sum(bool(r.get('generated')) for r in seen))
    result['stage_ms'] = {step: distribution(r['ms'][step] for r in seen if step in r['ms'])
                          for step in sorted({s for r in seen for s in r['ms']})}
    return result


def warm(name):
    samples = rows(name)
    talk = [r for r in samples if r['path']=='talk']
    eligible = [r for r in samples if r['path']=='generation']
    accepted = [r for r in eligible if r['generated'] and r['status']=='OK']
    return dict(talk_ms=distribution(r['ms'] for r in talk),
                talk_with_search=sum('fetch_documents' in r['stages'] for r in talk),
                generated_ms=distribution(r['ms'] for r in accepted), attempted_ms=distribution(r['ms'] for r in eligible),
                excluded=len(eligible)-len(accepted))


def probes(name):
    records = rows(name)
    intent = [r for r in records if r['stage']=='B']
    return dict(cold_seconds=records[0]['seconds'], max_rss_mib=max(r['peak_rss'] for r in records)/2**20,
                intent_n=len(intent), intent_correct=sum(r['expected']==r['output'] for r in intent),
                exceptions=sum(isinstance(r['output'],dict) and 'error' in r['output'] for r in records))


def soak(name):
    log = rows(name)
    samples = [r for r in log if 'elapsed' in r]
    if not samples or samples[0]["elapsed"] != 0 or samples[-1]["elapsed"] < 1800:
        raise ValueError("incomplete 30 minute observation")
    swap = [r['used_swap_mib'] for r in samples]
    pids = tuple(samples[0]['rss_kib'])
    if any(tuple(r['rss_kib']) != pids for r in samples):
        raise ValueError("inconsistent PID list")
    return dict(elapsed=samples[-1]['elapsed'], samples=len(samples),
                max_gap_s=max(b['elapsed']-a['elapsed'] for a,b in zip(samples, samples[1:])),
                peak_rss_mib={pid:max(r['rss_kib'][pid] for r in samples)/1024 for pid in pids},
                max_sum_mib=max(sum(r['rss_kib'].values()) for r in samples)/1024,
                swap_mib=dict(start=swap[0], end=swap[-1], peak=max(swap), low=min(swap),
                              five_minute_medians=[median(r['used_swap_mib'] for r in samples if
                                                          start <= r['elapsed'] < start+300)
                                                   for start in range(0,1800,300)]))


def original():
    report = dict(baseline=dev('baseline','baseline-trace'), first=dev('dev-4b','dev-trace'),
                  warm_first=warm('speed-4b'), warm_final=warm('speed-v2-4b'), soak=soak('soak'),
                  traffic=Counter(r.get('status','error') for r in rows('soak-traffic') if 'request' in r))
    for name in ('4b','8b','no-direct'):
        filename = 'dev-v2-' + name
        report[filename] = dev(filename,filename+'-trace')
        if name != 'no-direct':
            report['probes-'+name] = probes('probes-v2-'+name)
    return report


def safety():
    report = dict(warm=warm("speed-v3-4b"), soak=soak("soak-v3"),
                  traffic=Counter(r.get("status", "error") for r in rows("soak-v3-traffic") if "request" in r))
    for name in ("4b", "8b", "no-direct"):
        filename = "dev-v3-" + name
        report[filename] = dev(filename, filename + "-trace")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--safety", action="store_true")
    args = parser.parse_args()
    print(json.dumps(safety() if args.safety else original(), ensure_ascii=False, indent=2))
