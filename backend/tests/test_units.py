"""Pure functions, no server needed."""
import uuid
from datetime import datetime

import pytest

from app.models import PrechatField, User
from app.schemas.staff import normalise_origin
from app.services.assignment import Candidate, next_agent
from app.services.prechat import PrechatError, validate_answers, visitor_identity


def field(type_="text", required=False, options=()):
    return PrechatField(id=uuid.uuid4(), label="Field", type=type_, required=required, options=list(options))


@pytest.mark.parametrize("raw, expected", [
    ("https://Example.com/", "https://example.com"),
    ("https://example.com:443", "https://example.com"),
    ("http://localhost:8092", "http://localhost:8092"),
])
def test_origins_are_normalised(raw, expected):
    assert normalise_origin(raw) == expected


@pytest.mark.parametrize("raw", ["*", "https://*.example.com", "example.com", "https://a.com/path", "ftp://a.com", "javascript:x"])
def test_bad_origins_are_refused(raw):
    with pytest.raises(ValueError):
        normalise_origin(raw)


@pytest.mark.parametrize("type_, value, ok", [
    ("email", "a@example.com", True), ("email", "a@", False), ("email", "a@example.com\nBcc: b@example.com", False),
    ("phone", "+91 98765 43210", True), ("phone", "12", False), ("phone", "call me now", False),
    ("dropdown", "Sales", True), ("dropdown", "Other", False),
    ("text", "x" * 201, False), ("textarea", "x" * 201, True),
])
def test_answer_types(type_, value, ok):
    f = field(type_, options=["Sales"])
    if ok:
        assert validate_answers([f], {f.id: value})[0]["value"] == value
    else:
        with pytest.raises(PrechatError):
            validate_answers([f], {f.id: value})


def test_blank_required_and_unknown_fields_are_errors():
    f, stranger = field(required=True), uuid.uuid4()
    with pytest.raises(PrechatError) as caught:
        validate_answers([f], {f.id: "  ", stranger: "x"})
    assert caught.value.errors.keys() == {str(f.id), str(stranger)}


def test_visitor_identity():
    answers = [{"label": "Your name", "type": "text", "value": "Ann"}, {"label": "Mail", "type": "email", "value": "a@b.co"}]
    assert visitor_identity(answers) == ("Ann", "a@b.co")
    assert visitor_identity([]) == ("Visitor", None)


def candidate(last_no, inboxes=(), all_inboxes=False, open_chats=0):
    user = User(id=uuid.uuid4(), last_assigned_no=last_no, all_inboxes=all_inboxes, max_open_chats=2,
                created_at=datetime(2026, 1, 1))
    return Candidate(user, open_chats, set(inboxes))


def test_next_agent_is_the_eligible_one_assigned_longest_ago():
    inbox, other = uuid.uuid4(), uuid.uuid4()
    recent, oldest = candidate(9, [inbox]), candidate(5, all_inboxes=True)
    no_access, full = candidate(1, [other]), candidate(2, [inbox], open_chats=2)
    assert next_agent([recent, no_access, full, oldest], inbox) is oldest
    assert next_agent([no_access, full], inbox) is None
