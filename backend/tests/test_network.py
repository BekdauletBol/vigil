import random
from datetime import UTC, datetime, timedelta

from app.services.network import (
    CYCLE,
    FAN,
    LAYERING,
    Edge,
    NetworkRules,
    detect,
    find_cycles,
    find_fan_in_out,
    find_layering,
    join_splits,
)

T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
RULES = NetworkRules(threshold=7_000_000)
_n = 0


def e(src, dst, amount, hours) -> Edge:
    global _n
    _n += 1
    return Edge(f"t{_n}", src, dst, amount, T0 + timedelta(hours=hours))


def test_cycle_found_with_facts():
    cyc = [
        e("A", "B", 9_000_000, 0),
        e("B", "C", 8_900_000, 2),
        e("C", "D", 8_800_000, 5),
        e("D", "A", 8_700_000, 9),
    ]
    found = find_cycles(cyc, RULES)
    assert len(found) == 1
    s = found[0]
    assert s.kind == CYCLE
    assert s.accounts == ["A", "B", "C", "D"]
    assert s.facts["hops"] == 4
    assert s.facts["kept_pct"] == 96.7
    assert s.score >= 80


def test_cycle_needs_forward_time_and_kept_amount():
    backwards = [e("A", "B", 9_000_000, 5), e("B", "C", 8_900_000, 1), e("C", "A", 8_800_000, 3)]
    shrunk = [e("A", "B", 9_000_000, 0), e("B", "C", 8_000_000, 1), e("C", "A", 7_000_000, 2)]
    small = [e("A", "B", 100_000, 0), e("B", "C", 99_000, 1), e("C", "A", 98_000, 2)]
    too_slow = [e("A", "B", 9_000_000, 0), e("B", "C", 8_900_000, 1), e("C", "A", 8_800_000, 100)]
    for case in (backwards, shrunk, small, too_slow):
        assert find_cycles(case, RULES) == []


def test_cycle_rotations_are_reported_once():
    cyc = [
        e("A", "B", 9_000_000, 0),
        e("B", "C", 8_950_000, 1),
        e("C", "A", 8_900_000, 2),
        e("A", "B", 8_850_000, 3),
        e("B", "C", 8_800_000, 4),
    ]
    found = find_cycles(cyc, RULES)
    keys = {s.fingerprint for s in found}
    assert len(keys) == len(found)


def test_layering_chain():
    chain = [
        e("SRC", "L1", 20_000_000, 0),
        e("L1", "L2", 19_700_000, 0.5),
        e("L2", "L3", 19_500_000, 1.5),
        e("L3", "OUT", 19_300_000, 2.5),
    ]
    found = find_layering(chain, RULES)
    assert len(found) == 1
    s = found[0]
    assert s.kind == LAYERING
    assert s.accounts == ["SRC", "L1", "L2", "L3", "OUT"]
    assert s.facts["hops"] == 4
    assert s.facts["max_gap_hours"] == 1.0


def test_layering_ignores_slow_or_split_hops():
    slow = [e("S", "A", 20_000_000, 0), e("A", "B", 19_800_000, 10), e("B", "C", 19_600_000, 20)]
    split = [e("S", "A", 20_000_000, 0), e("A", "B", 9_000_000, 1), e("B", "C", 8_900_000, 2)]
    assert find_layering(slow, RULES) == []
    assert find_layering(split, RULES) == []


def test_fan_in_out_collector():
    ins = [e(f"P{i}", "MULE", 400_000 + i * 10_000, i * 0.5) for i in range(7)]
    out = [e("MULE", "EXIT", 0.9 * sum(x.amount for x in ins), 6)]
    found = find_fan_in_out([*ins, *out], RULES)
    assert len(found) == 1
    s = found[0]
    assert s.kind == FAN
    assert s.facts["collector"] == "MULE"
    assert s.facts["senders"] == 7
    assert s.facts["recipients"] == 1
    assert 89 < s.facts["out_pct"] < 91


