# SahiGati (सही गति, "the right speed")

SahiGati finds the places on rural highways where the legal speed is not the safe speed. It ranks them by lives saved per rupee and writes the work order an engineer can issue. It needs only open maps: no crash records, no survey vehicle, no sensors.

- All 15,482 km of Odisha's National Highways, State Highways and Major District Roads, scored in under a minute on a laptop.
- 14,870 places found, each with a safe speed, a reason, a drawn plan and a costed work order with IRC clause numbers.
- Tested on 8,388 deadly crashes in Karnataka. Flagged places are 1.85 times deadlier than the rest of the same road (95% range 1.80 to 1.89).

**See it in ten seconds:** open `app/index.html` in any browser. No install, no internet.

![A village street on NH516A, Ganjam: drivers arrive at 70, the safe speed is 40](docs/site.png)

## 1. Theme and problem

**Theme 1: Safer speeds on rural roads and highways.**

A driver at a legal 70 km/h meets a village, a side road or a tight bend that is safe at only 20 to 50 km/h, and there may be no sign to say so. In 2024, 6,142 people died on Odisha's roads, 4,426 of them (72%) in rural areas. The official black-spot rule waits for several deaths or serious crashes before it acts. In our test data, 65% of deadly crashes happened where the previous three years showed no fatal or serious crash.

**Road users:** people who walk, cycle, ride two-wheelers or wait for a bus in roadside villages, and the drivers who meet them.
**Place:** rural National Highways, State Highways and Major District Roads. The pilot district is Ganjam, which had 392 road deaths in 2024.

## 2. Solution overview

| | What SahiGati does | What the user gets |
|---|---|---|
| 1 | Works out the safe speed every 10 m from Indian road codes | A speed for every bend, junction, village, school, bus stop and level crossing |
| 2 | Compares it with the speed drivers arrive with | A list of "speed surprises" |
| 3 | Ranks them by deaths prevented per rupee | A plan for any budget, from ₹5 lakh upward |
| 4 | Writes the work order | Signs, rumble strips and speed breakers with quantity, position, IRC clause and cost |
| 5 | Warns drivers from the same list | English, Hindi and Odia warnings in the driving view |

The user is the road owner: the Public Works Department, NHAI, or the District Road Safety Committee.

## 3. How it works

```
open map + building positions
        |
        v
 10 m points on every road --> safe speed (IRC:73, IRC:99) --+
        |                                                    |--> speed gap --> sites
        +--> speed on arrival (legal limit, slowed by bends)-+                  |
                                                                               v
 Karnataka crash test --> how much deadlier each feature is --> expected deaths, rank
                                                                               |
 IRC:67, IRC:99, schedule of rates ------------------------------> costed work order
```

**Safe speed.** Bends: IRC:73 gives the smallest radius for a speed, `R = V² / 127(e + f)`. We measure R from the map and solve for V, with e = 0.07 and f = 0.15. Side roads: 50 km/h. Villages and bus stops: 40. Schools and level crossings: 30 (IRC:99-2018, cl. 4.4.2 to 4.4.5).

**Speed on arrival.** The legal limit for cars: 70 km/h, or 100 on divided highways. A bend lowers it, and the driver speeds up again after the bend. This is an assumption, not a measured speed.

**A bend is flagged** when the arrival speed is more than 15 km/h above its safe speed. That is the point where IRC:67-2012, cl. 15.4, requires a curve sign, so the list doubles as a compliance check.

**A village street is flagged** where at least 6 houses per 100 m face the road for 150 m or more. Houses come from satellite building footprints, so unmapped villages are found too.

**Rank.** Expected deaths = base rate for the road class × multipliers measured in Karnataka, scaled so that the state totals equal Odisha's official 2024 deaths. Lives saved = expected deaths × half of the effect published by the World Bank for that treatment.

The whole risk model is eight multipliers and a base rate. You can read it in `sahigati/model.json`.

