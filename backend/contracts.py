"""Public API schemas. Error responses never echo submitted credential values."""

from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Credentials(Contract):
    username: Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class OwnerSetup(Credentials):
    password: Annotated[SecretStr, Field(min_length=12, max_length=128)]
    setup_token: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class SetupState(Contract):
    required: bool


def real_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Choose a valid IANA time zone.") from exc
    return value


Currency = Literal["INR", "USD", "EUR", "GBP", "JPY", "KWD"]
DateFormat = Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"]
TimeZone = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(real_timezone)]
Theme = Literal["light", "dark"]


class Preferences(Contract):
    currency: Currency
    date_format: DateFormat
    timezone: TimeZone
    theme: Theme


class PreferenceChanges(Contract):
    currency: Currency | None = None
    date_format: DateFormat | None = None
    timezone: TimeZone | None = None
    theme: Theme | None = None

    @model_validator(mode="after")
    def nonempty_changes(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("Supply at least one non-null preference.")
        return self


class OwnerSession(Contract):
    username: str
    csrf_token: str
    preferences: Preferences
    currency_locked: bool


class Problem(Contract):
    code: str
    message: str
    request_id: str
    field_errors: dict[str, str] | None = None
