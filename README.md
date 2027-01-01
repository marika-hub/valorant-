# Valorant AI Match Prep

A coach-facing app that compares structured match histories for your team and an upcoming opponent, then offers evidence-backed coaching possibilities for a coach to review.

## Match-data CSV format

Import one CSV per team. Each data row represents one round, and all five agents in that team's composition are repeated on each round row.

| Column | Required | Format |
| --- | --- | --- |
| `team` | Yes | Team whose perspective the round result uses; keep one team per file. |
| `opponent` | Yes | Opposing team for this match. |
| `match_id` | Yes | Stable ID shared by all round rows from one match. |
| `map` | Yes | Map name; it must stay consistent within a match. |
| `round_number` | Yes | Positive whole number, unique within a match. |
| `side` | Yes | `attack` or `defense`, from the team's perspective. |
| `agents` | Yes | Five distinct agent names separated by `|`, for example `Jett|Sova|Omen|Killjoy|Raze`. |
| `round_result` | Yes | `W` if the `team` won the round, otherwise `L`. |
| `event_tags` | Yes (may be blank) | Optional tags separated by semicolons, for example `early-pick;retake`. |

The importer checks headers, missing values, row shape, side/result values, agent count, duplicate rounds, and consistency of each match. Map, team, opponent, and agent names are intentionally not restricted to a fixed roster so the format can survive roster and map-pool changes.

## Run import validation

Requires Python 3.9 or later; the importer uses only the Python standard library. Run these commands from the project directory:

```powershell
py validate_match_csv.py data\cloud9_history.csv
py validate_match_csv.py data\opponent.csv
```

The `data` folder contains small fictional/demo histories for both sides. Valid CSV files in this folder appear as saved-team choices in the browser app; empty or invalid CSVs are omitted. Add authorized, correctly labeled match histories here to make them selectable, or upload a CSV for a one-time comparison.

## Run the browser demo

From the project directory, start the local server:

```powershell
py app.py
```

Open `http://127.0.0.1:8000`, choose the two saved team histories, then click **Analyze match history**. The **Use demo matchup** button selects Cloud9 and Sentinels. You can upload a CSV to override either saved selection. The server binds to localhost by default and has no third-party package dependencies.

The report compares round win rates on shared maps, sides, exact agent compositions, and event tags. The AI receives these comparisons along with per-team summaries and sample-size limitations; it may cite only evidence cards calculated from the selected histories.

## Local GRID scouting (hackathon use only)

The optional GRID panel reads metadata and streams only series containing the two selected teams; it never decompresses the full 160 GB corpus or writes extracted feeds. It compares valid completed-map results by map, exact agent composition, individual agent, patch, event and stage. Event summaries include resolved round/attack/defense/pistol records, opening-kill conversion, kills/deaths and team kills, damage-event counts, plants/defuses/defuse attempts/stops/spike explosions, ultimate orbs, item pickup/drop counts, average starting loadout, and GRID-linked ability use by agent. Ability supplements also supply quality-tagged cast origins summarized into coarse 4×4 map-bounds cells. Additional event signals compare the first recorded ability cast to first damage/kill contact, count timestamped deaths traded within three seconds, show coarse cells for untraded deaths, and cluster repeated ability casts by origin cell, eight-way aim direction and movement class. A separate map viewer aggregates player-position snapshots into 12×12 world-space cells and highlights cells where a player appeared in multiple rounds.

