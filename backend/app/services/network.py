"""Network typologies: laundering schemes that only show up across several transactions.

Per-transaction rules (`risk.py`) look at one payment at a time. Round-tripping, money-mule
collection and layering chains look harmless hop by hop and only appear in the graph of who
paid whom, in what order and how fast. This module finds them.

Pure functions with no I/O: the input is a list of `Edge`s, the output a list of `Scheme`s.
"""

import hashlib
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CYCLE = "cycle"
FAN = "fan_in_out"
LAYERING = "layering"
KINDS = (CYCLE, FAN, LAYERING)


@dataclass(frozen=True)
class Edge:
    id: str
    src: str
    dst: str
    amount: float
    ts: datetime
    parts: tuple["Edge", ...] = ()  # set when this is one hop sent as several payments


@dataclass(frozen=True)
class NetworkRules:
    """Tunable limits. Amounts are fractions of the reporting threshold."""

    threshold: float
    # Round-tripping: money leaves an account and comes back through min_len..max_len hops.
    cycle_min_len: int = 3  # A->B->A alone is too common (loans, refunds) to flag
    cycle_max_len: int = 5
    cycle_window: timedelta = timedelta(hours=72)
    cycle_min_share: float = 0.1  # first hop >= 10% of threshold
    cycle_keep: float = 0.8  # what comes back keeps >= 80% of what left
    hop_keep: tuple[float, float] = (0.9, 1.0)  # each hop forwards 90-100% of the previous one
    # Layering: funds pass through accounts quickly, almost undiminished.
    layer_min_hops: int = 3
    layer_max_gap: timedelta = timedelta(hours=3)
    layer_min_share: float = 0.1
    # Fan-in / fan-out: many senders, then the money leaves to one or two places.
    fan_window: timedelta = timedelta(hours=12)  # collection burst before the exit
    fan_min_senders: int = 5
    fan_min_share: float = 0.2  # collected volume >= 20% of threshold
    fan_out_ratio: tuple[float, float] = (0.7, 1.15)  # main exit / inflow
    fan_max_recipients: int = 2  # the exit is the 1-2 largest recipients
    fan_exit_window: timedelta = timedelta(hours=1)  # the exit: x plus what follows it
    fan_max_single_share: float = 0.35  # mules collect many small payments, not one big one
    fan_similar_share: float = 0.75  # ...of similar size: this share of the value within 2x
    fan_burst: float = (
        3.0  # ...arriving at least this many times faster than the account's usual pace
    )
    # A hop sent as several payments between the same two accounts is still one hop.
    split_gap: timedelta = timedelta(minutes=45)
    split_even: float = 0.1  # smallest part >= this share of the largest, or it is unrelated
    split_min_hops: int = 2  # one split hop alone is usually a coincidence
    max_results: int = 200


@dataclass
class Scheme:
    kind: str
    accounts: list[str]  # in flow order; for cycles the origin first
    edges: list[Edge]
    score: int
    facts: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        key = self.kind + ":" + ",".join(sorted(e.id for e in self.edges))
        return hashlib.sha256(key.encode()).hexdigest()[:32]

    @property
    def total(self) -> float:
        return round(sum(e.amount for e in self.edges), 2)

    @property
    def first_ts(self) -> datetime:
        return min(e.ts for e in self.edges)

    @property
    def last_ts(self) -> datetime:
        return max(e.ts for e in self.edges)


def _hours(td: timedelta) -> float:
    return round(td.total_seconds() / 3600, 1)


def _out_index(edges: list[Edge]) -> dict[str, list[Edge]]:
    out: dict[str, list[Edge]] = defaultdict(list)
    for e in edges:
        if e.src != e.dst:
            out[e.src].append(e)
    for lst in out.values():
        lst.sort(key=lambda e: e.ts)
    return out


