# Valorant Map Feature

Reads GRID match files, finds Operator angle holds and other repeated behaviour, and highlights the spots on a callout map. It is separate from the main match-prep app and can be attached to any version of it.

## Run it

Python 3.11 or newer; run from this folder.

```text
python -m valorant_map_feature
```

Open http://127.0.0.1:8020. Until GRID files are added, the page shows clearly marked synthetic sample data.

## Add GRID data

Put GRID event files (`events_<seriesId>_grid.jsonl`, optionally `.gz` or `.zst`) in `grid_data/`, or point to another folder. Put VALORANT ability supplements named `<seriesId>.jsonl` (optionally `.gz` or `.zst`) anywhere under that same folder, such as `grid_data/val-ability-supplements/`:

```text
python -m valorant_map_feature --data D:\grid
```

`GRID_DATA_DIR` works too. New files are picked up on the next request. Every file in the folder is read once per server start, so begin with a few matches: a single uncompressed match can approach 1 GB. On Python 3.11 to 3.13, `.zst` files need `pip install zstandard`. Check your GRID licence before sharing or committing the files; `.gitignore` excludes them.
Ability supplements are capped at 500,000 records per file; the skipped-record count is shown in the page’s data summary.

## How it works

1. `grid_source.py` streams the events, drops rolled-back rounds, and converts recorded positions to map-image coordinates. Supplement records are matched to their `player-used-ability` event by ID and timestamp; only high-quality interpolated position/aim samples are used.
2. Operator shots use the shooter position and the direction toward the target. An Operator death alone never creates a point.
3. If Operator ownership is available from the round inventory or item events, stationary samples are considered only while the player has the Operator. If ownership is otherwise unknown, a later Operator shot can support the inference that the player had it earlier in that round.
4. A stationary angle requires at least two valid samples more than 3 seconds apart, with no sample gap over 10 seconds, no more than 1 metre of movement, and no more than 20 degrees of aim change. Supplement samples are sparse ability-cast snapshots, so this is an inference—not continuous movement tracking.
5. `analysis.py` merges Operator evidence within 1.5 metres when aim directions are within 20 degrees, then places the marker at the per-round-balanced centre. Each annotation includes an aim cone when direction is known.
6. The **reader AI** receives those patterns and picks the ones that matter for the chosen context.
7. The **narrator AI** describes them in words and numbers. Text with a number that is not in the data is rejected.
8. `web/map-overlay.js` draws the map, callouts, pins and aim cones.

An AI never sets a pin position. Without AI settings, or if an AI reply is rejected, the calculated results are shown.

| Context | What is highlighted |
| --- | --- |
| `operator_hold` | Operator shot positions and qualifying stationary holds; points from other weapons are excluded |
| `rotation` | A player seen at one site and later at another; the dashed line joins the two sightings, not the route walked |
| `site_defense` | Repeated defender positions in the first 30 seconds of the live round |

GRID events have no "holding an angle" event and positions are only recorded at events. Without the matching ability supplement, the app can show Operator firing positions but cannot infer a stationary hold; it displays a warning. A missing target position can also leave a shot point without a direction cone.

## AI settings

Uses the same OpenAI-compatible variables as the main app: `MATCHPREP_AI_ENDPOINT`, `MATCHPREP_AI_MODEL`, `MATCHPREP_AI_API_KEY`. To give each role its own model, set `MATCHPREP_READER_AI_*` or `MATCHPREP_NARRATOR_AI_*` with the same three endings.

## Attach it to the main app

```python
from valorant_map_feature import MapService, client_from_environment, pin_from_coordinates

service = MapService("grid_data", reader=client_from_environment("reader"), narrator=client_from_environment("narrator"))
result = service.analyze("ascent", "operator_hold", use_ai=True)

# Coordinates that another AI already produced, in GRID units:
pin = pin_from_coordinates("ascent", 6153.6, -6626.2, label="Repeated Operator hold")
```

Serve `valorant_map_feature/web/` and give `result` to the component:

```html
<script type="module" src="map-overlay.js"></script>
<valorant-map-overlay id="map"></valorant-map-overlay>
<script type="module">
  document.querySelector("#map").data = result;
</script>
```

`result.imageUrl` is relative to the page. The HTTP equivalents are `GET /api/maps`, `GET /api/analysis?map=&context=&player=&side=&ai=1` and `POST /api/pin`.

## Maps

Abyss, Ascent, Bind, Breeze, Corrode, Fracture, Haven, Icebox, Lotus, Pearl, Split, Summit and Sunset. After Riot adds or reworks a map, run `python scripts/update_maps.py`. Team Deathmatch and Skirmish maps have no published coordinate conversion, so they are not included.

A finding is named after the nearest callout point. Some of these points are loosely placed in the source data, most visibly on Pearl, Sunset and Breeze, so the name can be a neighbouring area there. The pin itself does not depend on callouts.

Map images, callouts and conversions come from [valorant-api.com](https://valorant-api.com), an unofficial source. The map artwork belongs to Riot Games.

## Test

```text
python -m unittest discover -s tests -v
```
