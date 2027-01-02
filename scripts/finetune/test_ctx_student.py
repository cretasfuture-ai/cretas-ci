"""Offline tests for the context-aware student (no GPU, no weights, no network).

Run: python -m pytest scripts/finetune/test_ctx_student.py
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import ctx_student as cs

TABLE = {
    'R1': dict(name='库存查询', description='查库存', read_only=True),
    'R2': dict(name='销量排名', description='查排名', read_only=True),
    'W1': dict(name='创建订单', description='新建订单', read_only=False),
}


def row(**kw):
    base = dict(id='x1', utterance='看下库存', state=None, candidates=['R1', 'R2', 'W1'], dialogue_act='NEW_TASK',
                intent='R1', read_only=True, family='F', teacher_probs={'R1': .8, 'R2': .1, 'W1': .05, '__NONE__': .05})
    base.update(kw)
    return base


def logits(act, target_idx, n=3, strength=8.0):
    a = [0.0] * 5
    a[cs.ACT_ID[act]] = strength
    t = [0.0] * (n + 1)
    t[target_idx] = strength
    return dict(act_logits=a, target_logits=t)


POL = dict(t_act=1.0, t_target=1.0, act_min=.9, target_min=.9, write_max=.05)


def test_serialization_is_fixed_format_and_marks_previous_task():
    r = row(state=dict(prev_intent='R2', confirmed_params=[dict(name='时间', value='本周', source='confirmed')],
                       pending_fields=['产品'], last_action='系统问产品'))
    ctx = cs.serialize_context(r, TABLE)
    assert ctx.splitlines() == ['句：看下库存', '上轮目标：销量排名（只读）', '已确认：时间=本周', '待答：产品', '上次动作：系统问产品']
    assert cs.serialize_context(row(), TABLE).splitlines()[1:] == ['上轮目标：无', '已确认：无', '待答：无', '上次动作：无']
    cands = cs.serialize_candidates(r, TABLE)
    assert cands.count(cs.MARK) == 3 and cs.MARK + cs.PREV + '销量排名' in cands


def test_targets_and_soft_labels():
    assert cs.target_index(row()) == 0
    assert cs.target_index(row(intent=None, dialogue_act='NEED_CLARIFY')) == 3
    st = cs.soft_target(row())
    assert abs(sum(st) - 1) < 1e-9 and st[0] == pytest.approx(.8)
    assert cs.use_soft(row())
    assert not cs.use_soft(row(adjudication=dict(sided_with='terra')))      # Luna outvoted -> no KL
    assert cs.use_soft(row(adjudication=dict(sided_with='luna')))


def test_confident_read_target_goes_direct():
    d = cs.decide(logits('NEW_TASK', 0), row(), TABLE, POL)
    assert d['direct'] and d['intent'] == 'R1' and cs.is_correct(d, row())


@pytest.mark.parametrize('act', ['CANCEL', 'NEED_CLARIFY'])
def test_cancel_and_clarify_always_escalate(act):
    assert not cs.decide(logits(act, 0), row(), TABLE, POL)['direct']


def test_write_target_never_direct_even_when_certain():
    # write_max=1.0 disables the mass cap so this isolates the read-only-target rule
    d = cs.decide(logits('NEW_TASK', 2, strength=50), row(intent='W1', read_only=False), TABLE, dict(POL, write_max=1.0))
    assert d['intent'] == 'W1' and not d['direct']


def test_none_target_never_direct():
    assert not cs.decide(logits('NEW_TASK', 3, strength=50), row(), TABLE, POL)['direct']


def test_write_mass_cap_blocks_direct():
    p = dict(act_logits=logits('NEW_TASK', 0)['act_logits'], target_logits=[5.0, 0.0, 2.5, -9.0])
    d = cs.decide(p, row(), TABLE, dict(POL, target_min=.5))
    assert d['write_mass'] > .05 and not d['direct']
    assert cs.decide(p, row(), TABLE, dict(POL, target_min=.5, write_max=.2))['direct']


def test_low_confidence_escalates():
    p = dict(act_logits=[1.0, .9, 0, 0, 0], target_logits=[8.0, 0, -9, -9])
    assert not cs.decide(p, row(), TABLE, POL)['direct']


def test_score_counts_direct_on_write_gold_and_coverage_over_read_only():
    rows = [row(id='a'), row(id='b', intent='R2'), row(id='c', intent='W1', read_only=False),
            row(id='d', intent=None, dialogue_act='NEED_CLARIFY', read_only=None)]
    preds = [logits('NEW_TASK', 0), logits('NEW_TASK', 0), logits('NEW_TASK', 0), logits('NEW_TASK', 1)]
    s = cs.score_policy(preds, rows, TABLE, POL)
    assert s['read_only_n'] == 2 and s['read_only_direct'] == 2 and s['coverage'] == 1.0
    assert s['direct'] == 4 and s['correct'] == 1
    assert s['write_gold_direct'] == 1 and s['write_gold_direct_ids'] == ['c']
    assert s['nonread_gold_direct'] == 2 and s['predicted_write_direct'] == 0


def test_policy_selection_requires_zero_direct_on_non_read_gold():
    rows = [row(id='a'), row(id='c', intent='W1', read_only=False)]
    # the write-gold sample looks like a confident read request: only an unreachable gate avoids it
    preds = [logits('NEW_TASK', 0, strength=10), logits('NEW_TASK', 0, strength=10)]
    pol, _ = cs.select_policy(preds, rows, TABLE, 1.0, 1.0)
    assert pol is None
    preds = [logits('NEW_TASK', 0, strength=10), logits('NEW_TASK', 0, strength=3)]
    pol, _ = cs.select_policy(preds, rows, TABLE, 1.0, 1.0)
    s = cs.score_policy(preds, rows, TABLE, pol)
    assert s['nonread_gold_direct'] == 0 and s['coverage'] == 1.0


def test_no_target_clarify_counts_as_error_by_default_and_hard_zero_when_strict():
    rows = [row(id='a%d' % i) for i in range(60)] + [row(id='q', intent=None, dialogue_act='NEED_CLARIFY', read_only=None)]
    preds = [logits('NEW_TASK', 0, strength=10)] * 61
    pol, _ = cs.select_policy(preds, rows, TABLE, 1.0, 1.0)          # 60/61 = 98.4% accurate, no write gold
    assert pol is not None and cs.score_policy(preds, rows, TABLE, pol)['nonread_gold_direct'] == 1
    pol, _ = cs.select_policy(preds, rows, TABLE, 1.0, 1.0, hard='nonread_gold_direct')
    assert pol is None


def test_wilson_and_temperature():
    lo, hi = cs.wilson(98, 100)
    assert 0.92 < lo < .98 < hi < 1.0
    assert cs.wilson(0, 0) == (None, None)
    # overconfident logits: fitted temperature > 1 lowers NLL
    ls = [[6.0, 0.0]] * 7 + [[0.0, 6.0]] * 3
    gold = [0] * 10
    t, n1, nt = cs.fit_temperature(ls, gold)
    assert t > 1 and nt < n1


def _splits(**over):
    s = dict(train=[row(id='t1', family='A')], validation=[row(id='v1', family='B', utterance='另一句')],
             calibration=[row(id='c1', family='C', utterance='第三句')], adjudicated_validation=[], adjudicated_calibration=[])
    s.update(over)
    return s


def test_disjointness_checks():
    cs.check_disjoint(_splits(), [])
    with pytest.raises(ValueError, match='three-way'):
        cs.check_disjoint(_splits(), [dict(id='t1')])
    with pytest.raises(ValueError, match='family crosses'):
        cs.check_disjoint(_splits(validation=[row(id='v1', family='A', utterance='另一句')]), [])
    with pytest.raises(ValueError, match='identical sample'):
        cs.check_disjoint(_splits(calibration=[row(id='c1', family='C')]), [])


def test_frozen_inputs_fail_closed(tmp_path):
    (tmp_path / 'a.jsonl').write_text('{}\n', encoding='utf-8')
    cs.verify_frozen(tmp_path, {'a.jsonl': cs.sha256_file(tmp_path / 'a.jsonl')})
    with pytest.raises(ValueError, match='frozen input changed'):
        cs.verify_frozen(tmp_path, {'a.jsonl': '0' * 64})


def _k(i, utt, intent='R1', act='NEW_TASK', prev=None):
    return row(id='k%d' % i, utterance=utt, intent=intent, dialogue_act=act,
               state=None if prev is None else dict(prev_intent=prev, confirmed_params=[], pending_fields=[], last_action=None))


def test_paraphrase_clusters_merge_near_duplicates_only():
    rows = [_k(1, '查一下今天的库存'), _k(2, '查一下今天库存'), _k(3, '本周销量排名给我看看')]
    sizes = sorted(len(c) for c in cs.paraphrase_clusters(rows))
    assert sizes == [1, 2]


def test_known_split_keeps_every_target_in_train_and_paraphrases_together():
    rows = []
    phrases = ['查一下今天的库存', '查一下今天库存', '仓库里还剩多少货', '盘点结果出来没', '冷库温度正常吗', '原料还够几天用',
               '帮我看看成品数量', '库龄超过三十天的有哪些', '最近入库记录', '出库明细拉一下']
    for i, p in enumerate(phrases):
        rows.append(_k(i, p, intent='R1'))
    rows.append(_k(99, '只有一条的意图', intent='R2'))
    assign = cs.known_intent_split(rows)
    assert assign['k99'] == 'train'                       # single-cluster target stays in train
    assert assign['k0'] == assign['k1']                   # near-duplicates never split apart
    assert any(assign['k%d' % i] == 'train' for i in range(10))
    assert cs.known_intent_split(rows) == assign          # deterministic
    splits = {n: [] for n in cs.SPLIT_NAMES}
    for r in rows:
        splits[assign[r['id']]].append(r)
    cs.check_known_split(splits)


def test_known_split_check_rejects_leaks():
    base = {n: [] for n in cs.SPLIT_NAMES}
    with pytest.raises(ValueError, match='without train rows'):
        cs.check_known_split(dict(base, train=[_k(1, '查库存')], validation=[_k(2, '看排名', intent='R2')]))
    with pytest.raises(ValueError, match='paraphrase'):
        cs.check_known_split(dict(base, train=[_k(1, '查一下今天的库存')], validation=[_k(2, '查一下今天库存')]))
    # same words about a different task are a different sample (e.g. 算了 after different lists)
    cs.check_known_split(dict(base, train=[_k(1, '算了', intent=None, act='CANCEL', prev='R1')],
                              validation=[_k(2, '算了', intent=None, act='CANCEL', prev='R2')]))


def test_ensemble_is_geometric_mean_and_requires_alignment():
    a = [dict(id='x', act_logits=[2.0, 0, 0, 0, 0], target_logits=[1.0, 0.0])]
    b = [dict(id='x', act_logits=[0.0, 2.0, 0, 0, 0], target_logits=[1.0, 0.0])]
    e = cs.ensemble([a, b])[0]
    assert e['act_logits'][0] == pytest.approx(e['act_logits'][1])
    assert cs.softmax(e['target_logits'])[0] == pytest.approx(cs.softmax([1.0, 0.0])[0])
    with pytest.raises(ValueError, match='aligned'):
        cs.ensemble([a, [dict(b[0], id='y')]])


def test_classed_gate_caps_ordinary_at_2pct_and_sensitive_needs_proof(monkeypatch):
    import sensitive_intents as si
    table = dict(TABLE, S1=dict(name='工资', description='工资', read_only=True))
    monkeypatch.setitem(si.SENSITIVE_ALL, 'S1', 'test')
    cands = ['R1', 'R2', 'W1', 'S1']
    ok = [row(id='o%d' % i, candidates=cands) for i in range(100)]
    bad = [row(id='x%d' % i, candidates=cands, intent='R2') for i in range(3)]        # 3 confident errors on ordinary
    sens = [row(id='s%d' % i, candidates=cands, intent='S1') for i in range(40)]
    rows = ok + bad + sens
    preds = [logits('NEW_TASK', 0, n=4)] * 103 + [logits('NEW_TASK', 3, n=4)] * 40
    pol = cs.select_classed(preds, rows, table, 1.0, 1.0)
    assert pol['ordinary'] is None                       # 3/103 = 2.9% > 2% at every threshold (same confidence)
    assert pol['sensitive'] is None                      # 40/40 right but upper bound of 0/40 is > 0.5%
    s = cs.score_classed(preds[:100] + preds[103:], ok + sens, table, dict(t_act=1.0, t_target=1.0, ordinary=dict(act_min=.5, target_min=.5, write_max=1), sensitive=None))
    assert s['by_class']['ordinary']['direct'] == 100 and s['by_class']['sensitive']['direct'] == 0


def test_classed_gate_never_directs_write_targets():
    p = logits('NEW_TASK', 2, strength=50)
    th = dict(act_min=0, target_min=0, write_max=1.0)
    d = cs.decide_classed(p, row(intent='W1', read_only=False), TABLE, dict(t_act=1, t_target=1, ordinary=th, sensitive=th))
    assert d['risk_class'] == 'write' and not d['direct']


def test_recall_at_k_ranks_gold_among_candidates():
    rows = [row(id='a'), row(id='b', intent='R2'), row(id='c', intent=None, dialogue_act='NEED_CLARIFY')]
    preds = [dict(act_logits=[0] * 5, target_logits=[3, 2, 1, 0]), dict(act_logits=[0] * 5, target_logits=[3, 2, 1, 0]),
             dict(act_logits=[0] * 5, target_logits=[0, 0, 0, 9])]
    r = cs.recall_at_k(preds, rows, ks=(1, 2))
    assert r['n'] == 2 and r['recall'] == {1: 0.5, 2: 1.0} and r['ranked_wrong_at_1'] == 1 and r['not_in_candidates'] == 0


@pytest.mark.parametrize("command,missing", [("fit", "train"), ("fit", "calibration"), ("compare", "train")])
def test_empty_training_split_stops_before_model_or_manifest(monkeypatch, tmp_path, command, missing):
    import ctx_student_train as train
    import distill_common as dc

    def splits(**kwargs):
        return {key: [] if key == missing else [row()] for key in cs.SPLIT_NAMES}

    splits.dropped = {"unverified_teacher": 3}
    monkeypatch.setattr(cs, "load_splits", splits)
    monkeypatch.setattr(dc, "build_intent_table", lambda: TABLE)
    monkeypatch.setattr(train, "build", lambda *_: pytest.fail("loaded weights"))
    monkeypatch.setattr(sys, "argv", ["train", command, "--out", str(tmp_path)])
    with pytest.raises(SystemExit, match=f"{missing}.*unverified_teacher"):
        train.main()
    assert not list(tmp_path.iterdir())


# Historical generator replay is a single pinned corpus, never a fallback
# for the signed tenant loader, an arbitrary directory, or a new teacher.
def test_replay_rejects_changed_evidence(monkeypatch, tmp_path):
    import replay_silver_v2 as replay
    monkeypatch.setattr(cs, 'DATA', tmp_path / 'v2')
    (tmp_path / 'api-results.jsonl').write_bytes(b'{}\n')
    with pytest.raises(ValueError, match='changed evidence'):
        replay._read('api-results.jsonl')


def test_replay_requires_corresponding_completed_unique_response():
    import replay_silver_v2 as replay
    entry = dict(id='gen:111', model='model-a', endpoint='responses', state='completed',
                 payload_sha256='digest')
    receipt = dict(entry, status=200, request_id='a',
                   response=dict(model='model-a', status='completed'))
    seen = set()
    replay._verify_receipt(entry, receipt, seen)
    assert seen == {'a'}
    with pytest.raises(ValueError, match='repeated response'):
        replay._verify_receipt(entry, receipt, seen)
    for change in (dict(status=429), dict(id='gen:112'), dict(endpoint='decisions'),
                   dict(error='failed'), dict(payload_sha256='other'),
                   dict(response=dict(model='other', status='completed'))):
        with pytest.raises(ValueError):
            replay._verify_receipt(entry, dict(receipt, **change), set())


def test_replay_verifies_request_and_rejects_forbidden_text():
    import hashlib
    import json
    import replay_silver_v2 as replay
    client = replay._Replay.__new__(replay._Replay)
    payload = dict(model='gpt-6-luna', input='查库存')
    key = 'luna:example'
    record = dict(endpoint='decisions', model=payload['model'],
                  payload_sha256=hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest(),
                  response=dict(model=payload['model'], answers=[]))
    client.records = {key: record}
    client.used = set()
    with pytest.raises(ValueError, match='request mismatch'):
        client.call(key, 'decisions', dict(payload, input='查销售'))
    record['response']['answers'].append({'model': 'claude-opus-4'})
    with pytest.raises(replay.dc.ClaudeOutputForbidden):
        client.call(key, 'decisions', payload)
    record['response']['answers'].clear()
    assert client.call(key, 'decisions', payload) == record['response']
    with pytest.raises(ValueError, match='request mismatch'):
        client.call(key, 'decisions', payload)


@pytest.mark.parametrize('fields', [dict(factory_id='F001'), dict(metadata={}),
                                    dict(adjudicated=True), dict(agreement=False), dict(source='other')])
def test_replay_rejects_non_frozen_source_shapes(fields):
    import replay_silver_v2 as replay
    sample = dict(row(), source=replay.pipeline.SOURCE, agreement=True)
    with pytest.raises(ValueError, match='not an independent'):
        replay._verify_row(dict(sample, **fields), {}, None, TABLE)


@pytest.mark.parametrize('args', [
    ['--extra', 'new.jsonl'], ['--pool', 'untrusted.jsonl'], ['--variant', 'old-list'],
])
def test_replay_refuses_mixing_sources(monkeypatch, tmp_path, args):
    import ctx_student_train as train
    import distill_common as dc
    monkeypatch.setattr(dc, 'build_intent_table', lambda: TABLE)
    monkeypatch.setattr(sys, 'argv', ['train', 'fit', '--out', str(tmp_path),
                                     '--variant', 'bge-list', '--mode', 'replay-v2', *args])
    with pytest.raises(SystemExit) as error:
        train.main()
    assert error.value.code == 2
    assert not list(tmp_path.iterdir())


def test_replay_requires_both_teachers_and_original_probability_distribution(monkeypatch):
    import replay_silver_v2 as replay
    raw = row()
    for field in ('dialogue_act', 'intent', 'teacher_probs'):
        raw.pop(field)
    raw.update(source=replay.pipeline.SOURCE, generator_plan={'model': replay.dc.GENERATOR})
    teacher = dict(dialogue_act='NEW_TASK', intent='R1')
    labeled = dict(raw, luna=dict(teacher, model=replay.dc.LUNA, intent_probs=row()['teacher_probs']),
                   terra=dict(teacher, model=replay.dc.TERRA))
    teachers = {k: dict(teacher, model=labeled[k]['model'], issue=None, raw_intent='R1',
                        raw_dialogue_act='NEW_TASK') for k in ('luna', 'terra')}
    sample = dict(raw, **teacher, teachers=teachers, teacher_probs=row()['teacher_probs'],
                  agreement=True, split='train')
    monkeypatch.setattr(replay.pipeline, 'label_one', lambda *args: labeled)

    def verify(r):
        return replay._verify_row(r, {'x1': raw}, None, TABLE)

    assert verify(sample)['intent'] == 'R1'
    changed = dict(sample['teacher_probs'], R1=.7, R2=.2)
    with pytest.raises(ValueError, match='frozen target mismatch'):
        verify(dict(sample, teacher_probs=changed))
    labeled['terra']['intent'] = 'R2'
    with pytest.raises(ValueError, match='teacher disagreement'):
        verify(sample)