def join_splits(edges: list[Edge], rules: NetworkRules) -> list[Edge]:
    """Join payments between the same two accounts that follow each other closely.

    Splitting every hop in two is the cheapest way around a hop-by-hop detector: no single
    payment then forwards 90-100% of the previous one. The joined hop ends with its last part.
    """
    pairs: dict[tuple[str, str], list[Edge]] = defaultdict(list)
    for e in edges:
        if e.src != e.dst:
            pairs[e.src, e.dst].append(e)
    joined = []
    for (src, dst), lst in pairs.items():
        lst.sort(key=lambda e: e.ts)
        group = [lst[0]]
        for e in [*lst[1:], None]:
            if e is not None and e.ts - group[-1].ts <= rules.split_gap:
                group.append(e)
                continue
            sizes = [x.amount for x in group]
            if len(group) > 1 and min(sizes) < rules.split_even * max(sizes):
                joined += group
            elif len(group) > 1:
                total = round(sum(sizes), 2)
                joined.append(
                    Edge("+".join(x.id for x in group), src, dst, total, group[-1].ts, tuple(group))
                )
            else:
                joined.append(group[0])
            group = [e]
    return joined


def _expand(s: Scheme) -> Scheme:
    """Back from joined hops to the payments themselves."""
    if any(e.parts for e in s.edges):
        s.facts["split_hops"] = sum(bool(e.parts) for e in s.edges)
        s.edges = [p for e in s.edges for p in (e.parts or (e,))]
    return s


def find_cycles(edges: list[Edge], rules: NetworkRules) -> list[Scheme]:
    """Money that leaves an account and returns to it, hop by hop forward in time."""
    min_amount = rules.threshold * rules.cycle_min_share
    big = [e for e in edges if e.amount >= min_amount * rules.cycle_keep]
    out = _out_index(big)
    hop_lo, hop_hi = rules.hop_keep
    found: dict[frozenset, Scheme] = {}

    def walk(path: list[Edge], visited: set[str]) -> None:
        if len(found) >= rules.max_results:
            return
        first, last = path[0], path[-1]
        for e in out.get(last.dst, ()):
            if e.ts <= last.ts:
                continue
            if e.ts - first.ts > rules.cycle_window:
                break
            if not hop_lo * last.amount <= e.amount <= hop_hi * last.amount:
                continue
            if e.amount < first.amount * rules.cycle_keep:
                continue
            if e.dst == first.src:
                if len(path) + 1 < rules.cycle_min_len:
                    continue
                cyc = [*path, e]
                key = frozenset(x.id for x in cyc)
                if key not in found:
                    found[key] = _cycle_scheme(cyc)
                continue
            if e.dst in visited or len(path) + 1 >= rules.cycle_max_len:
                continue
            walk([*path, e], visited | {e.dst})

    for e in big:
        if e.amount >= min_amount and e.src != e.dst:
            walk([e], {e.src, e.dst})
    return list(found.values())


def _cycle_scheme(cyc: list[Edge]) -> Scheme:
    span = cyc[-1].ts - cyc[0].ts
    kept = cyc[-1].amount / cyc[0].amount
    score = 60 + 6 * (len(cyc) - 2) + (10 if span <= timedelta(hours=24) else 0)
    score += 8 if kept >= 0.9 else 0
    return Scheme(
        kind=CYCLE,
        accounts=[e.src for e in cyc],
        edges=cyc,
        score=min(score, 97),
        facts={
            "hops": len(cyc),
            "sent": cyc[0].amount,
            "returned": cyc[-1].amount,
            "kept_pct": round(kept * 100, 1),
            "span_hours": _hours(span),
        },
    )


