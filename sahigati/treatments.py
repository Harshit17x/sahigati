"""What to build, how much of it, which code clause asks for it, and the cost.

Every line of a work order comes from this file, so an engineer can change a
rate or a rule here and every site is re-costed.

Codes    IRC:67-2012  road signs
         IRC:99-2018  traffic calming (legal text hosted on law.resource.org)
Rates    Government of Madhya Pradesh, Integrated Standard Schedule of Rates,
         Vol. III Road/Bridge Works, in force from 2 August 2021. These are not
         Odisha rates. Replace RATES with the current Odisha schedule before
         tendering.
Effects  World Bank GRSF, Guide for Road Safety Interventions (2021).
"""
from __future__ import annotations

# rupees, 2021
RATES = {
    "triangle_900": 3954.0,      # item 8.4 i, warning sign, 90 cm triangle
    "circle_600": 3523.0,        # item 8.4 iii, speed limit sign, 60 cm
    "octagon_900": 6028.0,       # item 8.4 vii, STOP sign
    "chevron": 4791.0,           # item 8.4 iv, 80 x 60 cm
    "plate": 3439.0,             # item 8.4 v, 60 x 45 cm
    "board_sqm": 9237.0,         # item 8.5, place board, Type XI sheeting, per sq m
    "paint_sqm": 614.0,          # item 8.13, thermoplastic, 2.5 mm
    "stud": 415.0,               # item 8.14, reflective road stud
    "delineator": 784.0,         # item 8.15
    "asphalt_cum": 7945.0,       # item 5.7 iv, bituminous concrete
}
PRICE_RISE = 1.30   # assumption: about 5% a year from 2021 to 2026
GST = 1.18          # works contracts, paid on top of the 2021 rates
UPLIFT = PRICE_RISE * GST

# speed band -> sign size, siting distance (IRC:67 Table 15.1), rumble sets (IRC:99 Fig. 3.14)
BANDS = (
    (50, 600, "45 m", 1, "50 m"),
    (65, 750, "45-110 m", 2, "50 and 80 m"),
    (80, 900, "110-180 m", 3, "50, 80 and 120 m"),
    (999, 1200, "180-245 m", 4, "50, 80, 120 and 180 m"),
)

# published cut: deaths and serious injuries for gates, crashes for strips, injury crashes for curve signs.
# We apply it to deaths and plan with half of it.
EFFECT = {
    "village": (0.40, "gateway treatment, about 40% (World Bank 2021, p. 31)"),
    "junction": (0.25, "rumble strips across the road, 20-30% (World Bank 2021, p. 24)"),
    "stop": (0.25, "rumble strips across the road, 20-30% (World Bank 2021, p. 24)"),
    "bend": (0.25, "chevrons, curve signs and lines, up to 25% (World Bank 2021, p. 24)"),
}
CAUTION = 0.5

LANE = 3.5  # m


def band(speed: float) -> tuple:
    return next(b for b in BANDS if speed <= b[0])


def _line(item, qty, unit, where, code, rate):
    return dict(item=item, qty=round(float(qty), 1), unit=unit, where=where, code=code, amount=float(qty) * rate)


def _warning(size):
    return RATES["triangle_900"] * (size / 900.0) ** 2


def _limit(size):
    return RATES["circle_600"] * (size / 600.0) ** 2


def _bars(approaches, lanes, speed, what):
    """One set is six strips, 300 mm wide and 5 mm high (two coats of 2.5 mm).

    IRC:99 calls these transverse bar markings; Fig. 3.15 has a 15 mm version for stricter control.
    """
    _, _, _, sets, at = band(speed)
    area = 6 * 0.3 * LANE * lanes * sets * approaches
    return _line(f"Rumble strips, {sets} set{'s' if sets > 1 else ''} of 6 on each approach", area, "sq m", f"{at} before the {what}",
                 "IRC:99 Fig. 3.14", 2 * RATES["paint_sqm"])


def side_road_arm(n: int) -> list[dict]:
    """Make the side road stop: STOP sign and line, speed breaker and its sign."""
    hump = 2.0 / 3.0 * 4.0 * 0.10 * 5.5  # IRC:99 Table 3.1: 30 km/h, 4.0 m chord, 0.10 m high
    return [
        _line("STOP sign with stop line", n, "no.", "on the side road, at the highway edge", "IRC:67, STOP sign", RATES["octagon_900"] + 1.05 * RATES["paint_sqm"]),
        _line("Speed breaker, 4.0 m wide and 100 mm high, painted", n, "no.", "on the side road, before the highway", "IRC:99 cl. 4.4.2, Table 3.1",
              hump * RATES["asphalt_cum"] + 0.5 * 4.0 * 5.5 * RATES["paint_sqm"]),
        _line("'Speed breaker ahead' sign", n, "no.", "on the side road, 45 m before the breaker", "IRC:67 Table 15.1", _warning(600)),
        _line("Reflective delineators at the mouth", 4 * n, "no.", "both corners of the side road", "IRC:99 cl. 4.4.1", RATES["delineator"]),
    ]


def junction(speed, approaches, lanes, arms) -> list[dict]:
    _, size, at, _, _ = band(speed)
    return [
        _line(f"'Side road ahead' sign, {size} mm", approaches, "no.", f"{at} before the junction", "IRC:67 cl. 15.9; IRC:99 cl. 4.4.2", _warning(size)),
        _line(f"Speed limit 50 sign, {size} mm", approaches, "no.", "between the warning sign and the junction", "IRC:99 cl. 4.4.2", _limit(size)),
        _bars(approaches, lanes, speed, "junction"),
    ] + side_road_arm(arms)


