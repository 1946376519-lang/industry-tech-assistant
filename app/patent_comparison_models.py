"""Strict confirmed conditions and the comparison model's source-unit selections."""
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.models import StrictModel
from app.patent_models import PatentFulltextInput


ConditionId = Annotated[str, Field(pattern=r'^c[0-9]{4}$')]
UnitId = Annotated[str, Field(pattern=r'^u[0-9]{6}$')]


class PatentCondition(StrictModel):
    condition_id: ConditionId
    text: str = Field(min_length=1, max_length=300)
    category: Literal['goal', 'context', 'existing', 'constraint', 'other']
    requirement: Literal['mandatory', 'preference', 'context']

    @field_validator('text')
    @classmethod
    def substantive_text(cls, value):
        if not value.strip():
            raise ValueError('条件不能为空')
        return value


class PatentComparisonInput(PatentFulltextInput):
    expected_source_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    need_context: str = Field(min_length=1, max_length=2000)
    conditions_confirmed: bool
    conditions: list[PatentCondition] = Field(min_length=1, max_length=8)

    @field_validator('need_context')
    @classmethod
    def substantive_context(cls, value):
        if not value.strip():
            raise ValueError('需求背景不能为空')
        # Keep the user's confirmed characters; validation never rewrites them.
        return value

    @field_validator('conditions_confirmed')
    @classmethod
    def require_confirmation(cls, value):
        if not value:
            raise ValueError('须先核对本次条件')
        return value

    @field_validator('conditions')
    @classmethod
    def distinct_conditions(cls, values):
        if len({row.condition_id for row in values}) != len(values):
            raise ValueError('条件编号不能重复')
        return values


class ComparisonSelectionItem(StrictModel):
    condition_id: ConditionId
    status: Literal['consistent', 'conflict', 'insufficient']
    explanation: str = Field(min_length=1, max_length=200)
    unit_ids: list[UnitId] = Field(max_length=3)
    follow_up_question: str | None = Field(min_length=1, max_length=150)

    @field_validator('explanation', 'follow_up_question')
    @classmethod
    def substantive_text(cls, value):
        if value is not None and not value.strip():
            raise PydanticCustomError('blank_text', '理由和问题须为非空文本')
        return value

    @model_validator(mode='after')
    def require_support_or_question(self):
        if len(set(self.unit_ids)) != len(self.unit_ids):
            raise PydanticCustomError('duplicate_unit_ids', '引用单元不能重复')
        if self.status != 'insufficient' and not self.unit_ids:
            raise PydanticCustomError('support_required', '条件一致或冲突必须选择原文单元')
        if self.status == 'insufficient' and self.follow_up_question is None:
            raise PydanticCustomError('follow_up_required', '信息不足必须提出待补问题')
        return self


class PatentComparisonSelection(StrictModel):
    comparisons: list[ComparisonSelectionItem] = Field(min_length=1, max_length=8)

    @model_validator(mode='after')
    def distinct_and_bounded(self):
        if len({row.condition_id for row in self.comparisons}) != len(self.comparisons):
            raise PydanticCustomError('duplicate_condition_ids', '每个条件只能有一个结果')
        if sum(len(row.explanation) + len(row.follow_up_question or '') for row in self.comparisons) > 1200:
            raise PydanticCustomError('total_text_too_long', '全部理由和问题合计不能超过1200码点')
        return self
