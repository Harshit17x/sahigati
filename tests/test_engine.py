"""Checks that need no download. Run:  python -m pytest -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sahigati import geometry as g  # noqa: E402
from sahigati import model as md  # noqa: E402
from sahigati import segments as sg  # noqa: E402
from sahigati import sites as st  # noqa: E402
from sahigati import speeds as sp  # noqa: E402
from sahigati import treatments as tr  # noqa: E402
from sahigati.context import runs  # noqa: E402
from sahigati.network import Road, split_at_u_turns, without_ramps  # noqa: E402


def road_with_bend(radius, turn_deg=60, straight=1500.0):
    """Straight, then an arc of known radius, then straight again."""
    t = np.radians(np.linspace(0, turn_deg, 60))
    arc = np.column_stack([straight + radius * np.sin(t), radius * (1 - np.cos(t))])
    h = t[-1]
    end = arc[-1] + straight * np.array([np.cos(h), np.sin(h)])
    return g.resample(np.vstack([[0.0, 0.0], arc, end]))


def test_irc73_both_ways():
    # IRC:73 minimum radius: 360 m for 100 km/h and about 230 m for 80 km/h
    assert g.radius_for_speed(100) == pytest.approx(358, abs=3)
    assert g.radius_for_speed(80) == pytest.approx(229, abs=2)
    assert g.speed_for_radius(g.radius_for_speed(65)) == pytest.approx(65)


@pytest.mark.parametrize("radius", [40, 60, 100, 150, 230])
def test_safe_speed_is_recovered_from_points(radius):
    c = g.find_curves(road_with_bend(radius))
    assert len(c) == 1
    assert c[0].v_safe == pytest.approx(float(g.speed_for_radius(radius)), abs=3.0)  # km/h
    assert c[0].turn == "left"


def test_hairpin_is_not_smoothed_away():
    c = min(g.find_curves(road_with_bend(18, turn_deg=170, straight=600)), key=lambda c: c.radius)
    assert c.radius == pytest.approx(18, rel=0.2)
    assert c.v_safe < 26


def test_straight_road_has_no_bend():
    assert g.find_curves(g.resample([[0, 0], [3000, 0]])) == []


def test_end_of_a_divided_highway_is_not_a_hairpin():
    up = np.array([[0.0, 0.0], [1500, 0], [1800, 6]])
    down = np.array([[1800.0, 6], [1500, 12], [0, 12]])
    joined = g.resample(np.vstack([up, down[1:]]))
    assert min(c.radius for c in g.find_curves(joined)) < 20          # the trap
    parts = split_at_u_turns(joined)
    assert len(parts) == 2 and all(g.find_curves(q) == [] for q in parts)
    hairpin = road_with_bend(18, turn_deg=170, straight=600)
    assert len(split_at_u_turns(hairpin)) == 1                        # a real hairpin is kept


def test_ramps_loops_and_service_roads_are_left_out():
    x = np.arange(0, 6000, 10.0)
    line = lambda y, x=x: np.column_stack([x, np.full(len(x), float(y))])
    main = [Road("NH", "NH16", True, line(0)), Road("NH", "NH16", True, line(20)[::-1])]
    ramp = Road("NH", "NH16", True, np.column_stack([np.arange(0, 400, 10.0), np.arange(0, 400, 10.0) + 60]))
    service = Road("MDR", "", False, line(45))
    other = Road("MDR", "", False, line(900))
    assert without_ramps(main + [ramp, service, other]) == main + [other]


@pytest.mark.parametrize("arms, lines, divided, expected", [
    ([1], [0], False, 1), ([2], [0], False, 2),        # T and crossroads on a single road
    ([2, 1], [0, 1], True, 1), ([2, 2], [0, 1], True, 2),  # the same two at a gap in the median
    ([1, 1], [0, 1], True, 2)])                        # one side road on each side, median closed
def test_side_roads_are_counted_once(arms, lines, divided, expected):
    xy = np.array([[0.0, 0.0], [0.0, 18.0]])[: len(arms)]
    assert st.side_roads(xy, np.array(arms), np.array(lines), divided) == expected


def test_long_villages_get_strips_inside_not_only_at_the_gates():
    what = lambda length: [l["item"] for l in tr.village(70, 2, 1, length, 0, 0)]
    assert not any("inside" in w for w in what(300)) and any("inside" in w for w in what(900))

def test_noise_of_two_metres_is_not_a_sharp_bend():
    x = np.arange(0, 3000, 40.0)
    y = np.random.default_rng(3).normal(0, 1.0, len(x))
    assert all(c.v_safe > 55 for c in g.find_curves(g.resample(np.column_stack([x, y]))))


def test_driver_arrives_fast_after_a_straight_but_slow_after_a_bend():
    v = np.full(400, 200.0)
    v[200:210] = 40.0          # first bend after 2 km of straight road
    v[214:220] = 40.0          # second bend 40 m later
    into = sp.approach_profile(v, 70.0, 10.0)
    assert into[200] == pytest.approx(70.0)
    assert into[214] < 50.0
    assert into[399] == pytest.approx(70.0)


def test_sign_sizes_follow_irc67_table_15_1():
    assert [tr.band(v)[1] for v in (50, 60, 70, 100)] == [600, 750, 900, 1200]
    assert tr.chevron_spacing(100)[0] == 20 and tr.chevron_spacing(180)[0] == 30


def test_every_order_line_has_a_code_and_a_cost():
    orders = tr.junction(70, 2, 1, 1) + tr.village(70, 2, 1, 800, 2, 1) + tr.bend(70, 2, 1, 60, 80, 41) + tr.stop(100, 1, 2, True) + tr.rail(70, 2, 1)
    assert all(l["code"].startswith("IRC:") and l["amount"] > 0 and l["qty"] > 0 for l in orders)


def test_runs_joins_short_gaps_only():
    m = np.array([1, 1, 0, 1, 0, 0, 0, 1], bool)
    assert runs(m, 1) == [(0, 3), (7, 7)]


def test_matched_model_recovers_a_known_multiplier():
    rng = np.random.default_rng(0)
    n = 60000
    st, x = np.arange(n) // 60, (rng.random((n, 1)) < 0.2).astype(float)
    traffic = np.exp(rng.normal(0, 1, st.max() + 1))[st]      # differs between roads, unknown to the model
    y = rng.poisson(0.05 * traffic * np.where(x[:, 0] > 0, 2.5, 1.0)).astype(float)
    b, se = md.fit_matched(y, x, np.ones(n), st, st % 20)
    assert np.exp(b[0]) == pytest.approx(2.5, rel=0.12)


def test_window_does_not_leak_between_roads():
    assert sg.window(np.array([0, 0, 5, 0, 0]), np.array([1, 1, 1, 2, 2])).tolist() == [5, 5, 5, 0, 0]


def test_saved_results_match_the_saved_model():
    m = md.load()
    r = json.loads((ROOT / "validation" / "results" / "ranking.json").read_text(encoding="utf-8"))
    assert m["fatal_crashes"] == r["fatal_all"]
    assert all(m["local"][n]["lo"] > 1.0 for n in md.LOCAL)     # every scored factor is proven above 1
    assert all(m["unproven"][n]["lo"] < 1.0 for n in md.UNPROVEN)
