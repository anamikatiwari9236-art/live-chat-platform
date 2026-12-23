"""Validate pre-chat answers against the form stored for the inbox."""
import re
import uuid

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.models import PrechatField

MAX_LENGTH = {"text": 200, "email": 254, "phone": 30, "dropdown": 100, "textarea": 2000}
_email = TypeAdapter(EmailStr)


class PrechatError(ValueError):
    """Carries one message per invalid field, keyed by field id."""

    def __init__(self, errors: dict[str, str]):
        super().__init__("Some answers are missing or not valid")
        self.errors = errors


def _problem(field: PrechatField, value: str) -> str | None:
    if not value:
        return f"{field.label} is required" if field.required else None
    if len(value) > MAX_LENGTH[field.type] or "\x00" in value:
        return f"{field.label} is not valid"
    if field.type == "email":
        try:
            _email.validate_python(value)
        except ValidationError:
            return f"{field.label} must be a valid email address"
    if field.type == "phone" and not (
        re.fullmatch(r"\+?[0-9 ().-]+", value) and 6 <= len(re.sub(r"\D", "", value)) <= 15
    ):
        return f"{field.label} must be a valid phone number"
    if field.type == "dropdown" and value not in field.options:
        return f"{field.label} must be one of the listed options"
    return None


def validate_answers(fields: list[PrechatField], answers: dict[uuid.UUID, str]) -> list[dict]:
    """Return a snapshot of the answers in form order, or raise PrechatError."""
    known = {field.id for field in fields}
    errors = {str(key): "This field is not part of the form" for key in answers if key not in known}
    snapshot = []
    for field in fields:
        value = answers.get(field.id, "").strip()
        if problem := _problem(field, value):
            errors[str(field.id)] = problem
        elif value:
            snapshot.append({"label": field.label, "type": field.type, "value": value})
    if errors:
        raise PrechatError(errors)
    return snapshot


def visitor_identity(answers: list[dict]) -> tuple[str, str | None]:
    """Pick a display name and email address out of the answers."""
    email = next((a["value"] for a in answers if a["type"] == "email"), None)
    name = next((a["value"] for a in answers if a["type"] == "text" and "name" in a["label"].lower()), None)
    return (name or email or "Visitor")[:100], email
