"""Input contracts for retrieval; independent of AI source-quote cards."""
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from app.models import StrictModel

Text500 = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PaperSearchInput(StrictModel):
    query: Text200
    ranking_query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class SearchNeed(StrictModel):
    problem: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    goals: list[Text500] = Field(max_length=20)
    contexts: list[Text500] = Field(max_length=20)
    existing_conditions: list[Text500] = Field(max_length=20)
    constraints: list[Text500] = Field(max_length=20)

    @model_validator(mode='after')
    def total_length(self):
        values = [self.problem] + [v for key in ('goals', 'contexts', 'existing_conditions', 'constraints') for v in getattr(self, key)]
        if sum(map(len, values)) > 10000 or any(not v.strip() for v in values):
            raise ValueError('需求字段必须非空且合计不超过10000字符')
        return self


class TermPair(StrictModel):
    zh: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    en: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class SearchPlan(StrictModel):
    query: Text200
    explanation_zh: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    terms: list[TermPair] = Field(max_length=8)


class RetrievalError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502, *, diagnostics: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code
        self.diagnostics = diagnostics
