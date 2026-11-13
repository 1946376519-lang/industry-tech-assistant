from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class DemandInput(StrictModel):
    text: str = Field(max_length=6000)

    @field_validator("text")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("需求描述不能为空")
        return value


class ExtractedItem(StrictModel):
    text: str
    source_quote: str

    @field_validator("text", "source_quote")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("提取条目及引用不能为空")
        return value


class ModelDraft(StrictModel):
    problem: str
    goals: list[ExtractedItem]
    contexts: list[ExtractedItem]
    existing_conditions: list[ExtractedItem]
    constraints: list[ExtractedItem]
    open_questions: list[str]


class ModelRun(StrictModel):
    source_text: str
    model: str
    generated_at: str
    model_draft: ModelDraft


def validate_model_draft(payload: object, source_text: str) -> ModelDraft:
    result = ModelDraft.model_validate(payload)
    for field in (result.goals, result.contexts, result.existing_conditions, result.constraints):
        if any(item.source_quote not in source_text for item in field):
            raise ValueError("原文引用无法在输入中找到")
    return result
