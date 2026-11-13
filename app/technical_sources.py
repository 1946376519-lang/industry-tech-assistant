"""Generic paper/patent source snapshots. Caller-provided provenance is recorded, not authenticated."""
from hashlib import sha256
import json
from typing import Literal

from pydantic import Field, field_validator, model_validator
from app.models import StrictModel
from app.evidence_units import build_source_units

class SourceParagraph(StrictModel):
    id: str = Field(min_length=1,max_length=100)
    text: str = Field(min_length=1,max_length=40000)
    @field_validator('id','text')
    @classmethod
    def nonblank(cls,value):
        if not value.strip(): raise ValueError('原文段落与编号不能为空')
        value.encode('utf-8')
        return value

class TechnicalSource(StrictModel):
    source_id: str = Field(min_length=1,max_length=200)
    kind: Literal['paper','patent']
    title: str = Field(min_length=1,max_length=2000)
    origin_url: str = Field(min_length=1,max_length=2000)
    provider: str = Field(min_length=1,max_length=200)
    retrieved_at: str = Field(min_length=1,max_length=100)
    coverage: Literal['full_text','abstract','excerpt']
    paragraphs: list[SourceParagraph] = Field(min_length=1,max_length=400)
    @field_validator('source_id','title','origin_url','provider','retrieved_at')
    @classmethod
    def nonblank(cls,value):
        if not value.strip(): raise ValueError('来源信息不能为空')
        value.encode('utf-8')
        return value
    @field_validator('origin_url')
    @classmethod
    def safe_url(cls,value):
        if not value.startswith(('https://','http://')): raise ValueError('来源地址须为HTTP(S)地址')
        return value
    @model_validator(mode='after')
    def bounded(self):
        if len({p.id for p in self.paragraphs})!=len(self.paragraphs): raise ValueError('段落编号不能重复')
        if sum(len(p.text) for p in self.paragraphs)>40000: raise ValueError('原文超过40000码点，未截断')
        return self

def source_snapshot(source):
    raw=source.model_dump() if isinstance(source,TechnicalSource) else TechnicalSource.model_validate(source).model_dump()
    canonical=json.dumps(raw,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    return dict(raw,source_hash=sha256(canonical).hexdigest())

def source_units(source):
    raw=source.model_dump() if isinstance(source,TechnicalSource) else TechnicalSource.model_validate(source).model_dump()
    units=build_source_units(dict(claims=[],description=raw['paragraphs']))
    return [dict(unit,section='body') for unit in units]
