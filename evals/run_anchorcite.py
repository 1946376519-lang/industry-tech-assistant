"""Offline-only AnchorCite diagnostics; never a semantic certification or API run."""
import argparse
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import sys
import tempfile

from app.patent_evidence import strict_json_object

CASES = Path(__file__).with_name('anchorcite_cases.json')
WARNINGS = [
    '只运行AnchorCite轻量核心与LexicalScorer，没有加载神经模型，也没有调用API。',
    '候选定位和词语重合分不能证明解释受到原文支持；本轮未进行语义核验。',
    '原版分词主要处理英文和数字，中文标点与汉字语义需要额外适配。',
    '样例为人工编写的便利合成对照，不是专家标注、真实专利质量或产业效果评测。',
    '没有找到候选不等于不相关；找到候选也不等于结论正确。',
]


def install_offline_guard():
    """The standalone process refuses network, including implicit model downloads."""
    def guard(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind'):
            raise RuntimeError('OfflineDiagnosticsOnly')
    sys.addaudithook(guard)


def run_probe():
    from app.anchorcite_adapter import load_engine
    anchor_claim, scorer, version = load_engine()
    from anchorcite.retrieval import tokenize
    from anchorcite import split_sentences_with_offsets
    cases = json.loads(CASES.read_text(encoding='utf-8'))
    rows = []
    for case in cases:
        claim, source = case['claim_text'], case['source_text']
        anchor = anchor_claim(claim, source, scorer=scorer)
        candidate = None
        if anchor is not None:
            start, end, score = anchor.start_offset, anchor.end_offset, anchor.score
            if not (type(start) is int and type(end) is int and 0 <= start < end <= len(source)
                    and source[start:end] == anchor.claim):
                raise ValueError('Invalid native anchor offsets')
            candidate = dict(quote=anchor.claim, start=start, end=end, lexical_score=float(score))
        rows.append(dict(case, candidate=candidate,
            retained_claim_tokens=tokenize(claim), native_sentence_count=len(split_sentences_with_offsets(source)),
            semantic_status='not_evaluated', semantic_verdict=None))
    return dict(schema_version='anchorcite-chinese-probe/1.0',
        created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        engine=dict(name='anchorcite', version=version, scorer='LexicalScorer', models_loaded=False,
                    semantic_status='not_evaluated'),
        summary=dict(case_count=len(rows), candidate_span_count=sum(row['candidate'] is not None for row in rows),
            no_candidate_count=sum(row['candidate'] is None for row in rows),
            non_support_cases_with_candidate=sum(row['candidate'] is not None and row['human_label'] != 'supports' for row in rows),
            semantic_checked_count=0), warnings=list(WARNINGS), cases=rows)


def render_report(data):
    esc = lambda value: html.escape(str(value), quote=True)
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>AnchorCite本地诊断报告</title><style>',
        'body{font:16px/1.7 system-ui,sans-serif;max-width:1000px;margin:28px auto;padding:0 18px;color:#203e38;background:#f5f8f5}',
        'section{background:white;border:1px solid #d8e3dc;border-radius:10px;padding:18px;margin:18px 0;overflow-wrap:anywhere}',
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 ui-monospace,monospace}',
        'h1{font-size:26px}h2{font-size:20px}.notice{padding:16px;background:#fff1d9;border-radius:8px}</style>',
        '<h1>AnchorCite本地诊断报告</h1><p class="notice"><strong>未进行语义核验。</strong>候选片段只是文字定位，不代表解释正确或技术方案适用。</p>',
        '<ul>' + ''.join('<li>' + esc(warning) + '</li>' for warning in data.get('warnings', [])) + '</ul>',
        '<details><summary>运行信息与统计</summary><pre>' + esc(json.dumps(
            {key: data.get(key) for key in ('schema_version', 'created_at', 'engine', 'input', 'summary')},
            ensure_ascii=False, indent=2)) + '</pre></details>']
    if data['schema_version'] == 'anchorcite-chinese-probe/1.0':
        human_labels = {'supports': '合成文字可支持', 'contradicts': '合成文字存在矛盾', 'not_established': '合成文字不足以证明'}
        for row in data['cases']:
            parts.extend(['<section><h2>' + esc(row['case_id']) + ' · ' + esc(row['focus']) + '</h2>',
                '<p>人工预设对照：' + esc(human_labels.get(row['human_label'], row['human_label'])) + '</p>',
                '<p><strong>主张：</strong>' + esc(row['claim_text']) + '</p><p><strong>原文：</strong>' + esc(row['source_text']) + '</p>'])
            if row['candidate']:
                span = row['candidate']
                parts.append('<p>算法返回文字候选：' + esc(span['quote']) + '</p><p>位置 [' + esc(span['start']) + ':' + esc(span['end']) + ']；原始词法分 ' + esc(span['lexical_score']) + '（非语义支持概率）。</p>')
            else:
                parts.append('<p>算法未返回文字候选；仍需人工核对，不能推导为不受支持。</p>')
            if 'retained_claim_tokens' in row:
                parts.append('<details><summary>查看原版分词保留的内容</summary><pre>' + esc(json.dumps(row['retained_claim_tokens'], ensure_ascii=False)) + '</pre></details>')
            parts.append('<p>语义判断：未进行。</p></section>')
    else:
        for item in data['items']:
            parts.append('<section><h2>' + esc(item['statement_id']) + '</h2><p>' + esc(item['claim_text']) + '</p>')
            if not item['citations']:
                parts.append('<p>本项无原引用，未进行定位。</p>')
            for citation in item['citations']:
                parts.append('<p>原选引用：' + esc(citation['source_reference']['quote']) + '</p>')
                candidate = citation['candidate']
                if candidate:
                    parts.append('<p>文字候选：' + esc(candidate['quote']) + '；局部位置 [' + esc(candidate['start']) + ':' + esc(candidate['end']) + ']；原始词法分 ' + esc(candidate['lexical_score']) + '。</p>')
                else:
                    parts.append('<p>未取得可接受的文字候选，不能据此判定解释错误。</p>')
                parts.extend('<p>' + esc(warning) + '</p>' for warning in citation['warnings'])
            parts.append('<p>语义判断：未进行。</p></section>')
    parts.append('</html>')
    return ''.join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description='零API、零神经模型的AnchorCite本地引用诊断。')
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--probe', action='store_true', help='运行16条固定合成中文/英文对照')
    choice.add_argument('--input', type=Path, help='已下载的当前证据卡或条件对照JSON')
    parser.add_argument('--output', type=Path, default=Path('outputs/anchorcite-probe'))
    args = parser.parse_args(argv)
    try:
        if args.probe:
            result = run_probe()
        else:
            from app.anchorcite_adapter import analyze_record
            if args.input.stat().st_size > 2_000_000:
                raise ValueError('Input file limit')
            if args.input.resolve() in {args.output.resolve() / 'report.json', args.output.resolve() / 'report.html'}:
                raise ValueError('Input must not be overwritten')
            payload = json.loads(args.input.read_text(encoding='utf-8-sig'), object_pairs_hook=strict_json_object)
            result = analyze_record(payload)
        raw = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        rendered = render_report(result)
        args.output.mkdir(parents=True, exist_ok=True)
        for name, content in (('report.json', raw), ('report.html', rendered)):
            destination = args.output / name
            # Exclusive random names cannot collide with a supplied input file
            # or a pre-existing temporary artifact in the output directory.
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=args.output,
                    prefix='anchorcite-', suffix='.tmp', delete=False) as staged:
                temporary = Path(staged.name)
                staged.write(content)
            try:
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
    except (OSError, ValueError, ImportError, RuntimeError, RecursionError):
        print('诊断未完成：请核对JSON文件、输入范围和可选AnchorCite核心版本；没有调用API。', file=sys.stderr)
        return 2
    print('已生成本地诊断JSON与HTML报告；未进行语义核验，API调用为0。')
    return 0


if __name__ == '__main__':
    install_offline_guard()
    raise SystemExit(main())