def find_layering(edges: list[Edge], rules: NetworkRules) -> list[Scheme]:
    """Chains where each account forwards almost all it received within hours."""
    min_amount = rules.threshold * rules.layer_min_share
    big = sorted(
        (e for e in edges if e.amount >= min_amount and e.src != e.dst), key=lambda e: e.ts
    )
    out = _out_index(big)
    out_ts = {k: [e.ts for e in v] for k, v in out.items()}
    lo, hi = rules.hop_keep

    def successors(e: Edge) -> list[Edge]:
        lst = out.get(e.dst, [])
        i = bisect_right(out_ts.get(e.dst, []), e.ts)
        res = []
        for nxt in lst[i:]:
            if nxt.ts - e.ts > rules.layer_max_gap:
                break
            if lo * e.amount <= nxt.amount <= hi * e.amount:
                res.append(nxt)
        return res

    succ = {e.id: successors(e) for e in big}
    has_pred = {n.id for lst in succ.values() for n in lst}
    best: dict[str, list[Edge]] = {}

    def longest(e: Edge, seen: frozenset) -> list[Edge]:
        # Longest simple path of accounts starting at e (chains are short; depth-limited).
        if len(seen) > 8:
            return [e]
        options = [n for n in succ[e.id] if n.dst not in seen]
        tails = [longest(n, seen | {n.dst}) for n in options]
        return [e, *max(tails, key=len)] if tails else [e]

    for e in big:
        if e.id in has_pred:
            continue  # only start chains at their first hop
        chain = longest(e, frozenset({e.src, e.dst}))
        if len(chain) >= rules.layer_min_hops:
            key = ",".join(x.id for x in chain)
            best[key] = chain
        if len(best) >= rules.max_results:
            break

    schemes = []
    for chain in best.values():
        gaps = [b.ts - a.ts for a, b in zip(chain, chain[1:], strict=False)]
        span = chain[-1].ts - chain[0].ts
        kept = chain[-1].amount / chain[0].amount
        max_gap = max(gaps)
        score = (
            55
            + 8 * (len(chain) - rules.layer_min_hops)
            + (10 if max_gap <= timedelta(hours=2) else 0)
        )
        score += 8 if kept >= 0.95 else 0
        schemes.append(
            Scheme(
                kind=LAYERING,
                accounts=[chain[0].src, *[e.dst for e in chain]],
                edges=chain,
                score=min(score, 96),
                facts={
                    "hops": len(chain),
                    "entered": chain[0].amount,
                    "exited": chain[-1].amount,
                    "kept_pct": round(kept * 100, 1),
                    "span_hours": _hours(span),
                    "max_gap_hours": _hours(max_gap),
                },
            )
        )
    return schemes


def find_fan_in_out(edges: list[Edge], rules: NetworkRules) -> list[Scheme]:
    """A collector account: many similar payments in, then almost all of it out at once.

    Anchored on the exit: for every large outgoing payment, look back for the collection window
    that it empties. Exits are rare, so a busy workspace stays cheap to scan.
    """
    incoming: dict[str, list[Edge]] = defaultdict(list)
    for e in edges:
        if e.src != e.dst:
            incoming[e.dst].append(e)
    out = _out_index(edges)
    min_volume = rules.threshold * rules.fan_min_share
    lo, hi = rules.fan_out_ratio
    schemes = []

    for acc, outs in out.items():
        ins = sorted(incoming.get(acc, []), key=lambda e: e.ts)
        if len({e.src for e in ins}) < rules.fan_min_senders:
            continue
        in_ts = [e.ts for e in ins]
        out_ts = [e.ts for e in outs]
        span_h = max((in_ts[-1] - in_ts[0]).total_seconds() / 3600, 24.0)
        base_rate = len(ins) / span_h  # payments in per hour, over everything scanned
        found: list[Scheme] = []
        for x in outs:
            if x.amount < min_volume * lo / rules.fan_max_recipients:
                continue
            # Exit: what x's recipient gets right after x, plus at most one other recipient.
            after = outs[bisect_right(out_ts, x.ts - timedelta(microseconds=1)) :]
            per: Counter = Counter()
            for o in after:
                if o.ts - x.ts > rules.fan_exit_window:
                    break
                per[o.dst] += o.amount
            ranked = [(x.dst, per.pop(x.dst))]
            if rules.fan_max_recipients > 1 and per:
                ranked += per.most_common(1)
            exits = [sum(v for _, v in ranked[:k]) for k in range(1, len(ranked) + 1)]
            # Collection: grow the window backwards from x, check each start.
            end = bisect_right(in_ts, x.ts)
            first = bisect_right(in_ts, x.ts - rules.fan_window)
            senders: set[str] = set()
            inflow = 0.0
            best: Scheme | None = None
            best_key: tuple[float, int] = (0.0, 0)
            for i in range(end - 1, first - 1, -1):
                senders.add(ins[i].src)
                inflow += ins[i].amount
                if len(senders) < rules.fan_min_senders or inflow < min_volume:
                    continue
                k = next((k for k, v in enumerate(exits, 1) if lo * inflow <= v <= hi * inflow), 0)
                if not k:
                    continue
                top = [r for r, _ in ranked[:k]]
                window = ins[i:end]
                if any(r in senders for r in top):
                    continue
                if max(e.amount for e in window) > rules.fan_max_single_share * inflow:
                    continue
                share, core = _similar(window)
                similar = round(share, 2)
                if similar < rules.fan_similar_share:
                    continue
                burst_h = max((core[-1].ts - core[0].ts).total_seconds() / 3600, 1 / 60)
                if len(core) / burst_h < rules.fan_burst * base_rate:
                    continue
                # The tightest, most uniform collection wins; stray small payments stay out.
                key = (similar, len(senders))
                if best is not None and key <= best_key:
                    continue
                score = 55 + 3 * (len(senders) - rules.fan_min_senders)
                score += 10 if k == 1 else 0
                score += 8 if exits[k - 1] >= 0.85 * inflow else 0
                best, best_key = _fan_scheme(acc, window, after, min(score, 95), top, x, rules), key
            if best:
                found.append(best)
        # Several collections through one account are separate schemes; overlapping ones are not.
        taken: set[str] = set()
        for sch in sorted(found, key=lambda sc: -sc.score):
            ids = {e.id for e in sch.edges}
            if not ids & taken:
                schemes.append(sch)
                taken |= ids
    return schemes


