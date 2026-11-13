import importlib
import json
from copy import deepcopy


def module():
    return importlib.import_module('evals.review_sandbox')


def old_case():
    return dict(case_id='C005',group='controlled',claim_text='本次同一试验记录的样片厚度不低于10毫米且不超过40毫米。',
        source_units=[dict(unit_id='C005_main',text='本次同一试验记录的样片厚度不低于20毫米且不超过30毫米。')],
        model_selection=dict(case_id='C005',verdict='contradicted',reason='范围不同，与原文矛盾。',unit_ids=['C005_main']))


def test_numeric_diagnostic_never_rewrites_or_rescores_legacy_answers():
    original={'results':[old_case()]}
    before=deepcopy(original)
    r=module().audit_legacy_run(original)
    assert original==before
    item=r['items'][0]
    assert item['raw_model_verdict']=='contradicted'
    assert item['numeric_guard']['rule_verdict']=='supported'
    assert 'numeric_rule_disagrees' in item['review_flags']
    assert r['summary']['model_calls']==0 and r['summary']['corrected_answers']==0


def test_guard_declines_when_legacy_text_does_not_match_structured_case():
    row=old_case();row['claim_text']='其他对象厚度为10毫米。'
    r=module().audit_legacy_run({'results':[row]})
    assert r['items'][0]['numeric_guard']['rule_verdict'] is None


def test_historical_unit_extra_fields_never_enter_new_audit_output():
    row=old_case();row['source_units'][0]['need_snapshot']='PRIVATE_SENTINEL'
    result=module().audit_legacy_run({'results':[row]})
    assert 'PRIVATE_SENTINEL' not in json.dumps(result)
    assert set(result['items'][0]['source_units'][0])=={'unit_id','text'}


def test_offline_builder_freezes_same_blinded_holdout_for_two_variants(tmp_path):
    out=tmp_path/'new'
    assert module().main(['--output',str(out)])==0
    d=json.loads((out/'sandbox.json').read_text(encoding='utf-8'))
    assert len(d['holdout_cases'])==24 and len(d['comparison']['batches'])==16
    assert d['execution']['api_calls']==0 and d['comparison']['status']=='not_run'
    previews=d['comparison']['batches']
    baseline={b['pair_id']:b['request']['messages'][1]['content'] for b in previews if b['variant']=='baseline'}
    revised={b['pair_id']:b['request']['messages'][1]['content'] for b in previews if b['variant']=='revised'}
    assert baseline==revised and len(baseline)==8
    for body in baseline.values():
        assert all(set(c)=={'case_id','claim_text','source_units'} for c in json.loads(body)['items'])
    assert d['comparison']['budget_estimate_cny'] < 1
    assert '尚未进行真实对照评测' in (out/'report.html').read_text(encoding='utf-8')


def test_cli_audits_saved_run_without_mutating_it(tmp_path):
    source=tmp_path/'old.json';raw=json.dumps({'results':[old_case()]},ensure_ascii=False).encode()
    source.write_bytes(raw)
    out=tmp_path/'new'
    assert module().main(['--prior-run',str(source),'--output',str(out)])==0
    assert source.read_bytes()==raw


def test_existing_output_is_never_overwritten(tmp_path):
    out=tmp_path/'old';out.mkdir();(out/'sandbox.json').write_bytes(b'keep')
    assert module().main(['--output',str(out)])==2
    assert (out/'sandbox.json').read_bytes()==b'keep'


def test_invalid_saved_run_does_not_become_success_report(tmp_path):
    source=tmp_path/'old.json';source.write_text('{"results":[null]}',encoding='utf-8')
    out=tmp_path/'new'
    assert module().main(['--prior-run',str(source),'--output',str(out)])==2
    assert not (out/'sandbox.json').exists()
