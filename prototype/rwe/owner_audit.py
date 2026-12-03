"""Read-only owner projection of node, release-barrier and receipt facts.

Release ordering comes from one SQLite snapshot, never from comparing clocks on
different authorities. Node and stop reads are separate observations. This view
does not revoke grants, retry commands, disclose results or recall deliveries.
"""
import json
import time

from .database import database
from .node_api import RPCError


def owner_revocation_status(actor, owned, nodes, session, releases):
    person = actor.get("person")
    if type(person) is not int or not 1 <= person <= 24 or not actor.get("subject"):
        raise RPCError("NOT_AUTHORIZED")
    node_id = f"PN-SYN-{person:02}"
    grants = owned.get("grants", [])
    if owned.get("node_id") != node_id or any(
        g.get("owner_ref") != actor["subject"] or g.get("node_id") != node_id
        for g in grants
    ):
        raise RPCError("NOT_AUTHORIZED")

    # These are trusted local ledger rows. Only the explicit projection below
    # can leave this function; artifacts, hashes, permits and recipients cannot.
    with database(releases.ledger.path) as conn:
        conn.execute("BEGIN")
        watermark = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events").fetchone()[0]
        records = {row["object_id"]: json.loads(row["payload"]) for row in conn.execute(
            "SELECT object_id, payload FROM events WHERE seq IN "
            "(SELECT MAX(seq) FROM events GROUP BY object_id)"
        )}
    committed = [r for key, r in records.items() if key.startswith("REL-") and r.get("state") == "COMMITTED"]
    acknowledged = {r["delivery_id"] for key, r in records.items()
                    if key.startswith("ACK-") and r.get("state") == "DELIVERED"}
    entries = []
    for grant in grants:
        grant_id = grant["grant_id"]
        barrier = records.get("BARRIER-" + grant_id)
        revoked = grant["state"] == "REVOKED"
        if not revoked and not barrier:
            continue
        barrier_view = {"state": "PENDING", "seq": None, "grant_revision": None, "at": None}
        if barrier:
            barrier_view = {
                "state": "CONFIRMED" if barrier["grant_revision"] >= grant["revision"] else "OUTDATED",
                "seq": barrier["barrier_seq"], "grant_revision": barrier["grant_revision"], "at": barrier["at"],
            }
        deliveries = []
        for release in committed:
            if not any(p["grant_id"] == grant_id and p["node_id"] == node_id for p in release["permits"]):
                continue
            order = "NO_CONFIRMED_BARRIER"
            if barrier:
                order = "BEFORE_BARRIER" if release["commit_seq"] < barrier["barrier_seq"] else "AFTER_BARRIER_REQUIRES_REVIEW"
            deliveries.append({
                "release_id": release["release_id"], "delivery_id": release["delivery_id"],
                "commit_seq": release["commit_seq"], "committed_at": release["committed_at"], "order": order,
                "receipt_state": "RECEIPT_RECORDED" if release["delivery_id"] in acknowledged else "ACCESS_COMMITTED_PENDING_ACK",
            })
        stop_state = "UNKNOWN_STOP"
        # An offline revocation can commit a barrier before the personal node
        # confirms revocation. An idle worker must not imply that consent ended.
        if revoked:
            try:
                response = nodes.call(person, "/rwe/v1/stop-status", {"grant_id": grant_id}, session)
                if response.get("grant_id") == grant_id and response.get("stop_state") == "STOPPED":
                    stop_state = "STOPPED"
            except RPCError:
                pass
        entries.append({
            "grant_id": grant_id, "node_state": grant["state"], "node_revision": grant["revision"],
            "revoked_at": grant.get("revoked_at") if revoked else None, "barrier": barrier_view,
            "stop_state": stop_state, "deliveries": sorted(deliveries, key=lambda d: d["commit_seq"]),
        })
    return {"schema_id": "owner-revocation-status/1", "scope": "SELF_ONLY", "checked_at": time.time(),
            "release_ledger_seq": watermark, "atomic_across_authorities": False, "entries": entries}
