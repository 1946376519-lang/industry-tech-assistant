"""Strict inputs and model output for source-checked patent evidence cards."""
from typing import Annotated, Literal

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


FixedUnitId = Annotated[str, Field(pattern=r'^u[0-9]{6}$')]


class FixedUnitSelectionFinding(EvidenceStatement):
    """Three explicit slots bound citations before any DTO conversion or expansion."""
    unit_id_1: FixedUnitId
    unit_id_2: FixedUnitId | None
    unit_id_3: FixedUnitId | None

    @model_validator(mode='after')
    def distinct_ids(self):
        ids = self.selected_ids()
        if len(set(ids)) != len(ids):
            raise PydanticCustomError('duplicate_unit_ids', '引用单元不能重复')
        return self

    def selected_ids(self):
        return [identifier for identifier in (self.unit_id_1, self.unit_id_2, self.unit_id_3)
                if identifier is not None]

    def to_finding(self):
        return dict(text=self.text, unit_ids=self.selected_ids())


class FixedUnitSelectionRelevance(FixedUnitSelectionFinding):
    level: Literal['direct', 'indirect', 'unclear']
    text: str = Field(min_length=1, max_length=600)
    unit_id_1: FixedUnitId | None

    @model_validator(mode='after')
    def require_support(self):
        if self.level != 'unclear' and self.unit_id_1 is None:
            raise PydanticCustomError('support_required', '直接或间接关联必须提供首个原文单元')
        return self


class FixedPatentEvidenceSelection(StrictModel):
    """Compact internal protocol; the persisted card and legacy wire remain unchanged."""
    selection_format: Literal['fixed-unit-selection/1.0']
    technical_points: list[FixedUnitSelectionFinding] = Field(min_length=1, max_length=3)
    conditions: list[FixedUnitSelectionFinding] = Field(max_length=2)
    limitations: list[FixedUnitSelectionFinding] = Field(max_length=2)
    inferences: list[FixedUnitSelectionFinding] = Field(max_length=2)
    relevance: FixedUnitSelectionRelevance
    open_questions: list[str] = Field(max_length=4)

    @field_validator('open_questions')
    @classmethod
    def bounded_questions(cls, values):
        if any(not value.strip() or len(value) > 300 for value in values):
            raise PydanticCustomError('question_length', '待验证问题须为1至300字的非空文本')
        return values

    @model_validator(mode='after')
    def bounded_text(self):
        texts = [finding.text for name in ('technical_points', 'conditions', 'limitations', 'inferences')
                 for finding in getattr(self, name)] + [self.relevance.text] + self.open_questions
        if sum(map(len, texts)) > 1800:
            raise PydanticCustomError('total_text_too_long', '全部自由文字合计不能超过1800码点')
        return self

    def to_selection(self):
        value = {name: [finding.to_finding() for finding in getattr(self, name)]
                 for name in ('technical_points', 'conditions', 'limitations', 'inferences')}
        value['relevance'] = dict(level=self.relevance.level, **self.relevance.to_finding())
        value['open_questions'] = self.open_questions
        return PatentEvidenceSelection.model_validate(value)


class FixedTechnicalPoints(StrictModel):
    point_1: FixedUnitSelectionFinding
    point_2: FixedUnitSelectionFinding | None
    point_3: FixedUnitSelectionFinding | None

    def findings(self):
        return [value for value in (self.point_1, self.point_2, self.point_3) if value is not None]


class FixedOptionalFindings(StrictModel):
    item_1: FixedUnitSelectionFinding | None
    item_2: FixedUnitSelectionFinding | None

    def findings(self):
        return [value for value in (self.item_1, self.item_2) if value is not None]


FixedQuestion = Annotated[str, Field(min_length=1, max_length=300)]


class FixedOpenQuestions(StrictModel):
    question_1: FixedQuestion | None
    question_2: FixedQuestion | None
    question_3: FixedQuestion | None
    question_4: FixedQuestion | None

    @field_validator('question_1', 'question_2', 'question_3', 'question_4')
    @classmethod
    def substantive_question(cls, value):
        if value is not None and not value.strip():
            raise PydanticCustomError('question_length', '待验证问题须为1至300字的非空文本')
        return value

    def questions(self):
        return [value for value in (self.question_1, self.question_2, self.question_3, self.question_4)
                if value is not None]


class FixedPatentEvidenceSelectionV2(StrictModel):
    """Both item counts and references use mandatory finite slots, not generated arrays."""
    selection_format: Literal['fixed-unit-selection/2.0']
    technical_points: FixedTechnicalPoints
    conditions: FixedOptionalFindings
    limitations: FixedOptionalFindings
    inferences: FixedOptionalFindings
    relevance: FixedUnitSelectionRelevance
    open_questions: FixedOpenQuestions

    @model_validator(mode='after')
    def bounded_text(self):
        texts = [finding.text for name in ('technical_points', 'conditions', 'limitations', 'inferences')
                 for finding in getattr(self, name).findings()] + [self.relevance.text] + self.open_questions.questions()
        if sum(map(len, texts)) > 1800:
            raise PydanticCustomError('total_text_too_long', '全部自由文字合计不能超过1800码点')
        return self

    def to_selection(self):
        value = {name: [finding.to_finding() for finding in getattr(self, name).findings()]
                 for name in ('technical_points', 'conditions', 'limitations', 'inferences')}
        value['relevance'] = dict(level=self.relevance.level, **self.relevance.to_finding())
        value['open_questions'] = self.open_questions.questions()
        return PatentEvidenceSelection.model_validate(value)