def _similar(window: list[Edge]) -> tuple[float, list[Edge]]:
    """Payments of similar size and the share of the collected *value* they carry.

    Value-weighted, so a few unrelated small payments to an active account don't hide a mule,
    while one large payment among small ones does not look like collection.
    """
    amounts = sorted(e.amount for e in window)
    total = sum(amounts)
    acc, median = 0.0, amounts[-1]
    for x in amounts:  # value-weighted median
        acc += x
        if acc >= total / 2:
            median = x
            break
    similar = [e for e in window if median / 2 <= e.amount <= median * 2]
    return sum(e.amount for e in similar) / total, similar


def _fan_scheme(acc, window, after, score, top, x, rules) -> Scheme:
    exits = [o for o in after if o.dst in top and o.ts - x.ts <= rules.fan_exit_window]
    senders = sorted({e.src for e in window})
    inflow = sum(e.amount for e in window)
    outflow = sum(e.amount for e in exits)
    return Scheme(
        kind=FAN,
        accounts=[*senders, acc, *top],
        edges=[*window, *exits],
        score=score,
        facts={
            "collector": acc,
            "senders": len(senders),
            "recipients": len(top),
            "inflow": round(inflow, 2),
            "outflow": round(outflow, 2),
            "out_pct": round(outflow / inflow * 100, 1),
            "collect_hours": _hours(window[-1].ts - window[0].ts),
            "exit_delay_hours": _hours(max(exits[0].ts - window[-1].ts, timedelta(0))),
        },
    )


def detect(edges: list[Edge], rules: NetworkRules) -> list[Scheme]:
    """All schemes, strongest first. A layering chain mostly made of a found ring is dropped.

    Rings and chains are searched twice: over the payments as they are, then with split hops
    joined. The second pass only adds schemes that need a joined hop and are not known yet.
    """

    def mostly_in(s: Scheme, known: list[frozenset]) -> bool:
        ids = {e.id for e in s.edges}
        return any(len(ids & k) * 2 >= len(ids) for k in known)

    cycles = find_cycles(edges, rules)
    cycle_sets = [frozenset(e.id for e in s.edges) for s in cycles]
    layering = [s for s in find_layering(edges, rules) if not mostly_in(s, cycle_sets)]

    joined = join_splits(edges, rules)
    if len(joined) < len(edges):
        known = cycle_sets + [frozenset(e.id for e in s.edges) for s in layering]
        for find, into in ((find_cycles, cycles), (find_layering, layering)):
            for s in find(joined, rules):
                needs_join = sum(bool(e.parts) for e in s.edges) >= rules.split_min_hops
                s = _expand(s)
                if needs_join and not mostly_in(s, known):
                    into.append(s)
                    known.append(frozenset(e.id for e in s.edges))

    found = [*cycles, *layering, *find_fan_in_out(edges, rules)]
    found.sort(key=lambda s: (-s.score, s.first_ts))
    return found[: rules.max_results]
