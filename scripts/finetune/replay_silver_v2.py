"""Offline verifier for the one immutable, non-tenant INTENT-DISTILL-20261111 corpus.

No network, issuer or signing key. Reconstruct each generator and both teacher
requests from the original catalog and plans, and compare actual answers to
the version-controlled frozen splits. This cannot admit new examples, tenant
exports, reviewed disagreements or extra files. The regular loader keeps its
signed teacher requirement.
"""
import copy
import hashlib
import json
import subprocess
from pathlib import Path

import ctx_student as cs
import distill_common as dc
import distill_pipeline as pipeline

CATALOG = 'c77717221a19de3a9b541a36a4509edd6f148fbb:backend/python/ai/data/factory-intent-catalog.json'
SEED = 'distill-20261111'
# Raw evidence lives outside git. Bind the exact ledger and response bytes as
# well as the earlier, independently committed split fingerprints in cs.FROZEN.
DIGESTS = {
    'catalog': '919588eca8c162ceb9f09c2ffe4ee11d0640be4c3070a116eb2f79ca97cee300',
    'api-ledger.json': '81c8d414f7350c58cd457689c78f6a51f75eb00c5ca04fa5117f362a03e4383f',
    'api-results.jsonl': '9cdacd5a8baec9a950c3ab656a2689c426129dddee69b8ea9f124e600a35ed65',
    'v2/api-ledger.json': '5170d478e4b1da04694cfe2d3e6afcb010138a81289647bbfcfe4e193df3c638',
    'v2/api-results.jsonl': '29683e49b14db903639ae01e552d64bc2c0bfe2adfafb6bd6d6e317f5ec431c8',
    'v2/clarify_rubric.used.json': '250b890c3bb0622deec53ee4bc92466428b9d40ded4d972052c9f791dd8d9a8c',
    'v2/review-queue.jsonl': '03eda04d5a1dbdf83ff0cb7697c16cf0ecbf86070083ce5e8b53647ec7bcd832',
    'v2b/api-ledger.json': '16209bd2b79d9c45be9ad7c1af38a83a4b8eccae7d8d91489cb3678c5509105e',
    'v2b/api-results.jsonl': '4613d3fdf1dbe25908a4b2d75e5f0e3c8675aa7e0ba2755372ffc6e63bdde38b',
    'rubric-relabel-v2/api-ledger.json': 'cae45ad8a7897776a68b7a764785e904c645f56f7d4b4f5dc7722e894764700b',
    'rubric-relabel-v2/api-results.jsonl': 'd3f8425beaa4e4e24124e424822b8d1326115c8e2b028124a1220828d24d9121',
    **{'v2/' + name: sha for name, sha in cs.FROZEN.items()},
}


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _read(name):
    if name == 'catalog':
        data = subprocess.check_output(['git', 'show', CATALOG], cwd=Path(__file__).resolve().parents[2])
    else:
        data = (cs.DATA.parent / name).read_bytes()
    _check(hashlib.sha256(data).hexdigest() == DIGESTS[name], 'changed evidence: ' + name)
    if name.endswith('.jsonl'):
        return [dc.strict_json(line) for line in data.splitlines()]
    return dc.strict_json(data)


def _catalog(table):
    old = _read('catalog')['canonical_intents']
    return {r['intent_code']: dict(table[r['intent_code']], description=r['description'] or '',
                                   name=r['intent_name']) for r in sorted(old, key=lambda x: x['intent_code'])}


def _verify_receipt(entry, receipt, requests):
    key = entry['id']
    _check(entry['state'] == 'completed' and receipt['status'] == 200 and not receipt.get('error')
           and all(receipt[k] == entry[k] for k in ('id', 'model', 'endpoint', 'payload_sha256')),
           'inconsistent ledger: ' + key)
    request = receipt['request_id']
    body = receipt['response']
    _check(request and request not in requests and body['model'] == entry['model']
           and (entry['endpoint'] == 'decisions' or body['status'] == 'completed'),
           'invalid or repeated response: ' + key)
    requests.add(request)


def _legacy_schema(payload, pilot):
    # The pilot had six slot names. The subsequent two batches added
    # fresh_task_a and fresh_task_b, before fresh_task_c was introduced.
    payload = copy.deepcopy(payload)
    slot = payload['text']['format']['schema']['properties']['samples']['items']['properties']['slot']
    slot['enum'] = slot['enum'][:6 if pilot else 8]
    if pilot:
        payload['input'] = ''.join(line for line in payload['input'].splitlines(True)
                                   if not line.startswith('fresh_task_a / fresh_task_b：'))
    return payload


