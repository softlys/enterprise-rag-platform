from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Email = Annotated[str, Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)]
Password = Annotated[str, Field(min_length=12, max_length=128)]
Name = Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")]
Strategy = Literal["fixed", "recursive", "token", "paragraph"]
Labels = dict[
    Annotated[str, Field(min_length=1, max_length=64)], Annotated[str, Field(max_length=512)]
]


class Login(Input):
    email: Email
    password: Password


class Setup(Login):
    setup_token: str = ""


class Registration(Login):
    role: Literal["admin", "user"] = "user"


class Invite(Input):
    email: Email
    role: Literal["editor", "viewer"]


class Split(Input):
    strategy: Strategy = "recursive"
    chunk_size: int = Field(default=640, ge=64, le=4096)
    overlap: int = Field(default=80, ge=0, le=4095)

    @model_validator(mode="after")
    def validate_stride(self) -> Self:
        if self.overlap >= self.chunk_size:
            raise ValueError("Overlap must be smaller than chunk size")
        return self


class CreateBase(Split):
    name: Name
    description: str = Field("", max_length=2000)


class EditBase(Input):
    name: Name | None = None
    description: str | None = Field(None, max_length=2000)
    strategy: Strategy | None = None
    chunk_size: int | None = Field(None, ge=64, le=4096)
    overlap: int | None = Field(None, ge=0, le=4095)


class EditDocument(Input):
    collection: str | None = Field(None, max_length=100)
    metadata: Labels | None = Field(None, max_length=30)


class Options(Input):
    mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    top_k: int = Field(5, ge=1, le=20)
    candidates: int = Field(20, ge=1, le=100)
    rerank: bool = False
    threshold: float = Field(0.0, ge=0, le=1)
    document_ids: list[str] = Field(default_factory=list, max_length=200)
    collection: str = Field("", max_length=100)
    metadata: Labels = Field(default_factory=dict, max_length=30)
    prompt_version: Literal["v1", "v2"] = "v1"

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.candidates < self.top_k:
            raise ValueError("Candidates must be at least top_k")
        return self


class Search(Options):
    question: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]


class Chat(Search):
    conversation_id: str | None = None
    stream: bool = False


class Feedback(Input):
    value: Literal[-1, 1]


class Example(Input):
    question: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]
    expected_answer: str = Field(min_length=1, max_length=4000)
    expected_document_ids: list[str] = Field(min_length=1, max_length=50)

    @field_validator("expected_document_ids")
    @classmethod
    def unique(cls, items: list[str]) -> list[str]:
        return list(dict.fromkeys(items))


class Evaluation(Options):
    name: Name
    cases: list[Example] = Field(min_length=1, max_length=50)
