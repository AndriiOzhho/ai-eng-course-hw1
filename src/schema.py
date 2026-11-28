"""Pydantic schema for dating adverts from *The Link* (1920-1921).

Two models:
- AdExtraction  - what the LLM fills in; its JSON Schema is sent for structured output.
- Advertisement - AdExtraction + ad_id. The id comes from the file name, not from the
  model, so the model is never asked for it. Golden files and saved results use this one.

Field descriptions are deliberately left out: every instruction to the model lives in the
versioned prompt files (prompts/), so changing the schema never silently changes the prompt.

Validators check only impossible values the JSON Schema cannot express (age outside
10-100, age_min > age_max). A failed check triggers the single repair attempt (src/runner.py).
Content mistakes (e.g. a wrong or expanded location) are not validation errors: they are
measured by field accuracy against the golden set.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator, model_validator

# Plausible ages for an advert author or partner. Also catches the advert number,
# e.g. "(210)", being mistaken for an age.
AGE_MIN = 10
AGE_MAX = 100


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"
    UNKNOWN = "unknown"


class RelationshipGoal(StrEnum):
    CORRESPONDENCE = "correspondence"
    ACQUAINTANCE = "acquaintance"
    BUSINESS_AND_FRIENDSHIP = "business_and_friendship"
    PAYING_GUEST = "paying_guest"
    UNSPECIFIED = "unspecified"


def _check_age(value: int | None, field_name: str) -> int | None:
    if value is not None and not AGE_MIN <= value <= AGE_MAX:
        raise ValueError(f"{field_name}={value} is outside the plausible range {AGE_MIN}-{AGE_MAX}")
    return value


class PartnerPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gender: Gender
    age_min: int | None
    age_max: int | None
    location: str | None
    attributes: list[str]

    @field_validator("age_min", "age_max")
    @classmethod
    def age_in_range(cls, value: int | None, info: ValidationInfo) -> int | None:
        return _check_age(value, info.field_name)

    @model_validator(mode="after")
    def min_not_above_max(self) -> "PartnerPreferences":
        if self.age_min is not None and self.age_max is not None and self.age_min > self.age_max:
            raise ValueError(f"age_min ({self.age_min}) is greater than age_max ({self.age_max})")
        return self


class AdExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    author_gender: Gender
    author_age: int | None
    author_location: str | None
    author_attributes: list[str]
    relationship_goal: RelationshipGoal
    partner_preferences: PartnerPreferences

    @field_validator("author_age")
    @classmethod
    def age_in_range(cls, value: int | None, info: ValidationInfo) -> int | None:
        return _check_age(value, info.field_name)


class Advertisement(AdExtraction):
    ad_id: str
