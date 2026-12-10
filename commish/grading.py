"""The grade and review commands: run the agent over a week and save what it decided.

Files written here (all committed, all hand-editable):
  data/verdicts.json      leg id -> the agent's verdict
  data/overrides.json     leg id -> my decision from `review` (beats the agent)
  data/week_results.json  week   -> lowest fantasy scorer (who buys next week)
  data/aliases.json       nickname -> player
"""
import json
from datetime import date

from . import agent, config, profanity, resolve, sheet, sources, tools


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def record_aliases(new_aliases):
    """Save nicknames the agent worked out. Unsure ones are parked for me to confirm."""
    aliases = resolve.load_aliases()
    players = sources.players()
    added = []
    for item in new_aliases:
        key = resolve.normalize(item.get("alias", ""))
        player = players.get(str(item.get("player_id")))
        if not key or not player or key in aliases:
            continue  # never overwrite an alias that is already there (I may have edited it)
        confidence = float(item.get("confidence", 0))
        aliases[key] = {
            "name": player["name"], "player_id": player["player_id"], "confidence": confidence,
            # needs_review aliases are saved but not used until I change the status.
            "status": "proposed" if confidence >= config.CONFIDENCE_THRESHOLD else "needs_review",
        }
        added.append((key, aliases[key]))
    if added:
        resolve.save_aliases(aliases)
    return added


def lowest_scorer(week):
    """Who scored the fewest fantasy points. They buy the parlay for week + 1."""
    matchups = tools.get_week_matchups(week)
    if not matchups["final"] or not matchups["scores"]:
        return None
    lowest = matchups["scores"][0]
    return {"lowest_scorer": lowest["member"], "points": lowest["points"], "pays_for_week": week + 1}


def grade_week(week, include_graded=False, fresh=False):
    parsed = sheet.parse_sheet()
    display_overrides = profanity.load_overrides()
    verdicts = load_json(config.VERDICTS)

    if not sources.week_is_final(week):
        print(f"Warning: not every week {week} game is final. Unfinished legs will go to review.")

    rounds = [rnd for rnd in parsed["rounds"] if rnd["week"] == week]
    for rnd in rounds:
        print(f"\n{rnd['round_label']}")
        for leg in rnd["legs"]:
            if not leg["raw_text"]:
                continue
            if leg["result"] and not include_graded:
                print(f"  {leg['member']:<7} already graded by a human ({leg['result']}), skipped")
                continue
            # The agent reads the cleaned-up text, so a joke spelling can't confuse it.
            text, _ = profanity.clean_for_display(leg["leg_id"], leg["raw_text"], display_overrides)
            verdict = agent.grade_leg(text, week, fresh=fresh)
            for key, alias in record_aliases(verdict.pop("new_aliases", [])):
                print(f"          new alias: {key!r} -> {alias['name']} ({alias['status']})")
            verdict["reasoning"] = profanity.mask(verdict["reasoning"])
            verdicts[leg["leg_id"]] = {"leg_id": leg["leg_id"], "week": week, "raw_text": text, **verdict}
            print(f"  {leg['member']:<7} {verdict['verdict']:<12} {verdict['confidence']:.2f}  {text}")
            print(f"          {verdict['reasoning']}")
    save_json(config.VERDICTS, dict(sorted(verdicts.items())))

    lowest = lowest_scorer(week)
    if lowest:
        week_results = load_json(config.WEEK_RESULTS)
        week_results[str(week)] = lowest
        save_json(config.WEEK_RESULTS, dict(sorted(week_results.items(), key=lambda kv: int(kv[0]))))
        print(f"\nLowest scorer in week {week}: {lowest['lowest_scorer']} ({lowest['points']} pts). "
              f"They buy the week {week + 1} parlay.")
    else:
        print(f"\nWeek {week} fantasy scores are not final yet, so no lowest scorer.")


REVIEW_KEYS = {"h": "HIT", "m": "MISS", "p": "PUSH", "v": "VOID"}


def review_week(week):
    """Show each queued leg and ask me for the call. Answers go to data/overrides.json."""
    parsed = sheet.parse_sheet()
    verdicts = load_json(config.VERDICTS)
    overrides = load_json(config.OVERRIDES)

    queue = [leg for rnd in parsed["rounds"] if rnd["week"] == week for leg in rnd["legs"]
             if not leg["result"]                       # a human result in the sheet already wins
             and leg["leg_id"] not in overrides
             and verdicts.get(leg["leg_id"], {}).get("verdict") == "NEEDS_REVIEW"]
    if not queue:
        print(f"Nothing to review for week {week}.")
        return

    print(f"{len(queue)} leg(s) to review. Type H (hit), M (miss), P (push), V (void) or Enter to skip.\n")
    for leg in queue:
        verdict = verdicts[leg["leg_id"]]
        print(f"{leg['leg_id']}  [{leg['member']}]  {verdict['raw_text']}")
        print(f"  Agent: {verdict['reasoning']}")
        answer = input("  Your call [H/M/P/V/skip]: ").strip().lower()[:1]
        if answer in REVIEW_KEYS:
            overrides[leg["leg_id"]] = {"verdict": REVIEW_KEYS[answer], "decided_on": date.today().isoformat()}
            save_json(config.OVERRIDES, dict(sorted(overrides.items())))  # save after every answer
            print(f"  Saved: {REVIEW_KEYS[answer]}\n")
        else:
            print("  Skipped\n")
    print("Done. Run `python -m commish build` to update the site.")