GRID results are local-only and are not sent to Gemini or the Render service. Counts aggregate each selected team’s own history (not only matches between the two selections); damage fields count events, not numeric damage; loadout is not a full economy model; side/pistol rates exclude unresolved rounds; pistol rounds are regulation rounds 1 and 13; and cast cells are not callouts or ability landing sites. The timing signal uses any first GRID ability cast relative to first recorded damage or kill, not only major utility; the trade window requires a timestamped player kill and counts a trade only when the victim’s team kills that same killer within three seconds. Cast fingerprints require at least two quality-checked GRID-linked samples and do not infer landing sites or prove an intentional lineup. These event signals are not site predictions, Operator forecasts, trap placements, round replays, or post-plant setup evaluations; those need more reliable site, inventory, round-start, or ability-source attribution than this implementation currently establishes. Player-position cells reflect sampled snapshots, not exact tracks or proven holds/rotations, and can be partial when GRID feeds lack movement updates. The map viewer loads public map calibration and background images from the linked map-feature repository; if those static assets are unavailable, the local data report remains usable. The GRID dataset stays outside this project and is never copied into `data` or GitHub.

Set `STL_DATA_DIR` to the root of the GRID repository in the same PowerShell window where you start the local app:

```powershell
$env:STL_DATA_DIR = 'C:\hackathon  valorant\stl-hackathon-2026-grid-starter-main\stl-hackathon-2026-grid-starter-main'
py app.py
```

Then open `http://127.0.0.1:8000` and use **Analyze GRID data**. GRID feed streaming requires Python 3.14+ (`compression.zstd`) or the `zstandard` package. The app disables GRID access at the [official judging end](https://cloud9.devpost.com/rules), February 3, 2027 at 3:00 pm Pacific (11:00 pm UTC); do not continue using the dataset after the license ends unless Cloud9 gives written permission. Do not copy the dataset or derived extracts into this project or push them to GitHub.

For separate public context, the UI links to Riot’s [VCT Global Power Rankings](https://valorantesports.com/gpr) and the independent [VCT Reference database](https://vct-reference.com), whose [dataset page](https://vct-reference.com/dataset) describes its tier-1 VCT coverage and whose [terms](https://vct-reference.com/terms) disclaim Riot affiliation. They are not automatically merged with GRID: coverage and definitions differ. The app does not call Riot APIs; Riot’s [VALORANT developer policies](https://developer.riotgames.com/docs/valorant) describe opt-in/approval requirements for player data.

## Optional AI synthesis

The synthesis layer uses only calculated comparison evidence, not the raw round CSV. After analysis, **Generate possibilities** asks the provider for a short cited matchup conclusion and evidence-backed coaching options. The follow-up chat can discuss that report; each chat request rebuilds its evidence from the selected CSVs and sends the question, bounded recent conversation, calculated evidence, and limitations to the provider. Raw CSV rows and local GRID reports are not sent to Gemini. Google Gemini is the default provider; set `MATCHPREP_AI_API_KEY` in the server environment to enable coaching and chat. The app uses the endpoint and model below unless you override them. You can still use another OpenAI-compatible chat-completions service by setting its endpoint and model; set its API key when that service requires a bearer token. Keep credentials out of source files. If the required key or provider is unavailable, import and analysis remain usable.

Gemini defaults and Render environment setting:

| Variable | Value |
| --- | --- |
| `MATCHPREP_AI_ENDPOINT` | `https://generativelanguage.googleapis.com/v1beta/openai/chat/completions` (default) |
| `MATCHPREP_AI_MODEL` | `gemini-3.8-flash` (default) |
| `MATCHPREP_AI_API_KEY` | Your Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) |

Add the API key only in Render's environment settings, not in this file or GitHub. The endpoint and model are automatic for Gemini, so only the key is required. Gemini is a general-purpose model, not a Valorant-only model; the app asks it to help with Valorant coaching and limits its suggestions to the calculated match evidence.

The conclusion and coaching response are checked against evidence IDs in the calculated report. Each possibility must also include rationale, limitations, and uncertainty; any citation not present in the report is rejected. Suggestions are possibilities for the coach to review, not guarantees or automatic strategy decisions. The chat is available after generating the conclusion and coaching options, and is grounded in the regular CSV report only; GRID results remain local-only.

## Walkthrough video

The 60–90 second recording script is in `docs/walkthrough.md`. An actual video file is not included because this environment has no screen-capture tool; recording the walkthrough remains a contest-submission task.