| Folder | What is in it |
|---|---|
| `app/` | The viewer: map, budget planner, driving view, proof. Plain HTML and JavaScript |
| `sahigati/` | The engine. `geometry.py` bends, `sites.py` places, `treatments.py` codes and costs, `model.py` risk |
| `data/ganjam.npz` | Sample data: the pilot district |
| `validation/` | The crash test, its data (no coordinates) and its results |
| `results/odisha_sites.csv` | All 14,870 places |
| `tools/`, `tests/` | Rebuild scripts, 24 unit tests |

## 4. Setup and run

You need Python 3.11 or newer. The viewer needs only a browser.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # Linux or macOS
pip install -r requirements.txt

python run.py                     # score Ganjam: 1,055 km in about 2 seconds
python -m pytest -q tests         # 24 tests, about 3 seconds
python validation/test_karnataka.py   # repeat the crash test, about 30 seconds
```

`run.py` writes `output/sites.csv` (every place, ranked) and `output/work_orders.txt` (the first ten in full).

Open `app/index.html` for the viewer. For live GPS on a phone, put the `app` folder on any web host with https. We tested GPS mode with a simulated drive through Badaputi in both directions; it warned 110 to 120 m ahead. We have not tried it in a moving vehicle.

`run.py` lists 1,118 places for Ganjam and the app shows 1,127. The app comes from the run for the whole state, which also sees roads that cross the district border.

**Another state.** `tools/prepare_downloads.py` lists the files to download. Then run `tools/build_odisha.py`, `tools/extract_basemap.py` and `tools/export_app.py`. For a new state, change its name, map box and official death counts in `tools/` and `sahigati/engine.py`. Rebuilding Odisha from the raw files took 6 minutes on a laptop with 16 GB of memory, and gave the same list of places. It also needs `requirements-rebuild.txt`.

## 5. Data or components

| Data | Source | Licence |
|---|---|---|
| Roads, junctions, places | OpenStreetMap, via Geofabrik, 25 Dec 2026 | ODbL 1.0 |
| 6.1 million buildings near Odisha's highways | Google Open Buildings v3 | CC BY 4.0 |
| State and district outlines | geoBoundaries, DataMeet | CC BY 2.5 IN, ODbL |
| Karnataka crash reports, 2016-2023 | Karnataka State Police, KSP Datathon 2024 | Not passed on. We ship only counts per 100 m, with road and district numbers shuffled |
| Deaths by road class | MoRTH, Road Accidents in India 2024 | Government publication |
| Rates | Madhya Pradesh schedule of rates, Vol. III, 2021 | Government publication |

No trained network and no paid service is used. There is no hardware. Full credits, codes and evidence are in [CREDITS.md](CREDITS.md). Code is MIT, map-derived data is ODbL ([LICENSE](LICENSE)).

## 6. Results, and where it fails

**Conditions.** Karnataka, 38,709 km of rural highway in 30 districts, police reports from 2016 to 2023. The map scores were made without looking at any crash.

**Test 1: same road.** Each deadly crash is compared only with road within 3 km on the same highway, so through traffic and policing are about the same on both sides. For the placebo, every crash is moved 500 m or 1 km along the road.

| Place | Deadly crashes | Times deadlier | 95% range | Placebo |
|---|---:|---:|---|---:|
| **Any flagged place** (26% of road, 41% of deadly crashes) | 3,412 | **1.85** | 1.80 to 1.89 | 0.97 |
| Side-road junction | 1,874 | 2.74 | 2.63 to 2.84 | 0.93 |
| Village street | 1,694 | 1.54 | 1.49 to 1.60 | 0.97 |
| Bend that needs a sign | 446 | 1.53 | 1.39 to 1.65 | 0.99 |

**Test 2: rain, and people on foot.**

| Deadly crashes where | At flagged places | Times deadlier | 95% range |
|---|---:|---:|---|
| Sky clear, road dry | 2,088 of 5,072 | 1.83 | 1.77 to 1.89 |
| Rain or wet road | 149 of 367 | 1.74 | 1.55 to 1.97 |
| Someone walking or cycling was hit | 804 of 1,690 | 1.92 | 1.82 to 2.01 |
| Vehicle skidded, overturned or left the road (bends only) | 122 of 1,523 | 1.94 | 1.64 to 2.25 |

**Test 3: unseen districts.** Ten rounds. In each, three districts are hidden from the model and then ranked. Share of the 3,155 deadly crashes of 2022-23 found in the riskiest part of the road:

| Ranked by | Top 5% of road | Top 10% | Top 20% |
|---|---:|---:|---:|
| Road class only | 12% | 31% | 49% |
| Crash records 2019-21 | 23% | 33% | 41% |
| **SahiGati, map only** | **23%** | **34%** | **52%** |
| SahiGati + crash records | 28% | 39% | 56% |

A black-spot rule (5 fatal or serious crashes in 500 m in 3 years) picks 0.1% of the road and catches 2% of later deadly crashes.

**Test 4: Odisha.** Only the state totals are fixed. For Ganjam the model expects 115 rural deaths a year on National Highways and 92 on State Highways. The official 2024 count, times the state's rural share, gives 123 and 79.

**Speed.** Odisha takes 15 to 30 seconds to score, depending on what else the laptop is doing. Ganjam takes about 2.

**Where it fails**

- **It cannot see signs or real speeds.** A place may already be treated. Every site needs a field check before money is spent; the app has buttons for that.
- **Night is not tested.** The crash file has no time of day.
- **Within one road class, crash records still win at the very top.** On the worst 5% of National Highways, past crashes find 20% of later deadly crashes and the map finds 14%. Using both finds 25%.
- **Schools and level crossings are listed but not scored.** Their extra risk was not proven (school 1.18, range 0.90 to 1.54).
- **Crash locations are incomplete.** About half of the 2019-23 reports carry one, so some "clean" stretches had crashes we cannot see. Officers may also pin a crash to the nearest landmark, which would flatter junctions.
- **Map lines are drawn by hand.** With 3 m of drawing error, a true 60 m bend reads as 37 to 68 m, so its safe speed of 41 km/h can come out between 32 and 44. The police wrote "sharp curve" at 231 places; the map sees a bend at 49% of them.
- **Some flagged places are not highways in the usual sense**, such as a slip road drawn as the main road. The field check removes them.
- **Tested in Karnataka, used in Odisha.** Odisha does not publish crash locations, so the ranking inside Odisha is untested beyond the Ganjam totals.
- **Costs use 2021 Madhya Pradesh rates** plus 30% for price rise and 18% GST. Replace them with the current Odisha schedule before tendering.
- **Treatment effects are borrowed.** They come from the World Bank guide, not from our own trial. Its 40% for village gates covers deaths and serious injuries, and those gates also narrow the road, which ours do not. Its 20 to 30% for rumble strips and up to 25% for curve signs cover crashes, not deaths. That is why we count half.
- **Nothing has been built yet.** Lives saved are estimates until a pilot measures them.

## 7. Demo and pitch links

- Demo video (under 2 minutes): [demo/SahiGati_demo.mp4](demo/SahiGati_demo.mp4).
- Pitch deck (10 slides): [demo/SahiGati_pitch_deck.pdf](demo/SahiGati_pitch_deck.pdf).

After the opening photos, everything in the video is the app in this folder, recorded on the shipped data. The narrator is a computer voice.

## 8. Team

| Name | Responsible for |
|---|---|
| Harshit Bisht | Team leader. Safe-speed method, risk model, crash test and pitch |
| Hariom Singh Chauhan | Map app, budget planner, driver warnings and live demo |
| Ajay Dhakar | Road codes, work orders, costs, maps and Ganjam pilot plan |

An AI assistant wrote most of the code and drafts on the team's instructions. Each member is responsible for the area above. Details are in [CREDITS.md](CREDITS.md).
