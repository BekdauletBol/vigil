"""Measure the network-scheme detectors on synthetic traffic.

    cd backend && uv run python -m scripts.eval_network

1. Background only: 50,000 random payments among 80 accounts in 24 hours (denser per account
   than real banking). Everything found here is a false positive.
2. Live demo conditions: 12 hours at 0.5 payments/s with a scheme of a random kind replayed
   every 8-15 minutes, exactly as the demo simulator does. Recall = planted schemes found.
"""

import random
import time
from collections import Counter
from datetime import UTC, datetime, timedelta

from app.services.generator import SCHEME_KINDS, make_accounts, network_scheme, scenario
from app.services.network import Edge, NetworkRules, detect

THRESHOLD = 7_000_000
RULES = NetworkRules(threshold=THRESHOLD)
T0 = datetime(2026, 12, 1, tzinfo=UTC)


def background_only(seeds: int = 5) -> None:
    counts = []
    for seed in range(1, seeds + 1):
        edges = _background(seed)
        start = time.perf_counter()
        found = detect(edges, RULES)
        took = time.perf_counter() - start
        counts.append(len(found))
    print(f"background: {len(edges):,} payments x {seeds} seeds, scan {took:.2f}s")
    print(f"  false positives per seed: {counts}, mean {sum(counts) / seeds}")


def _background(seed: int) -> list[Edge]:
    rng = random.Random(seed)
    accounts = [f"A{i}" for i in range(80)]
    return [
        Edge(
            str(k),
            *rng.sample(accounts, 2),
            round(10 ** rng.gauss(4.6, 0.55), -2),
            T0 + timedelta(seconds=rng.uniform(0, 86_400)),
        )
        for k in range(50_000)
    ]


def live_conditions(seed: int = 11, hours: int = 12) -> None:
    rng = random.Random(seed)
    accounts = make_accounts(rng, 80, T0)
    payments, planted = [], []
    t = T0
    while t < T0 + timedelta(hours=hours):
        payments += scenario(rng, accounts, THRESHOLD, t)
        t += timedelta(seconds=rng.expovariate(0.5))
    t = T0 + timedelta(minutes=3)
    while t < T0 + timedelta(hours=hours):
        kind = rng.choice(SCHEME_KINDS)
        steps = network_scheme(rng, accounts, THRESHOLD, t, kind, minute=timedelta(seconds=0.5))
        payments += steps
        planted.append((kind, {p["ts"] for p in steps}))
        t += timedelta(minutes=rng.uniform(8, 15))

    ts = {str(i): p["ts"] for i, p in enumerate(payments)}
    edges = [
        Edge(str(i), p["sender_id"], p["receiver_id"], p["amount"], p["ts"])
        for i, p in enumerate(payments)
    ]
    start = time.perf_counter()
    found = detect(edges, RULES)
    took = time.perf_counter() - start

    def covers(s, stamps) -> bool:
        return len({ts[e.id] for e in s.edges} & stamps) >= 0.6 * len(stamps)

    total = Counter(k for k, _ in planted)
    hit = Counter(
        k for k, stamps in planted if any(s.kind == k and covers(s, stamps) for s in found)
    )
    extra = Counter(s.kind for s in found if not any(covers(s, st) for _, st in planted))
    print(
        f"live: {len(payments):,} payments over {hours}h, {len(planted)} planted, scan {took:.2f}s"
    )
    for k in SCHEME_KINDS:
        print(f"  {k:<11} recall {hit[k]}/{total[k]}   other schemes found: {extra[k]}")


if __name__ == "__main__":
    background_only()
    live_conditions()
