from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


# --- Auth & Users ---
class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# --- Tournaments & Holes ---
class CourseHoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hole_number: int = Field(ge=1, le=18)
    par: int = Field(ge=3, le=5)


class TournamentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    course_name: str = Field(min_length=1, max_length=120)
    start_date: date
    end_date: date
    total_rounds: int = Field(default=4, ge=1, le=4)
    holes: list[CourseHoleCreate] = Field(min_length=18, max_length=18)

    @model_validator(mode="after")
    def validate_tournament(self) -> "TournamentCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        hole_numbers = {hole.hole_number for hole in self.holes}
        if hole_numbers != set(range(1, 19)):
            raise ValueError(
                "holes must contain each hole number from 1 to 18 exactly once"
            )
        return self


class TournamentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    course_name: str | None = Field(default=None, min_length=1, max_length=120)
    start_date: date | None = None
    end_date: date | None = None
    total_rounds: int | None = Field(default=None, ge=1, le=4)
    status: Literal["draft", "active", "completed"] | None = None


class TournamentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    name: str
    course_name: str
    start_date: date
    end_date: date
    total_rounds: int
    status: str


# --- Players, Entries & Scores ---
class PlayerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=100)
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2,3}$")

    @field_validator("country_code")
    @classmethod
    def uppercase_country_code(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None


class PlayerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    full_name: str
    country_code: str | None


class EntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: int
    status: Literal["active", "cut", "withdrawn"] = "active"


class EntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tournament_id: int
    player_id: int
    status: str


class HoleScoreInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hole_number: int = Field(ge=1, le=18)
    strokes: int = Field(ge=1, le=15)


class ScoreBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: int
    round_number: int = Field(ge=1, le=4)
    holes: list[HoleScoreInput] = Field(min_length=1, max_length=18)

    @model_validator(mode="after")
    def check_unique_holes(self) -> "ScoreBatchCreate":
        numbers = [hole.hole_number for hole in self.holes]
        if len(numbers) != len(set(numbers)):
            raise ValueError(
                "Duplicate hole_number entries are not allowed in one batch"
            )
        return self
