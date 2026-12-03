import pytest
from app import create_app


@pytest.fixture
def client(tmp_path):
    c = create_app(str(tmp_path / "t.db")).test_client()
    with c.session_transaction() as s:
        s["_csrf"] = "tok"
    return c


def post(c, url, **d):
    return c.post(url, data={"_csrf": "tok", **d}, follow_redirects=True)


def test_pages_load(client):
    for u in ("/", "/tickets", "/assets", "/tickets/new", "/assets/new", "/tickets/1", "/assets/3"):
        assert client.get(u).status_code == 200


def test_csrf_required(client):
    assert client.post("/tickets/new", data={"title": "x"}).status_code == 400


def test_ticket_lifecycle(client):
    r = post(client, "/tickets/new", title="Printer jam", description="Tray 2", requester="Sam", category_id=1, priority="Low")
    assert b"created" in r.data
    r = post(client, "/tickets/3/update", status="Resolved", priority="Low", assignee_id="")
    assert b"resolution summary is required" in r.data
    r = post(client, "/tickets/3/update", status="Resolved", priority="Low", assignee_id="2", resolution="Cleared jam")
    assert b"Cleared jam" in r.data and b"Assigned to Rahul Mehta" in r.data


def test_asset_and_maintenance(client):
    post(client, "/assets/new", tag="MN-1", name="Monitor", type="Monitor")
    assert b"already exists" in post(client, "/assets/new", tag="MN-1", name="Monitor", type="Monitor").data
    r = post(client, "/assets/5/maintenance", type="Repair", description="Replaced cable", performed_by="Asha", performed_on="2025-01-01", cost="12.5")
    assert b"Replaced cable" in r.data
    assert b"Cost must be" in post(client, "/assets/5/maintenance", type="Repair", description="x", performed_by="a", performed_on="2025-01-01", cost="abc").data
