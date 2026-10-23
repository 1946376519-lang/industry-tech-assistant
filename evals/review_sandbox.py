"""Offline review improvements and comparison preparation; no live mode."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path

from evals.controlled_cases import build_controlled_cases
from evals.numeric_guard import assess_numeric_case
from evals.semantic_holdout import build_holdout_cases
from evals.semantic_protocol import review_messages, validate_reviews
from evals.run_semantic_dataset import install_offline_guard, _unique_object, _invalid_constant


def audit_legacy_run(run):
    if not isinstance(run,dict) or not isinstance(run.get('results'),list) or not 1<=len(run['results'])<=100:
        raise ValueError('Invalid historical run')
    lookup={c['case_id']:c for c in build_controlled_cases()}
    seen=set();items=[]
    for row in run['results']:
        if not isinstance(row,dict) or not isinstance(row.get('case_id'),str) or row['case_id'] in seen:
            raise ValueError('Invalid historical item')
        key=row['case_id'];seen.add(key)
        projected={k:row.get(k) for k in ('case_id','claim_text','source_units')}
        # Also validates that no cross-case source IDs were smuggled into a replay.
        review_messages([projected],'baseline')
        projected['source_units']=[{k:u[k] for k in ('unit_id','text')} for u in projected['source_units']]
        selected=row.get('model_selection')
        check=validate_reviews({'reviews':[selected]} if selected is not None else {'reviews':[]},[projected],'baseline')[key]
        reference=deepcopy(lookup.get(key,{'origin':'public_unlabelled'}))
        if key in lookup:
            reference['claim_text']=row['claim_text']
            units=projected['source_units']
            reference['source_text']=units[0]['text'] if len(units)==1 else ''
        numeric=assess_numeric_case(reference)
        flags=list(check['flags'])
        if numeric['status']=='checked' and check['valid'] and numeric['rule_verdict']!=check['raw_model_verdict']:
            flags.append('numeric_rule_disagrees')
        edit=row.get('edit')
        if isinstance(edit,dict) and edit.get('before')=='至少' and edit.get('after')=='至多':
            flags.append('quantifier_edit_requires_context')
        items.append(dict(case_id=key,claim_text=row['claim_text'],source_units=deepcopy(projected['source_units']),
            raw_model_verdict=check['raw_model_verdict'],reason=check.get('reason'),
            protocol_valid=check['valid'],protocol_error=check['error'],
            review_flags=flags,numeric_guard=numeric,automatic_correction=False))
    return dict(summary=dict(items=len(items),model_calls=0,corrected_answers=0,
        numeric_checked=sum(i['numeric_guard']['status']=='checked' for i in items),
        numeric_disagreements=sum('numeric_rule_disagrees' in i['review_flags'] for i in items),
        soft_reason_flags=sum(any(f.startswith('reason_') for f in i['review_flags']) for i in items),
        quantifier_context_flags=sum('quantifier_edit_requires_context' in i['review_flags'] for i in items),
        items_needing_review=sum(bool(i['review_flags']) or not i['protocol_valid'] for i in items)),items=items)


def prepare_comparison(heldout, *, candidate_variant='revised'):
    if candidate_variant not in ('revised','simplified'):
        raise ValueError('Unknown candidate protocol')
    batches=[]
    for start in range(0,len(heldout),3):
        group=heldout[start:start+3]
        projected=[dict(case_id=c['case_id'],claim_text=c['claim_text'],
                        source_units=[dict(unit_id=c['case_id']+'_main',text=c['source_text'])]) for c in group]
        pair=f'p{start//3+1:03d}'
        variants=('baseline',candidate_variant) if start//3%2==0 else (candidate_variant,'baseline')
        for variant in variants:
            messages=review_messages(projected,variant)
            request=dict(model='deepseek-flash',messages=messages,response_format=dict(type='json_object'),
                         thinking=dict(type='disabled'),max_tokens=4096)
            body=json.dumps(request,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
            if len(body)>80000: raise ValueError('Prepared request too large')
            batches.append(dict(batch_id=pair+'_'+variant,pair_id=pair,variant=variant,
                case_ids=[c['case_id'] for c in group],request=request,
                prompt_sha256=hashlib.sha256(messages[0]['content'].encode()).hexdigest(),
                reserved_microcny=(len(body)+256)*2+4096*8))
    return dict(status='not_run',batches=batches,maximum_requests=len(batches),
        budget_estimate_cny=sum(b['reserved_microcny'] for b in batches)/1000000,
        rate_basis='conservative peak uncached input2/output8 CNY per million; recheck before live approval',
        scores=None,holdout_canonical_sha256=hashlib.sha256(json.dumps(heldout,ensure_ascii=False,sort_keys=True,
            separators=(',',':')).encode()).hexdigest(),
        scoring_scope='Two model variants on identical raw text; numeric side diagnostics excluded from model accuracy')


def build_sandbox(prior_run=None, public_cases=None, prior_dataset=None, *, candidate_variant='revised'):
    heldout=build_holdout_cases()
    audit=audit_legacy_run(prior_run) if prior_run is not None else dict(summary=dict(items=0,model_calls=0,corrected_answers=0),items=[])
    public=dict(fragments=[],source_summaries=[],rejections=[],limits={})
    if public_cases is not None:
        if not isinstance(prior_dataset,dict) or not isinstance(prior_dataset.get('public'),dict) or not isinstance(prior_dataset['public'].get('fragments'),list):
            raise ValueError('Prior public dataset required for exclusion')
        excluded=[]
        for f in prior_dataset['public']['fragments']:
            if not isinstance(f,dict) or not all(isinstance(f.get(k),str) for k in ('publication_number','section','paragraph_id')):
                raise ValueError('Invalid prior fragment')
            excluded.append(tuple(f[k] for k in ('publication_number','section','paragraph_id')))
        from evals.public_fragments import build_public_fragments
        public=build_public_fragments(public_cases,exclude_paragraphs=excluded,diverse=True)
    protocol=dict(version='semantic-review/2.0',relation_mapping=dict(entails='supported',counterexample='contradicted',not_established='insufficient'),
        lexical_flags='review hints only; no correction or semantic proof',numeric_scope='bound structured templates only')
    if candidate_variant=='simplified':
        protocol=dict(version='semantic-review/3.0',output_fields=['case_id','verdict','reason','unit_ids'],
            lexical_flags='bounded cues with local negation/quote suppression; review hints only, never correction',
            numeric_scope='bound structured templates only')
    return dict(schema_version='review-sandbox/1.0',created_at=datetime.now(timezone.utc).isoformat(),
        execution=dict(api_calls=0,models_loaded=False,mode='offline_preparation'),
        protocol=protocol,
        historical_audit=audit,holdout_cases=heldout,
        holdout_summary=dict(count=len(heldout),categories=dict(Counter(c['category'] for c in heldout)),
                             expected_labels=dict(Counter(c['expected_verdict'] for c in heldout)),model_evaluated=0),
        public=public,comparison=prepare_comparison(heldout,candidate_variant=candidate_variant))


def render_report(d):
    esc=lambda x:html.escape(str(x),quote=True)
    simplified=d['protocol']['version']=='semantic-review/3.0'
    explanation=('简化版只填一次最终判断，另给简短理由及原文编号；理由矛盾和问句只提示回看，不自动改答案。'
        if simplified else '原改进协议要求原文关系与最终标签一致；措辞提示不能证明对错，也不自动纠正模型。')
    p=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
       '<title>证据复核改进沙盒</title><style>body{font:16px/1.7 system-ui;max-width:1050px;margin:28px auto;padding:0 18px;color:#203e38;background:#f4f7f5}section,.notice{background:white;border:1px solid #d4e1d9;border-radius:12px;padding:18px;margin:18px 0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere}.notice{background:#fff0d6}h1{font-size:28px}h2{font-size:21px}blockquote{padding:12px;background:#eef4ee;border-left:4px solid #54836b;margin:12px 0}</style>',
       '<h1>证据复核改进沙盒</h1><p class="notice"><strong>尚未进行真实对照评测，API费用0元。</strong>下面是已保存回答的离线提示与新测试准备，没有新的模型准确率。</p>',
       '<p>'+explanation+'本次尚未调用模型。数值侧栏使用已给定的结构化模板数据，不是从任意专利独立抽数，不能混入模型准确率。</p>',
       '<p><a href="sandbox.json" download>下载沙盒记录</a></p>',
       '<h2>一、已保存回答的离线回看提示</h2><pre>'+esc(json.dumps(d['historical_audit']['summary'],ensure_ascii=False,indent=2))+'</pre>']
    for item in d['historical_audit']['items']:
        if not item['review_flags'] and item['protocol_valid']: continue
        p.append('<section><h2>'+esc(item['case_id'])+'</h2><p>主张：'+esc(item['claim_text'])+'</p><p>原模型标签：'+esc(item['raw_model_verdict'])+'；原理由：'+esc(item['reason'])+'</p><p>回看提示：'+esc(item['review_flags'])+'</p><p>数值诊断：'+esc(item['numeric_guard'])+'</p><strong>原答案未修改，本条未重新调用模型。</strong></section>')
    p.append('<h2>二、24条开发规则题</h2><p>题集在D033准备时未作答，随后已用于D034模型对照；再次使用只作开发回归，不能称未见新题或独立泛化评测。预期标签不发送给模型，本次预览尚未作答。</p>')
    for c in d['holdout_cases']:
        p.append('<section><details><summary>'+esc(c['case_id'])+' · '+esc(c['category'])+'</summary><blockquote>'+esc(c['source_text'])+'</blockquote><p>主张：'+esc(c['claim_text'])+'</p><p>规则预期：'+esc(c['expected_verdict'])+'；模型尚未作答</p></details></section>')
    p.append('<h2>三、排除旧片段后的公开材料</h2><p>只读旧快照，不联网补取；原文不改，所有改写仍无标准标签。相邻上下文可能与历史材料重叠，不声称所有文字均未见过。</p>')
    for f in d['public']['fragments']:
        p.append('<section><h2>'+esc(f['publication_number'])+' · '+esc(f['paragraph_id'])+'</h2><p>筛选类型：'+esc(f['selection_tags'])+'</p><blockquote>'+esc(f['text'])+'</blockquote>')
        if f.get('challenge_case'):
            p.append('<p>未标注改写：</p><blockquote>'+esc(f['challenge_case']['claim_text'])+'</blockquote>')
        p.append('<details><summary>来源与上下文</summary><pre>'+esc(json.dumps({k:v for k,v in f.items() if k not in ('identity_case','challenge_case')},ensure_ascii=False,indent=2))+'</pre></details></section>')
    p.append('<h2>四、后续请求预览（未执行）</h2><p>同一24题、相同原文与主张，原提示词和候选提示词各一份请求预览；共16请求，每批最多3题。不会向模型提供数值侧栏、预期答案或推导。这是已用题开发回归，不是新的独立效果证明。</p><p>按已记录保守费率预留 '+str(d['comparison']['budget_estimate_cny'])+' 元；真实运行另需重新核价与批准，本次没有新预算或API调用。当前评分：尚未运行。</p></html>')
    return ''.join(p)


def _read(path):
    if path.stat().st_size>2000000: raise ValueError('Input too large')
    return json.loads(path.read_text(encoding='utf-8-sig'),object_pairs_hook=_unique_object,parse_constant=_invalid_constant)


def main(argv=None):
    parser=argparse.ArgumentParser(description='离线复核改进沙盒；没有API执行开关。')
    parser.add_argument('--prior-run',type=Path)
    parser.add_argument('--public-input',type=Path)
    parser.add_argument('--prior-dataset',type=Path)
    parser.add_argument('--candidate-variant',choices=('revised','simplified'),default='revised')
    parser.add_argument('--output',type=Path,default=Path('outputs/review-sandbox'))
    args=parser.parse_args(argv)
    try:
        if args.output.exists() or args.output.is_symlink(): raise ValueError('Output must be new')
        d=build_sandbox(_read(args.prior_run) if args.prior_run else None,
            _read(args.public_input) if args.public_input else None,_read(args.prior_dataset) if args.prior_dataset else None,
            candidate_variant=args.candidate_variant)
        raw=json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
        rendered=render_report(d)
        args.output.mkdir(parents=True,exist_ok=False)
        (args.output/'sandbox.json').write_text(raw,encoding='utf-8')
        (args.output/'report.html').write_text(rendered,encoding='utf-8')
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,RecursionError):
        print('沙盒准备未完成：请检查旧记录、公开快照及新输出目录；API调用为0。')
        return 2
    print('已生成离线沙盒报告；没有调用API，尚无新对照成绩。')
    return 0


if __name__=='__main__':
    install_offline_guard()
    raise SystemExit(main())
