"""API: network schemes are found in seeded history and can be worked like cases."""

from app.services.network import KINDS


async def test_seeded_demo_contains_each_scheme_kind(client):
    r = await client.get("/api/v1/schemes")
    assert r.status_code == 200
    page = r.json()
    assert page["total"] >= 3
    for kind in KINDS:
        assert page["by_kind"][kind] >= 1, kind
    first = page["items"][0]
    assert first["accounts"] and first["facts"]
    assert first["severity"] in {"medium", "high", "critical"}


async def test_scheme_detail_has_hops_and_graph(client):
    items = (await client.get("/api/v1/schemes", params={"kind": "cycle"})).json()["items"]
    detail = (await client.get(f"/api/v1/schemes/{items[0]['id']}")).json()
    hops = detail["hops"]
    assert len(hops) == detail["facts"]["hops"]
    # Round trip: the last payment comes back to the first sender.
    assert hops[-1]["receiver"]["id"] == hops[0]["sender"]["id"]
    assert all(a["ts"] <= b["ts"] for a, b in zip(hops, hops[1:], strict=False))
    assert {n["id"] for n in detail["graph_nodes"]} == {a["id"] for a in detail["accounts"]}
    assert len(detail["graph_edges"]) == len(hops)


async def test_hidden_from_per_transaction_rules(client):
    """The point of the network view: the seeded schemes' payments look ordinary one by one."""
    items = (await client.get("/api/v1/schemes", params={"kind": "cycle"})).json()["items"]
    detail = (await client.get(f"/api/v1/schemes/{items[0]['id']}")).json()
    assert all(h["risk_score"] < 65 for h in detail["hops"])


async def test_rescan_is_idempotent(client):
    before = (await client.get("/api/v1/schemes")).json()["total"]
    r = await client.post("/api/v1/schemes/scan")
    assert r.status_code == 200
    assert r.json()["new"] == 0
    assert (await client.get("/api/v1/schemes")).json()["total"] == before


async def test_status_workflow(client):
    sid = (await client.get("/api/v1/schemes")).json()["items"][0]["id"]
    r = await client.patch(f"/api/v1/schemes/{sid}", json={"status": "investigating"})
    assert r.status_code == 200 and r.json()["status"] == "investigating"
    r = await client.patch(f"/api/v1/schemes/{sid}", json={"status": "escalated"})
    assert r.json()["status"] == "escalated"
    r = await client.patch(f"/api/v1/schemes/{sid}", json={"status": "open"})
    assert r.status_code == 409
    r = await client.get("/api/v1/schemes", params={"status": "escalated"})
    assert sid in [s["id"] for s in r.json()["items"]]


async def test_unknown_scheme_is_404(client):
    assert (await client.get("/api/v1/schemes/999999")).status_code == 404
