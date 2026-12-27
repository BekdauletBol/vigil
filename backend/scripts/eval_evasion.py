"""Stress the network detectors: many random seeds, and launderers who adapt.

    cd backend && uv run python -m scripts.eval_evasion [seeds]

`eval_network` checks one seed. Here each scheme kind is planted into background traffic with
many seeds, first as the simulator plays it and then with one change a launderer could make to
slip under a limit. A detector that only knows our own simulator would fail this table.
"""

import json
import random
import sys
from datetime import UTC, datetime, timedelta

from app.services.generator import make_accounts, network_scheme, scenario
from app.services.network import Edge, NetworkRules, detect

THRESHOLD = 7_000_000
RULES = NetworkRules(threshold=THRESHOLD)
T0 = datetime(2026, 12, 1, tzinfo=UTC)


def split(rng, steps, parts):
    """Send every hop in several smaller payments a few minutes apart."""
    out = []
    for p in steps:
        cuts = sorted(
            rng.uniform(0.25, 0.75) if parts == 2 else rng.random() for _ in range(parts - 1)
        )
        for i, (a, b) in enumerate(zip([0, *cuts], [*cuts, 1], strict=True)):
            out.append(
                p
                | {
                    "amount": round(p["amount"] * (b - a), -2),
                    "ts": p["ts"] + timedelta(minutes=4 * i),
                }
            )
    return out


def skim(steps, share):
    """Each account keeps `share` of the money as its fee."""
    return [p | {"amount": round(p["amount"] * (1 - share) ** i, -2)} for i, p in enumerate(steps)]


def slow(steps, times):
    return [p | {"ts": steps[0]["ts"] + (p["ts"] - steps[0]["ts"]) * times} for p in steps]


def exits(rng, steps, n):
    """The mule empties the account to n recipients instead of one."""
    *ins, last = steps
    return [
        *ins,
        *(
            last
            | {
                "amount": round(last["amount"] / n, -2),
                "receiver_id": f"X{rng.random()}",
                "ts": last["ts"] + timedelta(minutes=5 * i),
            }
            for i in range(n)
        ),
    ]


VARIANTS = {
    "cycle": {
        "as simulated": lambda r, s: s,
        "fee of 8% per hop": lambda r, s: skim(s, 0.08),
        "fee of 15% per hop": lambda r, s: skim(s, 0.15),
        "each hop split in two": lambda r, s: split(r, s, 2),
        "each hop split in three": lambda r, s: split(r, s, 3),
        "five times slower": lambda r, s: slow(s, 5),
    },
    "layering": {
        "as simulated": lambda r, s: s,
        "fee of 8% per hop": lambda r, s: skim(s, 0.08),
        "fee of 15% per hop": lambda r, s: skim(s, 0.15),
        "each hop split in two": lambda r, s: split(r, s, 2),
        "each hop split in three": lambda r, s: split(r, s, 3),
        "five times slower": lambda r, s: slow(s, 5),
    },
    "fan_in_out": {
        "as simulated": lambda r, s: s,
        "mule keeps 25%": lambda r, s: [
            *s[:-1],
            s[-1] | {"amount": round(s[-1]["amount"] * 0.8, -2)},
        ],
        "exit to three recipients": lambda r, s: exits(r, s, 3),
        "collected over a day": lambda r, s: slow(s, 12),
    },
}


def run(kind, change, seed):
    """One scheme in 6 hours of background traffic. Returns (found, false alarms)."""
    rng = random.Random(seed * 1000 + 7)
    accounts = make_accounts(rng, 80, T0)
    payments, t = [], T0 - timedelta(hours=3)
    while t < T0 + timedelta(hours=9):
        payments += scenario(rng, accounts, THRESHOLD, t)
        t += timedelta(seconds=rng.expovariate(1 / 60))
    steps = change(rng, network_scheme(rng, accounts, THRESHOLD, T0, kind))
    edges = [
        Edge(f"b{i}", p["sender_id"], p["receiver_id"], p["amount"], p["ts"])
        for i, p in enumerate(payments)
    ]
    edges += [
        Edge(f"s{i}", p["sender_id"], p["receiver_id"], p["amount"], p["ts"])
        for i, p in enumerate(steps)
    ]
    planted = {f"s{i}" for i in range(len(steps))}
    found = detect(edges, RULES)
    # split payments show up as one of several parallel paths, so require the flow, not every part
    hops = {(p["sender_id"], p["receiver_id"]) for p in steps}
    hit = any(
        len({(e.src, e.dst) for e in s.edges if e.id in planted}) >= 0.6 * len(hops) for s in found
    )
    return hit, sum(not {e.id for e in s.edges} & planted for s in found)


def main(seeds=100):
    out = []
    for kind, variants in VARIANTS.items():
        for name, change in variants.items():
            res = [run(kind, change, s) for s in range(seeds)]
            row = {
                "kind": kind,
                "variant": name,
                "found": sum(h for h, _ in res),
                "of": seeds,
                "false_alarms_per_run": round(sum(f for _, f in res) / seeds, 2),
            }
            out.append(row)
            print(
                f"{kind:<11} {name:<26} found {row['found']}/{seeds}   false alarms per run {row['false_alarms_per_run']}",
                flush=True,
            )
    return out


if __name__ == "__main__":
    rows = main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w") as f:
            json.dump(rows, f, indent=1)
