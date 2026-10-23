"""Offline protocol checks and review hints; never a semantic truth certificate."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re

RELATION_VERDICT={'entails':'supported','counterexample':'contradicted','not_established':'insufficient'}
LABELS=set(RELATION_VERDICT.values())
ROOT=Path(__file__).resolve().parents[1]


def _project_cases(cases):
    if not isinstance(cases,list) or not 1<=len(cases)<=3:
        raise ValueError('Expected one to three cases')
    projected=[]
    seen_cases=set()
    seen_units=set()
    for case in cases:
        if not isinstance(case,dict): raise ValueError('Invalid case')
        key=case.get('case_id')
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}',key) or key in seen_cases:
            raise ValueError('Invalid case identity')
        seen_cases.add(key)
        claim=case.get('claim_text')
        units=case.get('source_units')
        if not isinstance(claim,str) or not claim.strip() or len(claim)>4000 or not isinstance(units,list) or not 1<=len(units)<=3:
            raise ValueError('Invalid claim or source units')
        output=[]
        for unit in units:
            if not isinstance(unit,dict): raise ValueError('Invalid source unit')
            identifier,text=unit.get('unit_id'),unit.get('text')
            if (not isinstance(identifier,str) or not identifier.startswith(key+'_') or identifier in seen_units
                    or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,200}',identifier)
                    or not isinstance(text,str) or not text.strip() or len(text)>3000):
                raise ValueError('Invalid or cross-case source unit')
            seen_units.add(identifier)
            output.append(dict(unit_id=identifier,text=text))
        projected.append(dict(case_id=key,claim_text=claim,source_units=output))
    return projected


def review_messages(cases, variant):
    projected=_project_cases(cases)
    if variant=='baseline':
        prompt=ROOT/'docs/engineering/evidence/semantic-answer-2026-10-23/system-prompt.txt'
    elif variant=='revised':
        prompt=Path(__file__).with_name('semantic_review_prompt.txt')
    elif variant=='simplified':
        prompt=Path(__file__).with_name('semantic_simplified_prompt.txt')
    else:
        raise ValueError('Unknown protocol variant')
    return [dict(role='system',content=prompt.read_text(encoding='utf-8')),
            dict(role='user',content=json.dumps(dict(items=projected),ensure_ascii=False))]


def _reason_flags(verdict, reason):
    flags=[]
    if verdict=='contradicted' and any(cue in reason for cue in (
            '不能推出','无法推出','不足以证明','不足以支持','无法证明','不能证明','证据不足','无法判断','不能据此认定')):
        flags.append('reason_suggests_missing_evidence')
    if verdict=='insufficient' and re.search(r'(?<!不)(?:可推出|可以推出|能够推出|必然满足)',reason):
        flags.append('reason_suggests_entailment')
    return flags


def simplified_reason_flags(verdict, reason):
    """Bounded lexical review cues, not a semantic judge or an answer repair.

    Matching quotes and common local negation are suppressed conservatively.
    Scope, paraphrases, nested/unmatched quotes and double negation remain
    unresolved. A clean result is never evidence that a judgment is correct.
    Legacy variants deliberately keep their original hints unchanged.
    """
    if type(verdict) is not str or verdict not in LABELS or not isinstance(reason,str) or not reason.strip() or len(reason)>200:
        raise ValueError('Invalid verdict or reason for diagnostics')
    text=re.sub(r'“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|"[^"\n]*"', '', reason)
    negated=re.compile(r'(?:并非|不是|并不|不代表|不等于|没有发现|未发现|没有|并无|未能|不能|无法|不)(?:明确|直接)?$')
    def cue(pattern):
        return any(not negated.search(text[:m.start()].rstrip()) for m in re.finditer(pattern,text))
    missing=r'(?:不能|无法)推出(?!相反(?:的)?结论)|不足以证明|不足以支持|无法证明|不能证明|证据不足|无法判断|不能据此认定|无法支持|不能支持'
    refutation=r'(?:否定|反驳)(?:了)?(?:该|这一|这个)?主张|(?:构成|存在)(?:直接)?反例|明确相反|直接矛盾|不满足'
    entailment=r'(?:足以支持|支持)(?:该|这一|这个)?主张|(?:可|可以|能够)推出(?:该|这一|这个)?主张|必然满足'
    flags=[]
    if verdict in ('supported','contradicted') and cue(missing):
        flags.append('reason_suggests_missing_evidence')
    if verdict=='supported' and cue(refutation):
        flags.append('reason_suggests_refutation')
    if verdict in ('contradicted','insufficient') and cue(entailment):
        flags.append('reason_suggests_entailment')
    if re.search(r'[?？]',text):
        flags.append('reason_contains_unresolved_question')
    return flags


def validate_reviews(payload, cases, variant):
    """Keep raw output; hard protocol errors are incomplete, lexical flags are soft.

    No expected labels, numeric oracle, or rule outcome is read by this checker.
    A cue in a quoted/qualified reason can be a false alarm: it never changes the
    model verdict, correctness score or valid-response count automatically.
    """
    projected=_project_cases(cases)
    if variant not in ('baseline','revised','simplified'): raise ValueError('Unknown protocol variant')
    known={c['case_id']:c for c in projected}
    def empty(error):
        return dict(valid=False,error=error,model_verdict=None,raw_model_verdict=None,
            evidence_relation=None,reason=None,unit_ids=[],copied_evidence=[],flags=[],needs_review=True)
    results={key:empty('missing_item') for key in known}
    if not isinstance(payload,dict) or set(payload)!={'reviews'} or not isinstance(payload['reviews'],list):
        return {key:empty('invalid_envelope') for key in known}
    rows=payload['reviews']
    if len(rows)>3 or any(not isinstance(r,dict) or type(r.get('case_id')) is not str or r['case_id'] not in known for r in rows):
        return {key:empty('batch_scope_violation') for key in known}
    counts=Counter(r['case_id'] for r in rows)
    fields={'case_id','verdict','reason','unit_ids'} | ({'evidence_relation'} if variant=='revised' else set())
    for row in rows:
        key=row['case_id']
        value=empty('duplicate_item' if counts[key]>1 else 'invalid_item_contract')
        value.update(raw_model_verdict=row.get('verdict'),evidence_relation=row.get('evidence_relation'),
                     raw_item=deepcopy(row))
        results[key]=value
        if counts[key]>1: continue
        verdict,reason,ids=row.get('verdict'),row.get('reason'),row.get('unit_ids')
        if (set(row)!=fields or type(verdict) is not str or verdict not in LABELS
                or not isinstance(reason,str) or not reason.strip() or len(reason)>200
                or not isinstance(ids,list) or len(ids)>3): continue
        units={u['unit_id']:u for u in known[key]['source_units']}
        if not all(type(i) is str and i in units for i in ids) or len(ids)!=len(set(ids)) or verdict!='insufficient' and not ids:
            continue
        if variant=='revised':
            relation=row['evidence_relation']
            if type(relation) is not str or relation not in RELATION_VERDICT: continue
            if RELATION_VERDICT[relation]!=verdict:
                value.update(error='relation_verdict_mismatch',flags=['relation_verdict_mismatch'],reason=reason)
                continue
        flags=simplified_reason_flags(verdict,reason) if variant=='simplified' else _reason_flags(verdict,reason)
        value.update(valid=True,error=None,model_verdict=verdict,reason=reason,unit_ids=list(ids),
            copied_evidence=[deepcopy(units[i]) for i in ids],flags=flags,needs_review=bool(flags))
    return results
