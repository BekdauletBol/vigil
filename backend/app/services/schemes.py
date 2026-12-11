"""Persisting and serving network schemes found by `services/network.py`."""

import logging
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Account, AlertStatus, Scheme, Transaction
from app.realtime.bus import EventBus, alerts_channel
from app.schemas import (
    AccountBrief,
    GraphEdge,
    GraphNode,
    ScanResult,
    SchemeDetail,
    SchemeOut,
    SchemePage,
    TransactionOut,
)
from app.services import network
from app.services.alerts import TRANSITIONS
from app.services.errors import ConflictError, NotFoundError
from app.services.risk import severity_for

log = logging.getLogger(__name__)

# The most recent transactions a scan looks at. Time windows are relative to the data, not
# to the clock, so imported history from last year is scanned as well as live traffic.
SCAN_LIMIT = 60_000
_last_scan: dict[int, float] = {}


async def scan(
    session: AsyncSession, workspace_id: int, threshold: int, bus: EventBus | None = None
) -> ScanResult:
    rows = (
        await session.execute(
            select(
                Transaction.id,
                Transaction.sender_id,
                Transaction.receiver_id,
                Transaction.amount,
                Transaction.ts,
            )
            .where(Transaction.workspace_id == workspace_id)
            .order_by(Transaction.ts.desc())
            .limit(SCAN_LIMIT)
        )
    ).all()
    edges = [
        network.Edge(str(i), s, r, float(a), ts if ts.tzinfo else ts.replace(tzinfo=UTC))
        for i, s, r, a, ts in rows
    ]
    found = network.detect(edges, network.NetworkRules(threshold=threshold))
    _last_scan[workspace_id] = time.monotonic()
    if not found:
        return ScanResult(scanned=len(edges), found=0, new=0)

    known = set(
        await session.scalars(
            select(Scheme.fingerprint).where(
                Scheme.workspace_id == workspace_id,
                Scheme.fingerprint.in_([s.fingerprint for s in found]),
            )
        )
    )
    new = [s for s in found if s.fingerprint not in known]
    rows = []
    for s in new:
        rows.append(
            Scheme(
                workspace_id=workspace_id,
                kind=s.kind,
                fingerprint=s.fingerprint,
                severity=severity_for(s.score),
                status=AlertStatus.open,
                score=s.score,
                accounts=s.accounts,
                tx_ids=[e.id for e in s.edges],
                facts=s.facts,
                total_amount=s.total,
                first_ts=s.first_ts,
                last_ts=s.last_ts,
            )
        )
    if rows:
        session.add_all(rows)
        await session.commit()
        if bus is not None:
            for row in rows:
                await bus.publish(
                    alerts_channel(workspace_id),
                    {
                        "type": "scheme.created",
                        "data": {
                            "id": row.id,
                            "kind": row.kind,
                            "score": row.score,
                            "severity": row.severity.value,
                            "total_amount": float(row.total_amount),
                        },
                    },
                )
        log.info("workspace %s: %d new network schemes", workspace_id, len(new))
    return ScanResult(scanned=len(edges), found=len(found), new=len(new))


def scanned_recently(workspace_id: int, seconds: float) -> bool:
    last = _last_scan.get(workspace_id)
    return last is not None and time.monotonic() - last < seconds


async def _accounts(session: AsyncSession, ids: set[str]) -> dict[str, Account]:
    if not ids:
        return {}
    rows = await session.scalars(select(Account).where(Account.id.in_(ids)))
    return {a.id: a for a in rows}


def _out(s: Scheme, accounts: dict[str, Account]) -> SchemeOut:
    return SchemeOut(
        id=s.id,
        kind=s.kind,
        severity=s.severity,
        status=s.status,
        score=s.score,
        facts=s.facts,
        total_amount=float(s.total_amount),
        first_ts=s.first_ts,
        last_ts=s.last_ts,
        detected_at=s.detected_at,
        accounts=[AccountBrief.model_validate(accounts[a]) for a in s.accounts if a in accounts],
    )


