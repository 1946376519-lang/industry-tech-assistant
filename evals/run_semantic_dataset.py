"""Build an offline, traceable test dataset. There is no model execution mode."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import sys

from evals.controlled_cases import build_controlled_cases

VERDICTS = {'supported': '支持', 'contradicted': '冲突', 'insufficient': '信息不足', None: '待确认，无预期标签'}
LIMITS = [
    '这是离线题集构建，尚未运行模型，不提供模型准确率或通过率。',
    '合成题的预期判断只来自明确区间或受控文字模板，不是专家标注。',
    '区间规则只用于同一对象、同一试验、同一口径的精确金额和长度，不解析任意专利文字。',
    '温度/温差、百分比、约数和复杂条件不进入数值自动判定。',
    '真实原文的逐字对照只验证文字保真；改写挑战没有自动标准答案，不证明工程效果。',
    '公开专利来自已保存的便利样本，不代表行业覆盖、专利当前状态或独立实验结果。',
]


def install_offline_guard():
    def guard(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind'):
            raise RuntimeError('OfflineDatasetOnly')
    sys.addaudithook(guard)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError('Non-finite JSON constant')


def build_dataset(public_cases=None):
    from evals.public_fragments import build_public_fragments
    controlled = build_controlled_cases()
    public = build_public_fragments(public_cases) if public_cases is not None else dict(
        schema='public-patent-fragments/1.0', source_summaries=[], fragments=[], rejections=[], limits=[])
    fragments = public['fragments']
    return dict(schema_version='offline-semantic-dataset/1.0',
        created_at=datetime.now(timezone.utc).isoformat(),
        execution=dict(mode='offline_dataset_build', api_calls=0, model_evaluated=0, weights_loaded=False),
        summary=dict(synthetic_cases=len(controlled), categories=dict(Counter(c['category'] for c in controlled)),
            synthetic_expected_labels=dict(Counter(c['expected_verdict'] for c in controlled)),
            public_sources=len(public['source_summaries']), public_fragments=len(fragments),
            public_identity_controls=len(fragments),
            public_unlabelled_challenges=sum(bool(f.get('challenge_case')) for f in fragments),
            model_evaluated=0),
        controlled_cases=controlled, public=public, limitations=list(LIMITS))


def render_report(data):
    esc = lambda value: html.escape(str(value), quote=True)
    s = data['summary']
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>中文证据核对题集</title><style>',
        'body{font:16px/1.7 system-ui,sans-serif;max-width:1050px;margin:30px auto;padding:0 18px;background:#f4f7f5;color:#183c34}',
        'section,.notice{background:white;border:1px solid #d4e1d9;border-radius:12px;padding:20px;margin:20px 0;overflow-wrap:anywhere}',
        '.notice{background:#fff1d7}summary{cursor:pointer;font-weight:bold}h1{font-size:28px}h2{font-size:22px}',
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.7 system-ui}blockquote{margin:12px 0;padding:12px;border-left:4px solid #558b73;background:#f1f6f2}',
        '</style><h1>中文证据核对题集</h1>',
        '<p class="notice"><strong>尚未运行模型，API费用0元。</strong>这里展示题目与预期关系，不是模型测试成绩，不能计算准确率。</p>',
        '<p>规则明确的合成题 <strong>' + str(s['synthetic_cases']) + '</strong> 条；真实专利 ' + str(s['public_sources']) +
        ' 件、片段 ' + str(s['public_fragments']) + ' 段；无标签改写挑战 ' + str(s['public_unlabelled_challenges']) + ' 条。</p>',
        '<p><a href="dataset.json" download>下载完整题集JSON</a></p>',
        '<ul>' + ''.join('<li>' + esc(x) + '</li>' for x in data['limitations']) + '</ul>',
        '<h2>一、合成规则题</h2><p>仅在固定模板内推导预期判断；原文与主张不是实际专利内容。</p>']
    for c in data['controlled_cases']:
        parts.extend(['<section><details><summary>' + esc(c['case_id']) + ' · ' + esc(c['category']) +
            ' · 预期：' + VERDICTS[c['expected_verdict']] + '</summary>',
            '<p>合成原文：</p><blockquote>' + esc(c['source_text']) + '</blockquote>',
            '<p>待核结论：' + esc(c['claim_text']) + '</p><p>规则：' + esc(c['rule_id']) +
            '；模型判断：尚未运行</p><pre>' + esc(json.dumps(c['oracle'], ensure_ascii=False, indent=2)) + '</pre></details></section>'])
    parts.append('<h2>二、真实专利原文及待确认挑战</h2><p>原文保持不动，改写只用于测试。逐字相同不等于技术有效。</p>')
    for f in data['public']['fragments']:
        parts.extend(['<section><h2>' + esc(f['publication_number']) + ' · ' + esc(f['paragraph_id']) + '</h2>',
            '<p>' + esc(f['title']) + '</p><p>原文：</p><blockquote>' + esc(f['text']) + '</blockquote>',
            '<p>逐字对照：支持（仅文字恒等）；模型尚未运行。</p>'])
        challenge = f.get('challenge_case')
        if challenge:
            parts.append('<p><strong>改写挑战：待确认，无预期标签。</strong></p><blockquote>' + esc(challenge['claim_text']) + '</blockquote>')
        parts.extend(['<details><summary>原文位置、上下文和来源</summary><pre>' +
            esc(json.dumps({k: v for k, v in f.items() if k not in ('identity_case', 'challenge_case')}, ensure_ascii=False, indent=2)) +
            '</pre></details></section>'])
    parts.append('<details><summary>未选片段及来源说明</summary><pre>' + esc(json.dumps(
        {k: data['public'].get(k) for k in ('source_summaries', 'rejections', 'limits')}, ensure_ascii=False, indent=2)) + '</pre></details></html>')
    return ''.join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description='离线生成可追溯反例与真实专利片段题集；没有付费运行开关。')
    parser.add_argument('--public-input', type=Path, help='已有1至5件公开专利case快照JSON；不联网补取')
    parser.add_argument('--output', type=Path, default=Path('outputs/semantic-dataset'))
    args = parser.parse_args(argv)
    try:
        if args.output.exists() or args.output.is_symlink():
            raise ValueError('Output must be a new directory')
        cases = None
        if args.public_input:
            if args.public_input.stat().st_size > 2_000_000:
                raise ValueError('Input exceeds 2 MB')
            cases = json.loads(args.public_input.read_text(encoding='utf-8-sig'),
                               object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        data = build_dataset(cases)
        encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        rendered = render_report(data)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / 'dataset.json').write_text(encoded, encoding='utf-8')
        (args.output / 'report.html').write_text(rendered, encoding='utf-8')
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError):
        print('题集未完成：请检查公开快照、来源校验和新输出目录；API调用为0。', file=sys.stderr)
        return 2
    print('离线题集已生成；尚未运行模型，API调用为0。')
    return 0


if __name__ == '__main__':
    install_offline_guard()
    raise SystemExit(main())