class _Replay:
    def __init__(self):
        self.records = {}
        self.used = set()
        requests = set()
        for folder in ('', 'v2/', 'v2b/', 'rubric-relabel-v2/'):
            ledger = _read(folder + 'api-ledger.json')
            results = _read(folder + 'api-results.jsonl')
            entries = {x['id']: x for x in ledger}
            _check(len(entries) == len(ledger) == len(results) == len({x['id'] for x in results}),
                   'duplicate or missing record')
            for receipt in results:
                key = receipt['id']
                _verify_receipt(entries[key], receipt, requests)
                if not folder and not key.startswith('gen:'):
                    continue  # pilot labels superseded by the rubric relabel
                _check(key not in self.records, 'duplicate request: ' + key)
                self.records[key] = receipt

    def call(self, key, endpoint, payload, **kwargs):
        record = self.records[key]
        if key.startswith('gen:'):
            payload = _legacy_schema(payload, int(key[4:]) < 100)
        digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()
        _check(key not in self.used and record['endpoint'] == endpoint and record['model'] == payload['model']
               and record['payload_sha256'] == digest, 'request mismatch: ' + key)
        # Opaque reasoning ciphertext is not a teacher field. The pinned file
        # covers its bytes, but never return it to a parser or the trainer.
        record = copy.deepcopy(record)
        for item in record['response'].get('output', []):
            if item.get('type') == 'reasoning':
                item.pop('encrypted_content', None)
        if dc.has_anthropic_label(record):
            raise dc.ClaudeOutputForbidden('forbidden receipt: ' + key)
        self.used.add(key)
        return record['response']


def _verify_row(row, generated, replay, table):
    key = row['id']
    if dc.has_anthropic_label(row):
        raise dc.ClaudeOutputForbidden('forbidden label: ' + key)
    _check(row.get('source') == pipeline.SOURCE and row.get('agreement') is True
           and not {'factory_id', 'metadata', 'adjudication', 'adjudicated'} & row.keys(),
           'not an independent synthetic agreement: ' + key)
    dc.validate_sample(row, table, 'labeled')
    base = generated[key]
    labeled = pipeline.label_one(replay, base, table)
    teachers = {}
    for name in ('luna', 'terra'):
        t = labeled[name]
        act, intent, issue = pipeline.conclude(t, base['state'], base['candidates'])
        _check(not issue and (act, intent) == (row['dialogue_act'], row['intent']),
               'teacher disagreement: ' + key)
        teachers[name] = dict(model=t['model'], dialogue_act=act, intent=intent, issue=issue,
                              raw_intent=t['intent'], raw_dialogue_act=t['dialogue_act'])
    rebuilt = dict(base, dialogue_act=row['dialogue_act'], intent=row['intent'], teachers=teachers,
                   read_only=dc.derive_read_only(row['intent'], base['state'], table),
                   teacher_probs=pipeline.luna_probs(labeled), agreement=True, split=row['split'])
    _check(rebuilt == row, 'frozen target mismatch: ' + key)
    return dict(rebuilt, weight=1.0, adjudicated=False)


def load_verified_splits(table):
    """Return only the original, family-disjoint train, calibration and validation sets."""
    historical = _catalog(table)
    replay = _Replay()
    families = pipeline.eligible_families(historical)
    generated = {}
    for i in range(595):
        plan = pipeline.plan_call(i, families, historical, SEED)
        if i < 100:
            plan['slots'][4]['slot'] = 'contrast_read'
            plan['slots'][5]['slot'] = 'contrast_write'
        for sample in pipeline.gen_one(replay, plan, historical, SEED)[0]:
            _check(sample['id'] not in generated, 'duplicate generator id')
            generated[sample['id']] = sample
    splits = {s: [] for s in cs.SPLIT_NAMES}
    saved = pipeline.RUBRIC, pipeline.RUBRIC_MODE
    try:
        pipeline.RUBRIC, pipeline.RUBRIC_MODE = _read('v2/clarify_rubric.used.json'), 'full'
        for split, count in [('train', 1760), ('validation', 364), ('calibration', 365)]:
            rows = _read('v2/silver-' + split + '.jsonl')
            _check(len(rows) == count and all(r['split'] == split for r in rows), 'wrong split: ' + split)
            splits[split] = [_verify_row(r, generated, replay, historical) for r in rows]
    finally:
        pipeline.RUBRIC, pipeline.RUBRIC_MODE = saved
    cs.check_disjoint(splits, _read('v2/review-queue.jsonl'))
    _check(len(replay.used) == 595 + 2 * 2489, 'incomplete receipt chain')
    return splits
