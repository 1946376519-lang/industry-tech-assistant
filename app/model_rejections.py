"""Bounded structural diagnostics; never serialize model text or validator input."""
import json
import re

from pydantic import ValidationError


_FIELDS = frozenset(('technical_points', 'conditions', 'limitations', 'inferences', 'relevance',
    'open_questions', 'text', 'unit_ids', 'level', 'comparisons', 'condition_id', 'status',
    'explanation', 'follow_up_question', 'citations', 'unit_id', 'section', 'paragraph_id',
    'quote', 'choices', 'message', 'content', 'finish_reason', 'routes', 'route_id',
    'title', 'target_problem', 'proposal', 'technical_basis', 'reference_ids',
    'assumptions', 'gaps', 'verification_steps', 'no_route_reason', 'selection_format',
    'unit_id_1', 'unit_id_2', 'unit_id_3', 'point_1', 'point_2', 'point_3', 'item_1', 'item_2',
    'question_1', 'question_2', 'question_3', 'question_4'))
_RULES = {
    'http_status': '模型服务未返回成功响应', 'invalid_envelope': '模型响应结构不完整',
    'output_token_limit': '模型输出达到长度上限', 'non_stop_finish': '模型未正常完成输出',
    'empty_content': '模型未返回有效内容', 'invalid_envelope_json': '模型服务响应不是有效JSON',
    'invalid_model_json': '模型内容不是有效JSON', 'duplicate_json_key': 'JSON含重复字段',
    'missing': '缺少必填字段', 'extra_forbidden': '含不允许的额外字段',
    'string_too_long': '文本过长', 'string_too_short': '文本过短',
    'too_long': '项目数量超限', 'too_short': '项目数量不足',
    'string_type': '须为文本', 'list_type': '须为列表', 'model_type': '须为对象',
    'dict_type': '须为对象', 'literal_error': '取值不在允许范围',
    'string_pattern_mismatch': '编号格式不符', 'blank_text': '文本不能为空',
    'duplicate_unit_ids': '原文单元编号重复', 'support_required': '缺少必需的原文单元',
    'follow_up_required': '信息不足时缺少待补问题',
    'duplicate_condition_ids': '同一条件重复返回', 'total_text_too_long': '理由和问题合计过长',
    'question_length': '待验证问题须为1至300码点非空文本',
    'unknown_source_unit': '选择了本次未提供的原文单元',
    'condition_id_mismatch': '返回条件与已确认条件不一一对应',
    'source_reference_mismatch': '引用未通过原文核对', 'schema_invalid': '字段不符合格式要求',
}
_CATEGORIES = frozenset(('provider_response', 'incomplete_response', 'invalid_json',
    'schema_validation', 'unknown_source_unit', 'condition_id_mismatch', 'source_reference_mismatch'))
_FINISH_REASONS = frozenset(('length', 'content_filter', 'tool_calls', 'function_call'))
_MAX_ISSUES = 8


def _safe_path(location):
    """Only fixed schema names and bounded indexes can leave the server."""
    result = ''
    for part in location[:12]:
        if type(part) is int:
            result += f'[{part}]' if 0 <= part <= 10000 else '[?]'
        else:
            name = part if isinstance(part, str) and part in _FIELDS else '<extra_field>'
            result += ('.' if result else '') + name
    return result or '$'


class ModelRejection(ValueError):
    """A safe reason for rejecting the entire model output, never a repaired draft."""
    def __init__(self, category, issues, *, finish_reason=None, unknown_unit_ids=(),
                 missing_condition_ids=(), unexpected_condition_ids=()):
        safe_issues = [dict(path=_safe_path(location), rule=rule if rule in _RULES else 'schema_invalid')
                       for location, rule in issues[:_MAX_ISSUES]]
        self.diagnostics = dict(schema_version='model-rejection/1.0',
            category=category if category in _CATEGORIES else 'schema_validation', issues=safe_issues)
        if len(issues) > _MAX_ISSUES:
            self.diagnostics['omitted_issue_count'] = len(issues) - _MAX_ISSUES
        if finish_reason is not None:
            self.diagnostics['finish_reason'] = finish_reason if finish_reason in _FINISH_REASONS else 'unknown'
        for name, values, pattern in (
                ('unknown_unit_ids', unknown_unit_ids, r'u[0-9]{6}'),
                ('missing_condition_ids', missing_condition_ids, r'c[0-9]{4}'),
                ('unexpected_condition_ids', unexpected_condition_ids, r'c[0-9]{4}')):
            safe_ids = sorted({value for value in values if isinstance(value, str) and re.fullmatch(pattern, value)})[:8]
            if safe_ids:
                self.diagnostics[name] = safe_ids
        # Neither exception text nor Pydantic's message/input/context is retained.
        super().__init__(self.describe())

    def describe(self):
        parts = [f"{issue['path']}：{_RULES[issue['rule']]}" for issue in self.diagnostics['issues'][:3]]
        for name, label in (('unknown_unit_ids', '未知原文单元'), ('missing_condition_ids', '缺少条件'),
                            ('unexpected_condition_ids', '额外条件')):
            if name in self.diagnostics:
                parts.append(f"{label}：{'、'.join(self.diagnostics[name])}")
        return '；'.join(parts)


def schema_rejection(error: ValidationError):
    details = error.errors(include_input=False, include_context=False, include_url=False)
    return ModelRejection('schema_validation', [(item['loc'], item['type']) for item in details])


class _DuplicateJSONKey(ValueError):
    pass


def strict_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKey('Duplicate JSON key')
        result[key] = value
    return result


def _parse_json(content, rule):
    try:
        return json.loads(content, object_pairs_hook=strict_json_object)
    except _DuplicateJSONKey:
        raise ModelRejection('invalid_json', [((), 'duplicate_json_key')]) from None
    except (ValueError, TypeError, RecursionError):
        raise ModelRejection('invalid_json', [((), rule)]) from None


def read_model_response(response):
    """Read one completed response; invalid/truncated content never reaches schemas."""
    envelope = _parse_json(response.content, 'invalid_envelope_json')
    if (not isinstance(envelope, dict) or not isinstance(envelope.get('choices'), list)
            or not envelope['choices'] or not isinstance(envelope['choices'][0], dict)):
        raise ModelRejection('provider_response', [(('choices',), 'invalid_envelope')])
    choice = envelope['choices'][0]
    finish_reason = choice.get('finish_reason')
    if finish_reason != 'stop':
        safe_finish = finish_reason if isinstance(finish_reason, str) else 'unknown'
        rule = 'output_token_limit' if safe_finish == 'length' else 'non_stop_finish'
        raise ModelRejection('incomplete_response', [(('choices', 0, 'finish_reason'), rule)],
            finish_reason=safe_finish)
    if not isinstance(choice.get('message'), dict):
        raise ModelRejection('provider_response', [(('choices', 0, 'message'), 'invalid_envelope')])
    content = choice['message'].get('content')
    if not isinstance(content, str) or not content.strip():
        raise ModelRejection('incomplete_response', [(('choices', 0, 'message', 'content'), 'empty_content')])
    return envelope, _parse_json(content, 'invalid_model_json')
