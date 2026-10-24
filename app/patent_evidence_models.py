"""Strict inputs and model output for source-checked patent evidence cards."""
from typing import Literal

from pydantic import Field, field_validator, model_serializer, model_validator
from pydantic_core import PydanticCustomError

from app.models import StrictModel
from app.patent_models import PatentFulltextInput


class PatentEvidenceInput(PatentFulltextInput):
    ranking_query: str = Field(min_length=1, max_length=600)
    need_snapshot: str = Field(default='', max_length=2000)
    expected_source_hash: str = Field(pattern=r'^[0-9a-f]{64}$')

    @field_validator('ranking_query')
    @classmethod
    def substantive_query(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('需求不能为空')
        return value


class EvidenceReference(StrictModel):
    unit_id: str | None = Field(default=None, pattern=r'^u[0-9]{6}$')
    section: Literal['claims', 'description']
    paragraph_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=1, max_length=500)

    @field_validator('paragraph_id', 'quote')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('引用标识与原文不能为空')
        # Preserve exact text: no punctuation or whitespace repair.
        return value

    @model_serializer(mode='wrap')
    def omit_absent_unit_id(self, handler):
        result = handler(self)
        if self.unit_id is None:
            result.pop('unit_id', None)
        return result


class EvidenceStatement(StrictModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator('text')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise PydanticCustomError('blank_text', '结论不能为空')
        return value


class EvidenceFinding(EvidenceStatement):
    citations: list[EvidenceReference] = Field(min_length=1, max_length=3)


class EvidenceRelevance(StrictModel):
    level: Literal['direct', 'indirect', 'unclear']
    text: str = Field(min_length=1, max_length=600)
    citations: list[EvidenceReference] = Field(max_length=3)

    @field_validator('text')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise PydanticCustomError('blank_text', '关联说明不能为空')
        return value

    @model_validator(mode='after')
    def require_support(self):
        if self.level != 'unclear' and not self.citations:
            raise ValueError('直接或间接关联必须提供原文引用')
        return self


class PatentEvidenceDraft(StrictModel):
    technical_points: list[EvidenceFinding] = Field(min_length=1, max_length=5)
    conditions: list[EvidenceFinding] = Field(max_length=5)
    limitations: list[EvidenceFinding] = Field(max_length=5)
    inferences: list[EvidenceFinding] = Field(default_factory=list, max_length=5)
    relevance: EvidenceRelevance
    open_questions: list[str] = Field(max_length=6)

    @field_validator('open_questions')
    @classmethod
    def bounded_questions(cls, values):
        if any(not value.strip() or len(value) > 300 for value in values):
            raise PydanticCustomError('question_length', '待验证问题须为1至300字的非空文本')
        return values


class UnitSelectionFinding(EvidenceStatement):
    unit_ids: list[str] = Field(min_length=1, max_length=3)

    @field_validator('unit_ids')
    @classmethod
    def distinct_ids(cls, values):
        if len(set(values)) != len(values):
            raise PydanticCustomError('duplicate_unit_ids', '引用单元不能重复')
        return values


class UnitSelectionRelevance(UnitSelectionFinding):
    level: Literal['direct', 'indirect', 'unclear']
    text: str = Field(min_length=1, max_length=600)
    unit_ids: list[str] = Field(max_length=3)

    @model_validator(mode='after')
    def require_support(self):
        if self.level != 'unclear' and not self.unit_ids:
            raise PydanticCustomError('support_required', '直接或间接关联必须提供原文单元')
        return self


class PatentEvidenceSelection(StrictModel):
    """New model wire format: the model selects IDs and cannot author quotations."""
    technical_points: list[UnitSelectionFinding] = Field(min_length=1, max_length=5)
    conditions: list[UnitSelectionFinding] = Field(max_length=5)
    limitations: list[UnitSelectionFinding] = Field(max_length=5)
    inferences: list[UnitSelectionFinding] = Field(max_length=5)
    relevance: UnitSelectionRelevance
    open_questions: list[str] = Field(max_length=6)

    @field_validator('open_questions')
    @classmethod
    def bounded_questions(cls, values):
        if any(not value.strip() or len(value) > 300 for value in values):
            raise PydanticCustomError('question_length', '待验证问题须为1至300字的非空文本')
        return values
