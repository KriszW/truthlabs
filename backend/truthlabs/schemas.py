from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Verdict = Literal["supported", "refuted", "mixed", "unverified"]
Stance = Literal["supports", "contradicts", "context"]
CheckStatus = Literal["queued", "transcribing", "finding_claims", "verifying", "done", "failed"]


class SignUp(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class SignIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class PasswordIn(BaseModel):
    password: str = Field(max_length=128)


class SessionOut(BaseModel):
    token: str
    email: str
    expires_at: datetime


class UsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    limit: int
    remaining: int
    resets_at: datetime


class LimitsOut(BaseModel):
    text: UsageOut
    audio: UsageOut
    live: UsageOut = Field(description="In seconds of sound")
    max_text_chars: int
    max_audio_bytes: int


class MeOut(BaseModel):
    email: str
    limits: LimitsOut


class TextCheckIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Source(BaseModel):
    id: int = Field(description="The number that [n] markers in the explanation refer to")
    url: str
    title: str
    quotes: list[str] = Field(description="Passages the search tool returned from this page")
    stance: Stance = "context"


class Claim(BaseModel):
    text: str = Field(description="The claim, reworded to make sense on its own")
    quote: str | None = Field(description="The exact passage of the checked text that makes it")
    status: Literal["pending", "done", "failed"] = "pending"
    verdict: Verdict | None = None
    explanation: str | None = None
    sources: list[Source] = []


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: Literal["text", "audio"]
    status: CheckStatus
    filename: str | None
    text: str | None = Field(description="The submitted text, or the transcript of the recording")
    claims: list[Claim]
    omitted_claims: int = Field(description="Checkable claims found but left out by the claim cap")
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class TranscriptOut(BaseModel):
    text: str = Field(description="Empty if nobody speaks")


class CheckSummary(BaseModel):
    id: str
    kind: Literal["text", "audio"]
    status: CheckStatus
    title: str
    created_at: datetime
