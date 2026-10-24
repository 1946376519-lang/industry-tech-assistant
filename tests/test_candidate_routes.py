"""Frozen synthetic sources; no network or real model usage."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.paper_models import RetrievalError


def route_input():
    return json.loads((Path(__file__).parent/'fixtures/candidate_routes_input.json').read_text(encoding='utf-8'))


def sized_route_input(count):
    from app.patent_evidence import patent_source_hash
    value=route_input()
    while len(value['materials'])<count:
        material=deepcopy(value['materials'][0])
        material['publication_number']=f"CN10583596{len(value['materials'])}A"
        material['source_snapshot']['publication_number']=material['publication_number']
        digest=patent_source_hash(material['source_snapshot'])
        material['source_hash']=digest;material['comparison']['parent_evidence']['source_hash']=digest
        value['materials'].append(material)
    value['materials']=value['materials'][:count]
    value['selected_ids']=[m['publication_number'] for m in value['materials']]
    return value


def selection(refs=None):
    return dict(routes=[dict(route_id='r0001',title='候选风冷思路',target_problem='降低电机温度',
        proposal='考虑外加散热结构，效果需试验。',technical_basis=[dict(text='依据给定原文进一步调查。',
        reference_ids=refs or ['e000001'])],assumptions=['需要安装空间。'],gaps=['现场负载未知。'],
        verification_steps=['记录相同负载下的温度并比较。'])],no_route_reason=None,open_questions=['现场工况是什么？'])


def prepare(value=None):
    from app.candidate_routes import prepare_routes
    from app.candidate_routes_models import CandidateRoutesInput
    return prepare_routes(CandidateRoutesInput.model_validate(value or route_input()))


def test_prepare_rebuilds_cross_patent_registry_and_keeps_full_conditions():
    p=prepare()
    assert len(p['reference_registry'])==3
    assert [r['reference_id'] for r in p['reference_registry']]==['e000001','e000002','e000003']
    assert len({r['publication_number'] for r in p['reference_registry']})==3
    assert {r['unit_id'] for r in p['reference_registry']}=={'u000003'}
    assert {r['start'] for r in p['reference_registry']}=={7}
    assert {r['quote'] for r in p['reference_registry']}=={'重复。'}
    assert 'source_snapshot' not in p['model_payload']
    assert all('source_snapshot' not in item for item in p['model_payload']['materials'])


@pytest.mark.parametrize('count',[1,2,3,5])
def test_small_valid_material_sets_keep_conditions_and_single_source_kind(count):
    from app.candidate_routes import expand_routes
    value=sized_route_input(count)
    prepared=prepare(value)
    route=expand_routes(selection(),prepared)[0]
    assert len(prepared['reference_registry'])==count
    assert route['kind']=='application_inference'
    assert route['source_ids']==value['selected_ids'][:1]
    assert len(route['condition_comparisons'])==len(value['conditions'])
    assert [row['comparisons'][0]['status'] for row in route['condition_comparisons']]==['consistent','insufficient']
    assert route['has_information_gap'] is True


def test_two_selected_with_one_ready_retains_explicit_exclusion():
    value=route_input()
    value['selected_ids']=value['selected_ids'][:2]
    value['materials']=value['materials'][:1]
    value['excluded']=[dict(publication_number=value['selected_ids'][1],title='合成排除材料',
                            availability='missing_comparison',reasons=['尚未生成'])]
    prepared=prepare(value)
    assert len(prepared['reference_registry'])==1
    assert prepared['input_snapshot']['excluded']==value['excluded']


@pytest.mark.parametrize('change',[
    lambda v:v['materials'][0]['source_snapshot']['claims'][0].update(text='改过的原文'),
    lambda v:v['materials'][0]['evidence']['model_draft']['technical_points'][0]['citations'][0].update(unit_id='u000001'),
    lambda v:v['materials'][0]['comparison']['comparisons'][0].update(status='consistent',explanation='被修改的解释'),
    lambda v:v['materials'][0]['comparison']['conditions'][0].update(text='不同的企业条件'),
    lambda v:v['materials'][0]['comparison']['parent_evidence'].update(source_hash='0'*64),
    lambda v:v['materials'][0]['source_snapshot'].update(provider='另一个来源'),
])
def test_changed_source_or_adopted_mapping_is_rejected(change):
    value=route_input();change(value)
    with pytest.raises((RetrievalError,ValueError)):
        prepare(value)


def test_local_condition_ids_can_differ_if_exact_condition_values_match():
    value=route_input();c=value['materials'][1]['comparison']
    for i,item in enumerate(c['conditions']):
        old=item['condition_id'];item['condition_id']=f'c{20+i:04d}'
        next(x for x in c['comparisons'] if x['condition']['condition_id']==old)['condition']['condition_id']=item['condition_id']
        next(x for x in c['model_selection']['comparisons'] if x['condition_id']==old)['condition_id']=item['condition_id']
    assert prepare(value)['materials_index'][1]['condition_comparisons'][0]['condition']['condition_id']=='c0001'


def test_expansion_copies_quotes_and_every_condition_and_flags_multi_source():
    from app.candidate_routes import expand_routes
    p=prepare();rows=expand_routes(selection(['e000001','e000002']),p)
    assert rows[0]['source_ids']==route_input()['selected_ids'][:2]
    assert rows[0]['kind']=='cross_source_inference'
    assert rows[0]['technical_basis'][0]['citations']==p['reference_registry'][:2]
    checks=rows[0]['condition_comparisons']
    assert len(checks)==2 and all(len(x['comparisons'])==2 for x in checks)
    assert rows[0]['mandatory_conflict'] is True
    assert rows[0]['has_information_gap'] is True


@pytest.mark.parametrize('change',[
    lambda v:v['routes'][0]['technical_basis'][0].update(reference_ids=['u000003']),
    lambda v:v['routes'][0]['technical_basis'][0].update(reference_ids=['e000001','e000001']),
    lambda v:v['routes'][0].update(quote='模型抄写原文'),
    lambda v:v.update(routes=v['routes']*2),
    lambda v:v['routes'][0].update(verification_steps=[]),
    lambda v:v['routes'][0].update(title=' '),
])
def test_invalid_route_output_is_rejected(change):
    from app.candidate_routes import expand_routes
    value=selection();change(value)
    with pytest.raises(ValueError): expand_routes(value,prepare())


def test_no_route_requires_reason_and_questions():
    from app.candidate_routes import expand_routes
    value=dict(routes=[],no_route_reason='现有材料不足。',open_questions=['需要什么工况资料？'])
    assert expand_routes(value,prepare())==[]
    for key in ['no_route_reason','open_questions']:
        bad=deepcopy(value);bad[key]=None if key=='no_route_reason' else []
        with pytest.raises(ValueError): expand_routes(bad,prepare())


def test_actual_serialized_model_payload_limit_precedes_call():
    value=route_input()
    for m in value['materials']:
        m['evidence']['model_draft']['technical_points']*=5
        for item in m['evidence']['model_draft']['technical_points']:item['text']='长'*500
        m['evidence']['model_draft']['conditions']=deepcopy(m['evidence']['model_draft']['technical_points'])
        m['evidence']['model_draft']['limitations']=deepcopy(m['evidence']['model_draft']['technical_points'])
        m['evidence']['model_draft']['inferences']=deepcopy(m['evidence']['model_draft']['technical_points'])
    with pytest.raises(RetrievalError) as err: prepare(value)
    assert err.value.code=='route_input_limit'
