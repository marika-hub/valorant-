# Valorant AI Match Prep

A coach-facing demo that compares structured histories for your team and an upcoming opponent. The first milestone defines and validates the match-data import; later milestones add comparisons and evidence-backed coaching possibilities.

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

The `data` folder contains small fictional/demo histories for both sides. Replace them with authorized, correctly labeled match data when preparing a real scouting report.

## Run the browser demo

From the project directory, start the local server:

```powershell
py app.py
```

Open `http://127.0.0.1:8000`, choose **Load demo data**, then **Analyze match history**. You can instead select a CSV for either team; the other side can continue using its included sample. The server binds to localhost by default and has no third-party package dependencies.

## Optional AI synthesis

The synthesis layer accepts an OpenAI-compatible chat-completions endpoint and uses only calculated comparison evidence, not the raw round CSV. Set `MATCHPREP_AI_ENDPOINT` to the complete endpoint URL and `MATCHPREP_AI_MODEL` to the model name; set `MATCHPREP_AI_API_KEY` when the service requires a bearer token. Keep credentials in local environment variables and out of source files. If the endpoint or model is not configured, the application reports that AI synthesis is unavailable while import and analysis remain usable.

The response is checked for required rationale, evidence IDs, limitations, and uncertainty. Any citation that is not present in the calculated report is rejected. Suggestions are possibilities for the coach to review, not guarantees or automatic strategy decisions.

## Walkthrough video

The 60–90 second recording script is in `docs/walkthrough.md`. An actual video file is not included because this environment has no screen-capture tool; recording the walkthrough remains a contest-submission task.