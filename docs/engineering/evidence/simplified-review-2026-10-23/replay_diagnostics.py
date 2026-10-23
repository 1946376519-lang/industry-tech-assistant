"""Read saved answers only; never reconstruct simplified model answers."""
from copy import deepcopy
import hashlib
import html
import json
from pathlib import Path
import sys

ROOT=Path.cwd()
sys.path.insert(0,str(ROOT))
from evals.semantic_protocol import simplified_reason_flags
from evals.run_semantic_dataset import install_offline_guard
install_offline_guard()

source=ROOT/'docs/engineering/evidence/paired-semantic-2026-10-23/results.json'
manifest=json.loads(source.with_name('manifest.json').read_text(encoding='utf-8'))
raw=source.read_bytes()
assert hashlib.sha256(raw).hexdigest()==manifest['files']['results.json']['sha256']
data=json.loads(raw)
before=deepcopy(data)
index={(r['case_id'],r['variant']):r for r in data['results']}
records=[]
for batch in data['batches']:
    for original in batch['raw_payload']['reviews']:
        old=index[(original['case_id'],batch['variant'])]
        flags=simplified_reason_flags(original['verdict'],original['reason'])
        records.append(dict(case_id=old['case_id'],historical_variant=old['variant'],
            historical_status=old['status'],raw_model_verdict=original['verdict'],
            reason=original['reason'],claim_text=old['claim_text'],source_units=deepcopy(old['source_units']),
            historical_protocol_error=old['error'],review_flags=flags,
            automatic_correction=False,source_response_unchanged=True))
flagged=[r for r in records if r['review_flags']]
assert len(records)==48 and len(flagged)==4
assert {(r['case_id'],r['historical_variant']) for r in flagged}=={
    ('H012','baseline'),('H015','baseline'),('H012','revised'),('H014','revised')}
assert data==before and source.read_bytes()==raw
out=ROOT/'outputs/simplified-review-2026-10-23'
result=dict(schema_version='simplified-reason-diagnostics/1.0',
    execution=dict(api_calls=0,api_cost_cny=0,models_loaded=False),
    provenance=dict(source_file='docs/engineering/evidence/paired-semantic-2026-10-23/results.json',
        source_sha256=hashlib.sha256(raw).hexdigest()),
    scope='Saved raw verdict/reason only, no source interpretation, no field removal, no new model answers',
    summary=dict(saved_responses=48,flagged_responses=4,distinct_flagged_case_ids=3,
        old_answers_corrected=0,new_model_accuracy=None),records=records,
    caveats=['Known development examples used to design the cues; not held-out semantic validation',
        'Flags do not prove errors; unflagged reasons are not certified correct',
        'Quotes, scope, paraphrases and complex negation may escape or confuse lexical checks'])
(out/'diagnostics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
esc=lambda x:html.escape(str(x),quote=True)
labels={'supported':'支持','contradicted':'反驳','insufficient':'信息不足'}
names={'baseline':'原版历史回答','revised':'上一改进版历史回答'}
flags={'reason_suggests_refutation':'理由在否定主张，标签却为支持',
       'reason_contains_unresolved_question':'理由留下了未完成的疑问',
       'reason_suggests_missing_evidence':'理由在说缺少证据，标签却作了确定判断',
       'reason_suggests_entailment':'理由在说支持，标签却没有选支持'}
parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
    '<title>简化协议：离线验证简报</title><style>body{font:16px/1.7 system-ui;max-width:980px;margin:26px auto;padding:0 18px;color:#203e38;background:#f4f7f5}section,.notice{background:white;border:1px solid #d4e1d9;border-radius:12px;padding:18px;margin:18px 0;overflow-wrap:anywhere}.notice{background:#fff0d6}blockquote{padding:12px;background:#eef4ee;border-left:4px solid #54836b;margin:12px 0}h1{font-size:28px}h2{font-size:21px}</style>',
    '<h1>简化协议：离线验证简报</h1><p class="notice"><strong>本轮API调用0次，费用0元，没有新模型准确率。</strong>检查的是旧回答中的理由措辞；原回答、标签、未完成状态和旧成绩全部保留。</p>',
    '<h2>简化了什么</h2><p>模型只填一次最终判断，另给简短理由和原文编号；程序保留题号、严格编号检查及原文复制。删除重复的证据关系字段，不自动容忍额外字段或错误引用。</p>',
    '<h2>离线检查发现什么</h2><p>在48条已保存回答中，4条出现回看提示，涉及3道题。其中3条理由否定主张但标签为支持，另1条理由留下疑问。它们是用于开发检查的已知样例，不能据此计算模型提升或新检查的准确率。</p>',
    '<p><a href="diagnostics.json" download>下载离线检查记录</a> · <a href="report.html">查看未执行的请求预览</a></p>']
for r in flagged:
    parts.append('<section><h2>'+r['case_id']+' · '+names[r['historical_variant']]+'</h2><p>待核主张：'+esc(r['claim_text'])+'</p><blockquote>'+esc(r['source_units'][0]['text'])+'</blockquote><p>原模型标签：'+labels[r['raw_model_verdict']]+'</p><p>原理由：'+esc(r['reason'])+'</p><p>回看提示：'+esc('；'.join(flags[f] for f in r['review_flags']))+'</p><strong>提示回看，原答案没有被程序改写。</strong></section>')
parts.append('<p>词法提示会漏报或误报，没有提示也不能保证含义正确。正式网页未改动；简化版提示词尚未真实调用模型验证。</p></html>')
(out/'diagnostics.html').write_text(''.join(parts),encoding='utf-8')
print(json.dumps(result['summary']))
