"""Strict public patent search inputs; accept plain keywords, never expressions or URLs."""
import re
from typing import Literal

from pydantic import Field, field_validator

from app.models import StrictModel

PUBLICATION_PATTERN = r'CN[0-9]{7,12}[A-Z][0-9]?'


class PatentSearchInput(StrictModel):
    query: str
    field: Literal['title', 'abstract'] = 'title'
    page: int = Field(default=1, ge=1, le=500)

    @field_validator('query')
    @classmethod
    def plain_keywords(cls, value):
        # Validate before stripping so control characters are never silently removed.
        if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
            raise ValueError('专利关键词不能含控制字符')
        value = value.strip()
        if not 1 <= len(value) <= 100 or re.search(r"[<>'&\\/*#@+?=;\-]", value):
            raise ValueError('请输入1至100字的普通专利关键词，不支持检索表达式')
        return value


class PatentFulltextInput(PatentSearchInput):
    position: int = Field(ge=0, le=9)
    publication_number: str = Field(pattern='^' + PUBLICATION_PATTERN + '$')