async def list_schemes(
    session: AsyncSession,
    workspace_id: int,
    *,
    status: AlertStatus | None = None,
    kind: str | None = None,
    limit: int = 100,
) -> SchemePage:
    filters = [Scheme.workspace_id == workspace_id]
    if status:
        filters.append(Scheme.status == status)
    if kind:
        filters.append(Scheme.kind == kind)
    rows = list(
        await session.scalars(
            select(Scheme)
            .where(*filters)
            .order_by(Scheme.score.desc(), Scheme.last_ts.desc())
            .limit(limit)
        )
    )
    total = await session.scalar(select(func.count()).select_from(Scheme).where(*filters)) or 0
    by_kind = {k: 0 for k in network.KINDS}
    by_status = {s.value: 0 for s in AlertStatus}
    for k, st, n in (
        await session.execute(
            select(Scheme.kind, Scheme.status, func.count())
            .where(Scheme.workspace_id == workspace_id)
            .group_by(Scheme.kind, Scheme.status)
        )
    ).all():
        by_kind[k] = by_kind.get(k, 0) + n
        by_status[st.value if hasattr(st, "value") else st] += n
    accounts = await _accounts(session, {a for s in rows for a in s.accounts})
    return SchemePage(
        items=[_out(s, accounts) for s in rows], total=total, by_kind=by_kind, by_status=by_status
    )


async def _get(session: AsyncSession, workspace_id: int, scheme_id: int) -> Scheme:
    s = await session.scalar(
        select(Scheme).where(Scheme.id == scheme_id, Scheme.workspace_id == workspace_id)
    )
    if s is None:
        raise NotFoundError(f"Scheme {scheme_id} not found")
    return s


async def get_scheme(session: AsyncSession, workspace_id: int, scheme_id: int) -> SchemeDetail:
    s = await _get(session, workspace_id, scheme_id)
    ids = [uuid.UUID(t) for t in s.tx_ids]
    txs = {
        str(t.id): t
        for t in (
            await session.scalars(select(Transaction).where(Transaction.id.in_(ids)))
        ).unique()
    }
    hops = [txs[t] for t in s.tx_ids if t in txs]
    accounts = await _accounts(session, set(s.accounts))

    role_subject = {s.facts.get("collector")} if s.kind == network.FAN else {s.accounts[0]}
    volume: dict[str, float] = defaultdict(float)
    agg: dict[tuple[str, str], list] = {}
    for t in hops:
        amt = float(t.amount)
        volume[t.sender_id] += amt
        volume[t.receiver_id] += amt
        e = agg.setdefault((t.sender_id, t.receiver_id), [0.0, 0, 0])
        e[0] += amt
        e[1] += 1
        e[2] = max(e[2], t.risk_score)
    nodes = [
        GraphNode(
            id=a,
            label=accounts[a].name,
            kind=accounts[a].kind.value,
            country=accounts[a].country,
            role="subject" if a in role_subject else "counterparty",
            volume=round(volume[a], 2),
        )
        for a in s.accounts
        if a in accounts
    ]
    edges = [
        GraphEdge(source=src, target=dst, amount=round(v[0], 2), count=v[1], max_score=v[2])
        for (src, dst), v in agg.items()
    ]
    return SchemeDetail(
        **_out(s, accounts).model_dump(),
        hops=[TransactionOut.model_validate(t) for t in hops],
        missing_hops=len(s.tx_ids) - len(hops),
        graph_nodes=nodes,
        graph_edges=edges,
    )


async def update_status(
    session: AsyncSession, workspace_id: int, scheme_id: int, status: AlertStatus
) -> SchemeOut:
    s = await _get(session, workspace_id, scheme_id)
    if status != s.status:
        if status not in TRANSITIONS[s.status]:
            raise ConflictError(f"Status change {s.status.value} → {status.value} is not allowed")
        s.status = status
        s.updated_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(s)
    accounts = await _accounts(session, set(s.accounts))
    return _out(s, accounts)
