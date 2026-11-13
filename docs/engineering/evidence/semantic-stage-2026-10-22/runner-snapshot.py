"""Bounded one-off experiment; --live requires this run's explicit authorization."""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path.cwd()
if not (ROOT / 'evals/budget.py').is_file():
    raise RuntimeError('Run from the project root')
sys.path.insert(0, str(ROOT))
from evals.budget import BudgetedFlashClient, BudgetError

PREP = ROOT / 'outputs/stage-test-2026-10-22'
LABELS = ('supported', 'contradicted', 'insufficient')


def validate(payload, case):
    if not isinstance(payload, dict) or set(payload) != {'case_id', 'verdict', 'reason', 'unit_ids'}:
        raise ValueError('field_mismatch')
    if payload['case_id'] != case['case_id'] or payload['verdict'] not in LABELS:
        raise ValueError('identity_or_verdict')
    reason, identifiers = payload['reason'], payload['unit_ids']
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 200:
        raise ValueError('reason_length')
    if (not isinstance(identifiers, list) or len(identifiers) > 3
            or any(type(value) is not str or value != 'u000001' for value in identifiers)
            or len(set(identifiers)) != len(identifiers)
            or payload['verdict'] != 'insufficient' and not identifiers):
        raise ValueError('unit_selection')
    return deepcopy(payload)


