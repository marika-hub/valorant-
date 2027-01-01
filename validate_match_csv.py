"""Validate one team's match-history CSV from the project directory."""

import argparse
from pathlib import Path

from matchprep.csv_import import MatchDataError, parse_match_csv


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Valorant match-history CSV.")
    parser.add_argument("csv_file", type=Path, help="Path to one team's CSV history")
    args = parser.parse_args()

    try:
        text = args.csv_file.read_text(encoding="utf-8-sig")
        records = parse_match_csv(text, str(args.csv_file))
    except OSError as error:
        print(f"Could not read {args.csv_file}: {error}")
        return 2
    except MatchDataError as error:
        print(error)
        return 1

    team = records[0].team
    matches = len({record.match_id for record in records})
    print(f"Valid: {len(records)} rounds across {matches} matches for {team}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())