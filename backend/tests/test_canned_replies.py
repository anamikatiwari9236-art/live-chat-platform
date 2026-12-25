import pytest

HOURS = {"title": "Opening hours", "body": "We are open from 9 to 5.\nMonday to Friday."}


async def test_admin_writes_replies_and_agents_use_them(api):
    admin, agent = api.admin.token, await api.agent("Bob")
    created = (await api.call("POST", "/canned-replies", admin, json=HOURS, expect=201)).json()
    await api.call("POST", "/canned-replies", admin, json={"title": "greeting", "body": "Hello!"}, expect=201)
    replies = (await api.call("GET", "/canned-replies", agent.token, on=1, expect=200)).json()
    assert [r["title"] for r in replies] == ["greeting", "Opening hours"]  # capitals do not matter
    assert replies[1] == created == {"id": created["id"], **HOURS}

    path = f"/canned-replies/{created['id']}"
    changed = {"title": "Hours", "body": "Open all day."}
    assert (await api.call("PUT", path, admin, json=changed, expect=200)).json() == {"id": created["id"], **changed}
    await api.call("DELETE", path, admin, expect=204)
    replies = (await api.call("GET", "/canned-replies", agent.token, expect=200)).json()
    assert [r["title"] for r in replies] == ["greeting"]
    await api.call("PUT", path, admin, json=changed, expect=404)
    await api.call("DELETE", path, admin, expect=404)


async def test_a_title_is_used_only_once(api):
    first = (await api.call("POST", "/canned-replies", api.admin.token, json=HOURS, expect=201)).json()
    await api.call("POST", "/canned-replies", api.admin.token, json=HOURS, expect=409)
    other = (await api.call("POST", "/canned-replies", api.admin.token, json={**HOURS, "title": "Other"}, expect=201)).json()
    await api.call("PUT", f"/canned-replies/{other['id']}", api.admin.token, json=HOURS, expect=409)
    await api.call("PUT", f"/canned-replies/{first['id']}", api.admin.token, json={**HOURS, "body": "New"}, expect=200)


@pytest.mark.parametrize("change", [{"title": " "}, {"title": "x" * 101}, {"body": ""}, {"body": "x" * 4001}])
async def test_a_reply_must_fit_into_one_message(api, change):
    await api.call("POST", "/canned-replies", api.admin.token, json={**HOURS, **change}, expect=422)