def summarize(data):
    completed = [row for row in data['results'] if row['status'] == 'completed']
    matched = [row for row in completed if row['matches_predefined_label']]
    matrix = {expected: {actual: 0 for actual in LABELS} for expected in LABELS}
    for row in completed:
        matrix[row['expected_verdict']][row['model_selection']['verdict']] += 1
    return dict(planned=18, attempted=data['ledger']['calls'], structurally_valid=len(completed),
        predefined_label_matches=len(matched), label_comparison_denominator=18,
        incomplete=18 - len(completed), mismatched_ids=[row['case_id'] for row in completed if not row['matches_predefined_label']],
        contradiction_called_supported=[row['case_id'] for row in completed
            if row['expected_verdict'] == 'contradicted' and row['model_selection']['verdict'] == 'supported'],
        confusion_matrix=matrix, categories={category: dict(planned=6,
            structurally_valid=sum(row['category'] == category for row in completed),
            predefined_label_matches=sum(row['category'] == category for row in matched))
            for category in ('negation', 'numbers', 'scope')},
        charged_upper_cny=data['ledger']['charged_upper_cny'],
        known_usage={key: sum(row['usage'][key] for row in data['results'] if row.get('usage'))
            for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
        unknown_usage_attempts=sum(row['status'] != 'not_run' and row.get('usage') is None for row in data['results']))


def write_json(path, payload):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
            prefix='stage-', suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def render(data):
    esc = lambda value: html.escape(str(value), quote=True)
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>中文语义阶段测试简报</title><style>body{font:16px/1.7 system-ui;max-width:1050px;margin:28px auto;padding:0 18px;color:#203e38;background:#f5f8f5}section{background:white;padding:18px;border:1px solid #dbe5de;border-radius:10px;margin:18px 0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}h1{font-size:27px}h2{font-size:20px}</style>',
        '<h1>中文语义阶段测试简报</h1><p>给定明确核对规则的18条合成对照；标签由助手编写并经另一助手审阅，尚无领域专家标注。结构合规和标签一致分别记录。</p>',
        '<pre>' + esc(json.dumps(data['summary'], ensure_ascii=False, indent=2)) + '</pre>']
    for row in data['results']:
        parts.extend(['<section><h2>' + esc(row['case_id']) + ' · ' + esc(row['category']) + '</h2>',
            '<p>原文：' + esc(row['source_text']) + '</p><p>待核结论：' + esc(row['claim_text']) + '</p>',
            '<p>预设标签：' + esc(row['expected_verdict']) + '；状态：' + esc(row['status']) + '</p>'])
        if row.get('model_selection'):
            parts.extend(['<p>模型判断：' + esc(row['model_selection']['verdict']) + '</p>',
                '<p>模型理由：' + esc(row['model_selection']['reason']) + '</p>',
                '<p>与预设标签一致：' + esc(row['matches_predefined_label']) + '</p>'])
            for citation in row['copied_evidence']:
                parts.append('<blockquote>' + esc(citation['text']) + '</blockquote>')
        if row.get('error'):
            parts.append('<p>未完成原因：' + esc(row['error']) + '</p>')
        parts.append('</section>')
    parts.append('<p>费用为高峰未缓存费率下的保守估计，不是平台账单。测试不代表真实专利长文、复合主张或产业适用性已获验证。未自动修改正式产品。</p></html>')
    return ''.join(parts)


async def run(args):
    if args.budget != 1 or args.max_calls != 18:
        raise ValueError('Only the approved 18-call / 1-CNY experiment is allowed')
    cases = json.loads((ROOT / 'evals/semantic_stage_cases.json').read_text(encoding='utf-8'))
    preparation = json.loads((PREP / 'preparation.json').read_text(encoding='utf-8'))
    preview = json.loads((PREP / 'requests-preview.json').read_text(encoding='utf-8'))
    fingerprint = hashlib.sha256(json.dumps(cases, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if fingerprint != preparation['cases_fingerprint'] or len(cases) != 18 or len(preview) != 18:
        raise ValueError('Frozen cases changed')
    for case, proposed in zip(cases, preview):
        system_hash = hashlib.sha256(proposed['request']['messages'][0]['content'].encode('utf-8')).hexdigest()
        if system_hash != preparation['prompt_sha256']:
            raise ValueError('Frozen system prompt changed')
        user = json.loads(proposed['request']['messages'][1]['content'])
        if user != {'case_id': case['case_id'], 'claim_text': case['claim_text'],
                    'source_units': [{'unit_id': 'u000001', 'text': case['source_text']}]}:
            raise ValueError('Preview differs from blinded cases')
        if proposed['request']['max_tokens'] != 4096 or proposed['request']['thinking'] != {'type': 'disabled'}:
            raise ValueError('Preview settings changed')
    if args.output.exists():
        raise ValueError('Use the newly approved empty run directory; no automatic resume')
    from app.config import load_settings
    settings = load_settings()
    if not settings.configured:
        raise ValueError('DeepSeek is not configured')
    client = BudgetedFlashClient(args.output, api_key=settings.api_key, max_calls=18, budget_cny=1)
    data = dict(schema_version='chinese-semantic-stage/1.0', experiment_role='semantic_judge',
        authorization=dict(maximum_attempts=18, budget_cny=1, provider='DeepSeek Flash', automatic_retries=False,
            scope='18 reviewed synthetic cases, not a production feature'),
        started_at=datetime.now(timezone.utc).isoformat(), finished_at=None,
        requested_model='deepseek-flash', cases_fingerprint=fingerprint,
        label_origin='assistant-authored synthetic cases, reviewed by another assistant; no domain-expert labels',
        prompt_sha256=preparation['prompt_sha256'], pricing_checked_on='2026-10-22',
        pricing_source=preparation['documented_version_source'], returned_model_versions=[],
        ledger=client.snapshot(), results=[dict(deepcopy(case), status='not_run', model_selection=None,
            copied_evidence=[], matches_predefined_label=None, error=None, usage=None, provider_response_model=None)
            for case in cases], stop_reason=None, summary={})
    try:
        data['summary'] = summarize(data)
        write_json(args.output / 'results.json', data)
        for row, proposed in zip(data['results'], preview):
            try:
                reply = await client.call(proposed['request']['messages'], task_id=row['case_id'], stage='generate')
            except BudgetError:
                data['stop_reason'] = 'budget_or_attempt_gate'
                break
            row.update(status='failed', error=reply['error'], usage=reply['usage'],
                provider_response_model=reply['provider_response_model'], cost_upper_cny=reply['cost_cny'],
                raw_model_selection=reply['payload'])
            if reply['ok']:
                try:
                    selected = validate(reply['payload'], row)
                    row.update(status='completed', error=None, model_selection=selected,
                        copied_evidence=[{'unit_id': identifier, 'text': row['source_text']} for identifier in selected['unit_ids']],
                        matches_predefined_label=selected['verdict'] == row['expected_verdict'])
                except ValueError:
                    row['error'] = 'invalid_semantic_contract'
            data['ledger'] = client.snapshot()
            data['returned_model_versions'] = sorted({item['provider_response_model'] for item in data['results'] if item['provider_response_model']})
            data['summary'] = summarize(data)
            write_json(args.output / 'results.json', data)
            print(row['case_id'] + ': ' + row['status'] + ', attempts=' + str(data['ledger']['calls']), flush=True)
            if row['error'] in {'provider_auth', 'insufficient_balance', 'rate_limited', 'usage_exceeds_reservation'}:
                data['stop_reason'] = row['error']
                break
        data['finished_at'] = datetime.now(timezone.utc).isoformat()
        data['ledger'] = client.snapshot()
        data['summary'] = summarize(data)
        write_json(args.output / 'results.json', data)
        (args.output / 'report.html').write_text(render(data), encoding='utf-8')
        print(json.dumps(data['summary'], ensure_ascii=False), flush=True)
    finally:
        client.close()


def self_test():
    case = {'case_id': 'S001'}
    valid = dict(case_id='S001', verdict='supported', reason='原文明示条件。', unit_ids=['u000001'])
    assert validate(valid, case) == valid
    mutations = [dict(valid, case_id='S002'), dict(valid, verdict='maybe'), dict(valid, reason=''),
        dict(valid, reason='字' * 201), dict(valid, unit_ids=[]), dict(valid, unit_ids=['u000002']),
        dict(valid, unit_ids=['u000001', 'u000001']), dict(valid, quote='invented')]
    for invalid in mutations:
        try:
            validate(invalid, case)
        except ValueError:
            pass
        else:
            raise AssertionError('Invalid result accepted')
    assert validate(dict(valid, verdict='insufficient', unit_ids=[]), case)['unit_ids'] == []
    print('Protocol self-check: 10 cases passed; no model or settings loaded')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test', action='store_true')
    mode.add_argument('--live', action='store_true')
    parser.add_argument('--budget', type=int, default=1)
    parser.add_argument('--max-calls', type=int, default=18)
    parser.add_argument('--output', type=Path, default=Path('outputs/semantic-stage-live-2026-10-22'))
    arguments = parser.parse_args()
    if arguments.self_test:
        self_test()
    else:
        asyncio.run(run(arguments))
