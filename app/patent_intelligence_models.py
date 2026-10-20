"""Bounded contracts for proposed patent search routes and local relevance scoring."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.models import StrictModel
from app.patent_models import PatentSearchInput, PUBLICATION_PATTERN

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
RankingText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class PatentPlanInput(StrictModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class PatentQueryRoute(StrictModel):
    query: str
    field: Literal['title', 'abstract']
    rationale: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]

    @field_validator('query')
    @classmethod
    def plain_keywords(cls, value):
        return PatentSearchInput(query=value).query


class PatentPlan(StrictModel):
    technical_concepts: list[ShortText] = Field(max_length=6)
    application_contexts: list[ShortText] = Field(max_length=6)
    expansion_terms: list[ShortText] = Field(max_length=8)
    queries: list[PatentQueryRoute] = Field(min_length=1, max_length=4)
    ranking_query: RankingText
    explanation_zh: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]

    @model_validator(mode='after')
    def distinct_routes(self):
        keys = [(route.field, route.query) for route in self.queries]
        if len(set(keys)) != len(keys):
            raise ValueError('不能重复提出相同字段和关键词的检索路线')
        return self


class PatentRerankRecord(StrictModel):
    publication_number: str = Field(pattern='^' + PUBLICATION_PATTERN + '$')
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    abstract: str | None = Field(max_length=30000)


class PatentRerankInput(StrictModel):
    ranking_query: RankingText
    records: list[PatentRerankRecord] = Field(min_length=1, max_length=30)

    @model_validator(mode='after')
    def distinct_publications(self):
        identifiers = [record.publication_number for record in self.records]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError('重排前须按公开号去重')
        return self