def test_fan_in_without_cash_out_is_not_a_mule():
    # A shop: many customers pay in, nothing leaves.
    ins = [e(f"C{i}", "SHOP", 500_000, i) for i in range(10)]
    # Paid out to many different people — payroll, not a mule exit.
    outs = [e("SHOP", f"EMP{i}", 450_000, 12) for i in range(10)]
    assert find_fan_in_out(ins, RULES) == []
    assert find_fan_in_out([*ins, *outs], RULES) == []


def test_detect_drops_layering_inside_cycle_and_sorts():
    cyc = [
        e("A", "B", 9_000_000, 0),
        e("B", "C", 8_900_000, 1),
        e("C", "D", 8_800_000, 2),
        e("D", "A", 8_700_000, 3),
    ]
    found = detect(cyc, RULES)
    assert [s.kind for s in found] == [CYCLE]


def test_random_benign_traffic_is_quiet():
    rng = random.Random(7)
    accounts = [f"ACC{i}" for i in range(80)]
    edges = []
    for _ in range(3000):
        a, b = rng.sample(accounts, 2)
        edges.append(e(a, b, round(10 ** rng.gauss(4.6, 0.55), -2), rng.uniform(0, 24)))
    assert detect(edges, RULES) == []


def test_two_hop_return_is_not_round_tripping():
    # Loan out and back: common and legitimate, not flagged on its own.
    assert find_cycles([e("A", "B", 9_000_000, 0), e("B", "A", 8_950_000, 5)], RULES) == []


def test_mule_with_other_small_payments_is_still_found():
    ins = [e(f"P{i}", "MULE", 300_000, i * 0.4) for i in range(8)]
    noise = [e("MULE", f"SHOP{i}", 5_000, 1 + i * 0.3) for i in range(6)]
    cash_out = [e("MULE", "EXCH", 2_150_000, 5)]
    found = find_fan_in_out([*ins, *noise, *cash_out], RULES)
    assert len(found) == 1
    assert found[0].accounts[-1] == "EXCH"
    assert found[0].facts["recipients"] == 1


def test_one_big_payment_in_is_not_a_mule():
    ins = [e(f"P{i}", "ACC", 50_000, i * 0.2) for i in range(6)]
    big = [e("RICH", "ACC", 1_500_000, 1)]
    out = [e("ACC", "EXIT", 1_700_000, 2)]
    assert find_fan_in_out([*ins, *big, *out], RULES) == []


def _split_ring():
    ring = [
        ("A", "B", 9_000_000, 0.70),
        ("B", "C", 8_900_000, 0.45),
        ("C", "D", 8_800_000, 0.25),
        ("D", "A", 8_700_000, 0.60),
    ]
    return [
        e(a, b, amount * share, i * 2 + late)
        for i, (a, b, amount, first) in enumerate(ring)
        for share, late in ((first, 0), (1 - first, 0.1))
    ]


def test_ring_with_every_hop_split_in_two_is_found():
    edges = _split_ring()
    assert find_cycles(edges, RULES) == []  # hop by hop, nothing forwards 90-100%
    found = detect(edges, RULES)
    assert [s.kind for s in found] == [CYCLE]
    assert {x.id for x in found[0].edges} == {x.id for x in edges}  # real payments, not joined ones
    assert found[0].facts["split_hops"] == 4
    assert found[0].accounts == ["A", "B", "C", "D"]


def test_unrelated_small_payment_is_not_joined():
    edges = [e("A", "B", 5_000_000, 0), e("A", "B", 20_000, 0.2), e("A", "B", 5_000_000, 9)]
    assert len(join_splits(edges, RULES)) == 3


def test_a_plain_ring_keeps_its_fingerprint():
    ring = [e("A", "B", 9_000_000, 0), e("B", "C", 8_900_000, 2), e("C", "A", 8_800_000, 5)]
    assert [s.fingerprint for s in detect(ring, RULES)] == [find_cycles(ring, RULES)[0].fingerprint]
