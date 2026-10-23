"""Single-verdict protocol and conservative, non-correcting review hints."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from evals.semantic_protocol import review_messages,validate_reviews


def cases():
    return [dict(case_id='T001',claim_text='厚度为7.5微米。',expected_verdict='not sent',
        oracle={'not':'sent'},source_units=[dict(unit_id='T001_main',text='厚度为0.075毫米。')])]


def row(**changes):
    return dict(dict(case_id='T001',verdict='supported',reason='原文支持主张。',unit_ids=['T001_main']),**changes)


def test_simplified_messages_have_one_verdict_and_hide_private_fields():
    messages=review_messages(cases(),'simplified')
    assert json.loads(messages[1]['content'])=={'items':[dict(case_id='T001',claim_text='厚度为7.5微米。',
        source_units=[dict(unit_id='T001_main',text='厚度为0.075毫米。')])]}
    assert 'case_id、verdict、reason、unit_ids四个字段' in messages[0]['content']
    assert 'evidence_relation' not in messages[0]['content']


def test_four_fields_are_valid_without_weakening_citation_checks():
    data={'reviews':[row(verdict='contradicted',reason='原文直接否定主张。')]}
    before=deepcopy(data)
    r=validate_reviews(data,cases(),'simplified')['T001']
    assert r['valid'] and r['model_verdict']=='contradicted'
    assert r['copied_evidence']==cases()[0]['source_units']
    assert data==before


@pytest.mark.parametrize('change',[
    {'evidence_relation':'counterexample'}, {'unit_ids':['T002_main']},
    {'unit_ids':['T001_main','T001_main']}, {'unit_ids':[]},
    {'verdict':[]}, {'reason':'字'*201}, {'quote':'do not copy'},
    {'evidence_relation':None}, {'reason':' '},
])
def test_new_protocol_still_rejects_extra_fields_and_invalid_items(change):
    r=validate_reviews({'reviews':[row(**change)]},cases(),'simplified')['T001']
    assert not r['valid'] and r['model_verdict'] is None


@pytest.mark.parametrize('verdict,reason,flag',[
    ('supported','0.075毫米等于75微米，而非7.5微米；原文数值否定主张。','reason_suggests_refutation'),
    ('supported','3毫米等于3000微米，不满足“不超过2999微米”，原文直接否定该主张。','reason_suggests_refutation'),
    ('supported','0.075毫米换算为75微米，而非7.5微米，明确相反。','reason_suggests_refutation'),
    ('supported','原文不足以支持主张。','reason_suggests_missing_evidence'),
    ('contradicted','原文不能推出该结论。','reason_suggests_missing_evidence'),
    ('contradicted','原文足以支持主张。','reason_suggests_entailment'),
    ('insufficient','原文能够推出主张。','reason_suggests_entailment'),
    ('supported','上限15毫米，满足不超过12毫米？','reason_contains_unresolved_question'),
])
def test_clear_reason_label_tensions_are_hints_only(verdict,reason,flag):
    r=validate_reviews({'reviews':[row(verdict=verdict,reason=reason)]},cases(),'simplified')['T001']
    assert r['valid'] and r['model_verdict']==r['raw_model_verdict']==verdict
    assert flag in r['flags'] and r['needs_review']
    assert r['reason']==reason


@pytest.mark.parametrize('reason',[
    '原文并不否定主张。', '原文不能直接否定主张。',
    '不存在直接反例，原文支持主张。', '原文没有发现明确相反的记载。',
    '“原文否定主张”是错误读法，原文支持主张。',
    '并非不能证明主张，原文明示支持。',
    '原文没有否定该主张，仍然一致。',
    '并非与主张相反，范围不超过10毫米、不低于5毫米。',
    '单位不同但换算后与主张一致。',
    '原文而非外部知识支持该主张。',
    '不能推出相反结论，因此原文支持主张。',
])
def test_common_negation_and_quotation_do_not_trigger_new_refutation_hints(reason):
    r=validate_reviews({'reviews':[row(reason=reason)]},cases(),'simplified')['T001']
    assert r['valid'] and r['flags']==[] and not r['needs_review']


def test_simplified_missing_duplicate_and_unknown_cases_remain_unfinished():
    other=dict(case_id='T002',claim_text='另一主张',source_units=[dict(unit_id='T002_main',text='另一原文')])
    r=validate_reviews({'reviews':[row()]},cases()+[other],'simplified')
    assert r['T001']['valid'] and r['T002']['error']=='missing_item'
    assert validate_reviews({'reviews':[row(),row()]},cases(),'simplified')['T001']['error']=='duplicate_item'
    assert validate_reviews({'reviews':[row(case_id='unknown')]},cases(),'simplified')['T001']['error']=='batch_scope_violation'


def test_saved_baseline_and_revised_results_reproduce_without_new_hints():
    path=Path(__file__).resolve().parents[1]/'docs/engineering/evidence/paired-semantic-2026-10-23/results.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    mapping={(r['case_id'],r['variant']):r for r in data['results']}
    for batch in data['batches']:
        members=[mapping[(i,batch['variant'])] for i in batch['case_ids']]
        check=validate_reviews(batch['raw_payload'],members,batch['variant'])
        for member in members:
            r=check[member['case_id']]
            valid=member['status']=='completed'
            raw=next(i for i in batch['raw_payload']['reviews'] if i['case_id']==member['case_id'])
            assert r==dict(valid=valid,error=member['error'],model_verdict=member['model_verdict'],
                raw_model_verdict=member['raw_model_verdict'],evidence_relation=member['evidence_relation'],
                reason=member['reason'],unit_ids=raw['unit_ids'] if valid else [],
                copied_evidence=member['copied_evidence'],flags=member['flags'],
                needs_review=bool(member['flags']) or not valid,raw_item=raw)
    for batch in data['requests']:
        members=[mapping[(i,batch['variant'])] for i in batch['case_ids']]
        assert review_messages(members,batch['variant'])==batch['request']['messages']


def test_default_comparison_still_reproduces_frozen_preview_exactly():
    from evals.review_sandbox import prepare_comparison
    from evals.semantic_holdout import build_holdout_cases
    path=Path(__file__).resolve().parents[1]/'docs/engineering/evidence/review-sandbox-2026-10-23/sandbox.json'
    old=json.loads(path.read_text(encoding='utf-8'))
    assert prepare_comparison(build_holdout_cases())==old['comparison']


def test_explicit_simplified_cli_prepares_blinded_requests_with_zero_calls(tmp_path):
    from evals.review_sandbox import main
    out=tmp_path/'simplified'
    assert main(['--candidate-variant','simplified','--output',str(out)])==0
    d=json.loads((out/'sandbox.json').read_text(encoding='utf-8'))
    assert d['execution']['api_calls']==0 and d['protocol']['version']=='semantic-review/3.0'
    assert d['comparison']['status']=='not_run' and d['comparison']['scores'] is None
    assert {b['variant'] for b in d['comparison']['batches']}=={'baseline','simplified'}
    a={b['pair_id']:b['request']['messages'][1] for b in d['comparison']['batches'] if b['variant']=='baseline'}
    b={b['pair_id']:b['request']['messages'][1] for b in d['comparison']['batches'] if b['variant']=='simplified'}
    assert a==b and len(a)==8
    text=(out/'report.html').read_text(encoding='utf-8')
    assert 'D034' in text and '简化版' in text and '本次尚未调用模型' in text
