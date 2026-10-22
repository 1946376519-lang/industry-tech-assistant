"""Exercise offline output, source privacy, no-overwrite and report boundaries."""
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


def module():
    return importlib.import_module('evals.run_semantic_dataset')


def test_synthetic_dataset_does_not_claim_a_model_has_passed(tmp_path):
    out = tmp_path / 'new'
    assert module().main(['--output', str(out)]) == 0
    d = json.loads((out / 'dataset.json').read_text(encoding='utf-8'))
    assert d['summary']['synthetic_cases'] >= 30
    assert d['summary']['public_fragments'] == 0
    assert d['summary']['model_evaluated'] == 0
    assert d['execution']['api_calls'] == 0
    assert all(c['model_verdict'] is None for c in d['controlled_cases'])
    h = (out / 'report.html').read_text(encoding='utf-8')
    assert '尚未运行模型' in h and '准确率' in h


def test_public_data_is_projected_and_source_is_unchanged(tmp_path):
    from test_eval_runner import case
    c = case()
    c['need_snapshot'] = 'PRIVATE_ENTERPRISE_SENTINEL'
    c['ranking_query'] = 'PRIVATE_RANKING_SENTINEL'
    source = tmp_path / 'source.json'
    raw = json.dumps([c], ensure_ascii=False).encode()
    source.write_bytes(raw)
    out = tmp_path / 'dataset'
    assert module().main(['--public-input', str(source), '--output', str(out)]) == 0
    data = (out / 'dataset.json').read_text(encoding='utf-8')
    assert 'PRIVATE_' not in data
    assert source.read_bytes() == raw
    assert json.loads(data)['summary']['public_fragments'] >= 1


def test_existing_directory_and_input_cannot_be_overwritten(tmp_path):
    out = tmp_path / 'existing'
    out.mkdir()
    original = b'important input'
    (out / 'dataset.json').write_bytes(original)
    assert module().main(['--output', str(out)]) == 2
    assert (out / 'dataset.json').read_bytes() == original


@pytest.mark.parametrize('raw', ['[{"case_id":"a","case_id":"b"}]', 'NaN', '[]', '{}', '[null]'])
def test_invalid_input_does_not_create_success_report(tmp_path, raw):
    source = tmp_path / 'bad.json'
    source.write_text(raw, encoding='utf-8')
    out = tmp_path / 'out'
    assert module().main(['--public-input', str(source), '--output', str(out)]) == 2
    assert not (out / 'dataset.json').exists()


def test_unavailable_source_returns_clean_incomplete_status(tmp_path):
    from test_eval_runner import case
    c = case()
    c['source_snapshot']['status'] = 'unavailable'
    source = tmp_path / 'unavailable.json'
    source.write_text(json.dumps([c], ensure_ascii=False), encoding='utf-8')
    out = tmp_path / 'out'
    assert module().main(['--public-input', str(source), '--output', str(out)]) == 2
    assert not out.exists()


def test_report_escapes_original_text(tmp_path):
    from test_eval_runner import case
    from test_patent_evidence import independent_hash
    c = case()
    c['source_snapshot']['claims'][0]['text'] = '<script>alert(1)</script> 至少一个传感器。'
    c['source_snapshot']['source_hash'] = independent_hash(c['source_snapshot'])
    source = tmp_path / 'case.json'
    source.write_text(json.dumps([c], ensure_ascii=False), encoding='utf-8')
    out = tmp_path / 'report'
    assert module().main(['--public-input', str(source), '--output', str(out)]) == 0
    html = (out / 'report.html').read_text(encoding='utf-8')
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;' in html


def test_standalone_guard_blocks_network_before_connecting():
    code = '''
from evals.run_semantic_dataset import install_offline_guard
import socket
install_offline_guard()
try:
    socket.getaddrinfo('127.0.0.1', 80)
except RuntimeError:
    print('blocked')
else:
    raise AssertionError('network was not blocked')
'''
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == 'blocked'


def test_cli_has_no_paid_execution_switch(tmp_path):
    r = subprocess.run([sys.executable, '-m', 'evals.run_semantic_dataset', '--live', '--output', str(tmp_path / 'out')],
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 2
    assert not (tmp_path / 'out').exists()
