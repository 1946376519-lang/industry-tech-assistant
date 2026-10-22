"""Offline AnchorCite entry point: real core, fixed synthetic claims, safe files."""
import importlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


def module():
    return importlib.import_module('evals.run_anchorcite')


@pytest.mark.skipif(importlib.util.find_spec('anchorcite') is None, reason='optional anchorcite core not installed')
def test_probe_uses_real_core_and_never_labels_anchors_as_semantic_support():
    result = module().run_probe()
    assert len(result['cases']) == 16
    assert result['engine']['scorer'] == 'LexicalScorer'
    assert result['summary']['semantic_checked_count'] == 0
    by_id = {row['case_id']: row for row in result['cases']}
    assert by_id['en_exact']['candidate']['quote'] == 'Forced air cooling lowered motor temperature at low load.'
    assert by_id['zh_exact']['candidate'] is None
    for row in result['cases']:
        assert row['semantic_status'] == 'not_evaluated'
        assert row['semantic_verdict'] is None
        if row['candidate']:
            span = row['candidate']
            assert row['source_text'][span['start']:span['end']] == span['quote']


def test_html_escapes_all_claim_text_and_has_no_external_assets():
    payload = {'schema_version': 'anchorcite-chinese-probe/1.0', 'engine': {}, 'summary': {},
               'warnings': ['<script>bad()</script>'], 'cases': [
                   {'case_id': 'hostile', 'focus': 'text', 'human_label': 'synthetic',
                    'claim_text': '<img src=x onerror=bad()>', 'source_text': '<svg onload=bad()>',
                    'candidate': None, 'semantic_status': 'not_evaluated', 'semantic_verdict': None}]}
    rendered = module().render_report(payload)
    assert '<script>' not in rendered
    assert '<img' not in rendered and '<svg' not in rendered
    assert '&lt;img' in rendered
    assert '未进行语义核验' in rendered
    assert 'https://' not in rendered


def test_invalid_input_does_not_overwrite_existing_report(tmp_path):
    source = tmp_path / 'input.json'
    source.write_text('{"schema_version":1,"schema_version":2}', encoding='utf-8')
    output = tmp_path / 'report'
    output.mkdir()
    existing = output / 'report.json'
    existing.write_text('preserve-old-report', encoding='utf-8')
    assert module().main(['--input', str(source), '--output', str(output)]) == 2
    assert existing.read_text(encoding='utf-8') == 'preserve-old-report'


def test_oversized_file_is_rejected_before_parsing(tmp_path):
    source = tmp_path / 'big.json'
    source.write_bytes(b' ' * 2_000_001)
    assert module().main(['--input', str(source), '--output', str(tmp_path / 'out')]) == 2
    assert not (tmp_path / 'out').exists()


@pytest.mark.skipif(importlib.util.find_spec('anchorcite') is None, reason='optional anchorcite core not installed')
def test_cli_probe_is_offline_and_writes_valid_json_and_html(tmp_path):
    completed = subprocess.run([sys.executable, '-m', 'evals.run_anchorcite', '--probe', '--output', str(tmp_path)],
                               cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    result = json.loads((tmp_path / 'report.json').read_text(encoding='utf-8'))
    assert result['engine']['models_loaded'] is False
    assert result['summary']['semantic_checked_count'] == 0
    assert (tmp_path / 'report.html').exists()


def test_offline_cli_guard_blocks_connection_attempt_in_separate_process():
    completed = subprocess.run([sys.executable, '-c',
        "from evals.run_anchorcite import install_offline_guard; import socket; "
        "install_offline_guard(); socket.create_connection(('127.0.0.1',9),timeout=0.1)"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10)
    assert completed.returncode != 0
    assert 'OfflineDiagnosticsOnly' in completed.stderr


@pytest.mark.skipif(importlib.util.find_spec('anchorcite') is None, reason='optional anchorcite core not installed')
@pytest.mark.parametrize('record_kind', ['evidence', 'comparison'])
def test_existing_product_exports_get_separate_sidecar_and_preserve_input(tmp_path, record_kind):
    from test_anchorcite_adapter import evidence, comparison
    raw = evidence() if record_kind == 'evidence' else comparison()
    exported = {'run': raw, 'review_notes': '人工意见保留'} if record_kind == 'evidence' else {'revision': {'result': raw}, 'history': []}
    source = tmp_path / 'input.json'
    original = json.dumps(exported, ensure_ascii=False).encode()
    source.write_bytes(original)
    output = tmp_path / 'sidecar'
    assert module().main(['--input', str(source), '--output', str(output)]) == 0
    result = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    assert result['schema_version'] == 'anchorcite-citation-diagnostics/1.0'
    assert result['input']['scope'] == 'current_selected_citations'
    assert result['summary']['original_citation_count'] == 1
    assert result['summary']['semantic_checked_count'] == 0
    assert source.read_bytes() == original


def test_input_cannot_be_overwritten_by_report_output(tmp_path):
    source = tmp_path / 'report.json'
    original = b'{"run": {"not": "a valid record"}}'
    source.write_bytes(original)
    assert module().main(['--input', str(source), '--output', str(tmp_path)]) == 2
    assert source.read_bytes() == original


@pytest.mark.skipif(importlib.util.find_spec('anchorcite') is None, reason='optional anchorcite core not installed')
@pytest.mark.parametrize('filename', ['report.json.tmp', 'report.html.tmp'])
def test_input_named_like_old_temporary_output_is_preserved(tmp_path, filename):
    from test_anchorcite_adapter import evidence
    source = tmp_path / filename
    original = json.dumps({'run': evidence()}, ensure_ascii=False).encode()
    source.write_bytes(original)
    assert module().main(['--input', str(source), '--output', str(tmp_path)]) == 0
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('anchorcite-*.tmp'))
