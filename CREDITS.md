# Credits and sources

Everything SahiGati uses that we did not make ourselves.

## Data

| What | Used for | Source | Licence |
|---|---|---|---|
| Roads, junctions, villages, bus stops, schools, level crossings, rivers | The whole engine and the map | © OpenStreetMap contributors, [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright). Files `eastern-zone` and `southern-zone`, 25 Dec 2026, from [Geofabrik](https://download.geofabrik.de/asia/india.html) | ODbL 1.0 |
| Building positions | Houses facing the road, rural or urban | [Google Open Buildings v3](https://sites.research.google/gr/open-buildings/), tiles 3a1, 3a3, 3bb, 3bd | CC BY 4.0 or ODbL 1.0 |
| State outline (ADM1) | Clipping to the state | [geoBoundaries](https://www.geoboundaries.org/), from DataMeet | CC BY 2.5 IN |
| District outlines (ADM2) | District lists and test groups | [geoBoundaries](https://www.geoboundaries.org/) | ODbL 1.0 |
| Karnataka accident reports 2016-2023 | Testing the method against real crashes | Karnataka State Police, shared for the KSP Datathon 2024. We used the copy in [this GPL-3.0 repository](https://github.com/bhavitha-jayaprakash/Geospatial-Machine-Learning-Model-for-Karnataka-Road-Accident-Severity-2016-2023) | We do not pass on any record. `validation/data` holds only crash counts per 100 m of road, with road and district numbers shuffled and no coordinates, dates or names |
| Deaths by road class, state and area type | Scaling the model to Odisha | [Road Accidents in India 2024](http://morth.gov.in/backend/documents/uploaded/1781177676_V1gUW8tJWT.pdf), Ministry of Road Transport and Highways, Annexures 10, 15, 19, 21, 22, 23 and 39 | Government publication |
| Cost rates | Work orders | [Integrated Standard Schedule of Rates, Vol. III](https://mpudc.co.in/sor/vol_iiiroadbridge_worksr.pdf), Government of Madhya Pradesh, 2 Aug 2021 | Government publication |

## Rules and evidence

| Source | What we took from it |
|---|---|
| IRC:73, geometric design standards for rural highways | The bend formula, run in reverse |
| [IRC:67-2012](https://law.resource.org/pub/in/bis/irc/irc.gov.in.067.2012.pdf), road signs | Sign sizes and distances (Table 15.1), chevron spacing (Table 15.3), the 15 km/h rule for bends (cl. 15.4) |
| [IRC:99-2018](https://law.resource.org/pub/in/bis/irc/irc.gov.in.099.2018.pdf), traffic calming | Safe speeds and treatments for junctions, villages, schools and level crossings (cl. 4.2 to 4.4.7), rumble strips in the form of 5 mm transverse bar markings (Fig. 3.14), speed breaker size (Table 3.1) |
| Speed limits, S.O. 1522(E), 6 April 2018, MoRTH | 70 km/h, or 100 km/h on divided four-lane roads |
| [Guide for Road Safety Interventions: Evidence of What Works and What Does Not Work](https://documents1.worldbank.org/curated/en/206691614060311799/pdf/Guide-for-Road-Safety-Interventions-Evidence-of-What-Works-and-What-Does-Not-Work.pdf), World Bank GRSF, 2021 | Effect of village gates (p. 31), rumble strips, curve signs and chevrons (p. 24) |
| [Traffic calming, LTN 1/07](https://ilmington-pc.gov.uk/wp-content/uploads/2026/02/pp83-85-of-ltn-1-07_Traffic-calming-guidance.pdf), UK Department for Transport, para 7.4.2 | Village gates fade without further measures inside the village |
| Speed management: a road safety manual, WHO and partners, 2023 | Safe speeds by type of conflict |

## Software

Python 3.12, NumPy, SciPy, Shapely, pyproj, pandas, PyArrow, pyosmium and pytest. The app uses no library: it is one HTML file, one style sheet and one script.

## Photos in the video and deck

| Photo | Author | Licence |
|---|---|---|
| [NH 53, police station area, Kamakhyanagar, Odisha, 2018 (7084)](https://commons.wikimedia.org/wiki/File:National_Highway_53_-_Police_Station_Area_-_Kamakhyanagar_-_Dhenkanal_2018-01-23_7084.JPG), in the video and on the deck cover | Biswarup Ganguly | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [NH 53, police station area, Kamakhyanagar, Odisha, 2018 (7088)](https://commons.wikimedia.org/wiki/File:National_Highway_53_-_Police_Station_Area_-_Kamakhyanagar_-_Dhenkanal_2018-01-23_7088.JPG), in the video | Biswarup Ganguly | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [NH 53, Kamakhyanagar, Odisha, 2018 (7081)](https://commons.wikimedia.org/wiki/File:National_Highway_53_-_Kamakhyanagar_-_Dhenkanal_2018-01-23_7081.JPG), in the video | Biswarup Ganguly | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |

The photos are cropped, and text is laid over them. They show the kind of road we mean. We did not check that stretch in the field.

## Voice in the video

The narrator is [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), an open text-to-speech model by hexgrad (Apache 2.0), run on our own computer with [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT). No real person's voice was copied for this project. The video was put together with FFmpeg and Playwright.

## AI assistance

Claude, an AI assistant by Anthropic, wrote most of the code, ran the analysis, and drafted the documents, the deck and the video on the team's instructions. The team is responsible for every claim. The risk model itself is a small regression that fits on one page (`sahigati/model.json`), not a black box.
