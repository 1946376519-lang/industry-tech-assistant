"""Bounded frozen-source input and model selections for candidate routes."""
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from app.models import StrictModel
from app.patent_comparison_models import PatentCondition
from app.patent_models import PUBLICATION_PATTERN

Publication = Annotated[str, Field(pattern='^'+PUBLICATION_PATTERN+'$')]
Hash = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
ShortText = Annotated[str, Field(min_length=1,max_length=200)]


class RouteExcluded(StrictModel):
    publication_number: Publication
    title: str = Field(min_length=1,max_length=2000)
    availability: Literal['missing_comparison','pending_review','different_basis','stale','invalid_source']
    reasons: list[ShortText] = Field(min_length=1,max_length=5)


class RouteMaterial(StrictModel):
    publication_number: Publication
    source_snapshot: dict
    source_hash: Hash
    evidence: dict
    comparison: dict


class CandidateRoutesInput(StrictModel):
    confirmed: bool
    matrix_id: Hash
    need_context: str = Field(min_length=1,max_length=2000)
    conditions: list[PatentCondition] = Field(min_length=1,max_length=8)
    selected_ids: list[Publication] = Field(min_length=3,max_length=5)
    materials: list[RouteMaterial] = Field(min_length=1,max_length=5)
    excluded: list[RouteExcluded] = Field(max_length=4)

    @model_validator(mode='after')
    def confirmed_partition(self):
        ids=[m.publication_number for m in self.materials]+[m.publication_number for m in self.excluded]
        keys=[(c.text,c.category,c.requirement) for c in self.conditions]
        if (not self.confirmed or not self.need_context.strip() or len(set(self.selected_ids))!=len(self.selected_ids)
                or len(set(ids))!=len(ids) or set(ids)!=set(self.selected_ids)
                or len({c.condition_id for c in self.conditions})!=len(self.conditions) or len(set(keys))!=len(keys)):
            raise ValueError('须核对完整选件、可用证据和共同条件')
        if [m.publication_number for m in self.materials]!=[p for p in self.selected_ids if p in {m.publication_number for m in self.materials}]:
            raise ValueError('可用材料顺序须与选件一致')
        return self


class RouteBasis(StrictModel):
    text: str = Field(min_length=1,max_length=300)
    reference_ids: list[Annotated[str,Field(pattern=r'^e[0-9]{6}$')]] = Field(min_length=1,max_length=3)

    @field_validator('reference_ids')
    @classmethod
    def distinct(cls,values):
        if len(set(values))!=len(values): raise ValueError('引用编号不能重复')
        return values


class RouteSelection(StrictModel):
    route_id: str = Field(pattern=r'^r[0-9]{4}$')
    title: str = Field(min_length=1,max_length=80)
    target_problem: str = Field(min_length=1,max_length=300)
    proposal: str = Field(min_length=1,max_length=600)
    technical_basis: list[RouteBasis] = Field(min_length=1,max_length=5)
    assumptions: list[ShortText] = Field(max_length=5)
    gaps: list[ShortText] = Field(max_length=5)
    verification_steps: list[Annotated[str,Field(min_length=1,max_length=250)]] = Field(min_length=1,max_length=5)


def _strings(value):
    if isinstance(value,str): yield value
    elif isinstance(value,dict):
        for item in value.values(): yield from _strings(item)
    elif isinstance(value,list):
        for item in value: yield from _strings(item)


class CandidateRoutesSelection(StrictModel):
    routes: list[RouteSelection] = Field(max_length=3)
    no_route_reason: str | None = Field(min_length=1,max_length=500)
    open_questions: list[ShortText] = Field(max_length=5)

    @model_validator(mode='after')
    def complete_and_bounded(self):
        if len({r.route_id for r in self.routes})!=len(self.routes): raise ValueError('路线编号重复')
        if not self.routes and (not self.no_route_reason or not self.open_questions):
            raise ValueError('无路线须说明原因并列出待补问题')
        if self.routes and self.no_route_reason is not None: raise ValueError('有路线时无路线原因须为null')
        texts=list(_strings(self.model_dump()))
        if any(not t.strip() for t in texts) or sum(map(len,texts))>5000:
            raise ValueError('路线文本为空或超出5000码点')
        return self