def village(speed, approaches, lanes, length, arms, crossings) -> list[dict]:
    _, size, at, _, _ = band(speed)
    repeats = max(int(length // 250) - 1, 0) * approaches
    out = [
        _line("Village gate board with name and length, 1.2 x 0.6 m", approaches, "no.", "where the houses begin", "IRC:99 cl. 4.4.4", 0.72 * RATES["board_sqm"]),
        _line(f"Speed limit 40 sign, {size} mm", approaches, "no.", "on the village gate", "IRC:99 cl. 4.4.4", _limit(size)),
        _line(f"'Built-up area' sign, {size} mm", approaches, "no.", f"{at} before the gate", "IRC:67 Table 15.1", _warning(size)),
        _bars(approaches, lanes, speed, "gate"),
    ]
    if repeats:  # a gate on its own stops working after about 250 m, so the message is repeated on the road itself
        out.append(_line("Repeat speed limit 40 signs, 600 mm", repeats, "no.", "every 250 m through the village", "IRC:99 cl. 4.4.4", _limit(600)))
        out.append(_line("Rumble strips inside the village, 1 set of 6", 6 * 0.3 * LANE * lanes * repeats, "sq m", "beside each repeat sign, full width", "IRC:99 cl. 4.2", 2 * RATES["paint_sqm"]))
    if crossings:
        width = LANE * lanes * (approaches if approaches == 2 else 1)
        out.append(_line("Raised pedestrian crossing, 100 mm, with zebra and two signs", crossings, "no.", "at the bus stop or school", "IRC:99 cl. 4.4.4",
                         (3.0 + 1.7) * 0.10 * width * RATES["asphalt_cum"] + 1.5 * width * RATES["paint_sqm"] + 2 * _warning(600)))
    return out + (side_road_arm(arms) if arms else [])


def stop(speed, approaches, lanes, school: bool) -> list[dict]:
    _, size, at, _, _ = band(speed)
    limit, what, code = (30, "School ahead", "IRC:99 cl. 4.4.4") if school else (40, "Pedestrian crossing", "IRC:99 cl. 4.4.4")
    width = LANE * lanes * (approaches if approaches == 2 else 1)
    return [
        _line(f"'{what}' sign, {size} mm", approaches, "no.", f"{at} before the crossing", "IRC:67 Table 15.1", _warning(size)),
        _line(f"Speed limit {limit} sign, {size} mm", approaches, "no.", "between the warning sign and the crossing", code, _limit(size)),
        _bars(approaches, lanes, speed, "crossing"),
        _line("Raised pedestrian crossing, 100 mm, with zebra", 1, "no.", "at the school gate" if school else "at the bus stop", code,
              (3.0 + 1.7) * 0.10 * width * RATES["asphalt_cum"] + 1.5 * width * RATES["paint_sqm"]),
    ]


CHEVRON_SPACING = ((50, 15, 30), (100, 20, 40), (200, 30, 60), (300, 45, 90), (400, 60, 120), (500, 70, 140), (1e9, 80, 150))


def chevron_spacing(radius: float) -> tuple[int, int]:
    """IRC:67-2012 Table 15.3: spacing on the curve and before it, in metres."""
    return next((on, before) for r, on, before in CHEVRON_SPACING if radius <= r)


def bend(speed, approaches, lanes, radius, length, safe) -> list[dict]:
    _, size, at, _, _ = band(speed)
    on, before = chevron_spacing(radius)
    n = (int(length // on) + 2) * approaches
    advise = int(safe // 5 * 5)
    out = [
        _line(f"Curve sign, {size} mm, with '{advise} km/h' plate", approaches, "no.", f"{at} before the bend", "IRC:67 cl. 15.4", _warning(size) + RATES["plate"]),
        _line("Chevron boards, 800 x 600 mm", n, "no.", f"every {on} m round the bend, first one {before} m before it", "IRC:67 Table 15.3", RATES["chevron"]),
        _line("Edge lines and unbroken centre line", (length + 100.0) * 0.40, "sq m", "through the bend and 50 m each side", "IRC:99 cl. 4.4.7", RATES["paint_sqm"]),
        _line("Reflective road studs", (length + 100.0) / 9.0, "no.", "on the centre line, every 9 m", "IRC:99 cl. 4.4.7", RATES["stud"]),
    ]
    if speed - safe >= 25:
        out.append(_bars(approaches, lanes, speed, "bend"))
    return out


def rail(speed, approaches, lanes) -> list[dict]:
    _, size, at, _, _ = band(speed)
    return [
        _line(f"'Railway crossing ahead' sign, {size} mm", approaches, "no.", f"{at} before the crossing", "IRC:99 cl. 4.4.5", _warning(size)),
        _line(f"Speed limit 30 sign, {size} mm", approaches, "no.", "between the warning sign and the gate", "IRC:99 cl. 4.4.5", _limit(size)),
        _bars(approaches, lanes, speed, "crossing"),
    ]


def total(lines: list[dict]) -> float:
    """Rupees at 2026 prices including GST."""
    return sum(l["amount"] for l in lines) * UPLIFT
