import jwt
import pytest

from tests.helpers import ADMIN_PASSWORD, close_code

NO_ID = "00000000-0000-4000-8000-0000000000ff"


async def login(api, email, password):
    return await api.call("POST", "/auth/login", json={"email": email, "password": password})


async def test_login_returns_working_token(api):
    response = await login(api, "Admin@Test.dev", ADMIN_PASSWORD)
    assert response.status_code == 200
    me = await api.call("GET", "/me", response.json()["access_token"], expect=200)
    assert me.json()["role"] == "admin"
    assert "password_hash" not in me.text


async def test_unknown_email_and_wrong_password_look_the_same(api):
    wrong = await login(api, "admin@test.dev", "nope")
    unknown = await login(api, "ghost@test.dev", "nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_account_locks_after_repeated_failures(api):
    for _ in range(5):
        assert (await login(api, "admin@test.dev", "nope")).status_code == 401
    locked = await login(api, "admin@test.dev", ADMIN_PASSWORD)
    assert locked.status_code == 429
    assert "retry-after" in locked.headers


async def test_forged_and_missing_tokens_are_rejected(api):
    forged = jwt.encode({"sub": api.admin.id, "ver": 0, "aud": "staff", "exp": 9999999999}, "x" * 40, "HS256")
    unsigned = jwt.encode({"sub": api.admin.id, "ver": 0, "aud": "staff", "exp": 9999999999}, None, "none")
    for token in (None, "garbage", forged, unsigned):
        await api.call("GET", "/me", token, expect=401)


@pytest.mark.parametrize("method, path", [
    ("GET", "/agents"), ("POST", "/agents"), ("PATCH", f"/agents/{NO_ID}"),
    ("DELETE", f"/agents/{NO_ID}"), ("GET", "/inboxes"), ("POST", "/inboxes"),
    ("PUT", f"/inboxes/{NO_ID}"), ("GET", f"/inboxes/{NO_ID}/prechat-form"),
    ("PUT", f"/inboxes/{NO_ID}/prechat-form"), ("GET", "/reports"), ("POST", "/canned-replies"),
    ("PUT", f"/canned-replies/{NO_ID}"), ("DELETE", f"/canned-replies/{NO_ID}"),
])
async def test_agent_gets_403_on_admin_endpoints(api, method, path):
    agent = await api.agent("Bob")
    await api.call(method, path, agent.token, json={}, expect=403)


async def test_agent_cannot_escalate_by_adding_fields(api):
    agent = await api.agent("Bob")
    await api.call("PUT", "/me/availability", agent.token, expect=422,
                   json={"availability": "online", "role": "admin", "all_inboxes": True})
    assert (await api.call("GET", "/me", agent.token)).json()["role"] == "agent"


@pytest.mark.parametrize("change", [{"is_active": False}, {"password": "another-password-1"}])
async def test_deactivation_and_password_change_end_sessions(api, change):
    agent = await api.agent("Bob")
    async with api.staff_socket(agent, on=1) as socket:
        await api.call("PATCH", f"/agents/{agent.id}", api.admin.token, json=change, expect=200)
        assert await close_code(socket) == 4401
    await api.call("GET", "/me", agent.token, expect=401)


async def test_admin_cannot_lock_themselves_out(api):
    path = f"/agents/{api.admin.id}"
    await api.call("DELETE", path, api.admin.token, expect=400)
    await api.call("PATCH", path, api.admin.token, json={"is_active": False}, expect=400)


async def test_duplicate_email_is_a_clear_error(api):
    await api.agent("Bob")
    await api.call("POST", "/agents", api.admin.token, expect=409,
                   json={"email": "BOB@test.dev", "name": "Bob 2", "password": "long-enough-1"})


async def test_staff_socket_needs_a_valid_token(api):
    async with api.raw_socket("/ws/staff", {"token": "garbage"}) as socket:
        assert await close_code(socket) == 4401
