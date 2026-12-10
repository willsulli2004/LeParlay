"""The tools the model is allowed to call, and their descriptions.

Each tool is a plain Python function that returns a small dict. TOOL_SCHEMAS
is what the Anthropic API is shown; run_tool() is what executes a call.
"""
import json

from . import config, resolve, sources


def load_members():
    """{roster_id (int): member name} from data/members.json."""
    data = json.loads(config.MEMBERS_JSON.read_text(encoding="utf-8"))
    return {int(roster_id): member for roster_id, member in data.items()}


def get_nfl_state():
    return sources.nfl_state()


def get_week_matchups(week):
    """Fantasy points per member for the week, lowest first."""
    members = load_members()
    rows = [{"member": members.get(row["roster_id"], f"roster {row['roster_id']}"),
             "points": row["points"]} for row in sources.league_matchups(week)]
    return {"week": week, "final": sources.week_is_final(week),
            "scores": sorted(rows, key=lambda row: row["points"])}


def resolve_player(name_text):
    return {"query": name_text, "candidates": resolve.resolve_player(name_text)}


def resolve_team(name_text):
    return {"query": name_text, "candidates": resolve.resolve_team(name_text)}


def _find_game(team, week):
    for game in sources.scoreboard(week):
        if team in (game["home"]["team"], game["away"]["team"]):
            return game
    return None


def get_game_result(team, week):
    """Score, opponent and margin for one team's game. team is an abbreviation like "CHI"."""
    team = team.upper()
    if team not in resolve.TEAMS:
        return {"error": f"Unknown team abbreviation {team!r}. Call resolve_team first."}
    game = _find_game(team, week)
    if game is None:
        return {"team": team, "week": week, "played": False,
                "note": "No game found this week (bye week)."}
    ours, theirs = (game["home"], game["away"]) if game["home"]["team"] == team else (game["away"], game["home"])
    return {
        "team": team, "opponent": theirs["team"], "week": week, "game": game["name"],
        "final": game["final"], "status": game["status"],
        "team_score": ours["score"], "opponent_score": theirs["score"],
        "margin": ours["score"] - theirs["score"],   # positive = team won
        "total_points": ours["score"] + theirs["score"],
        "source": "ESPN scoreboard",
    }


def get_player_stats(player_id, week):
    """One player's box score for the week, plus whether he played at all."""
    player = sources.players().get(str(player_id))
    if player is None:
        return {"error": f"Unknown player_id {player_id!r}. Call resolve_player first."}
    row = sources.week_stats(week).get(str(player_id))
    # The stats row knows which team he was on that week; fall back to today's team.
    team = (row or {}).get("team") or player["team"]
    game = _find_game(team, week)
    result = {"player_id": player["player_id"], "name": player["name"], "team": team,
              "week": week, "source": "Sleeper weekly stats"}
    if game is None:
        return dict(result, played=False, note=f"{team} had no game this week (bye).")
    result["game"] = game["name"]
    result["game_final"] = game["final"]
    if not game["final"]:
        return dict(result, played=None, note="Game is not final yet. Do not grade from this.")
    stats = (row or {}).get("stats") or {}
    if not stats.get("gp"):
        return dict(result, played=False,
                    note="No game played recorded: he was inactive or did not take the field.")
    result["played"] = True
    result["stats"] = {field: stats.get(field, 0) for field in sources.STAT_FIELDS}
    return result


# --- What the model sees ---------------------------------------------------

def _schema(name, description, properties, required):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties,
                             "required": required, "additionalProperties": False}}


WEEK = {"type": "integer", "description": "NFL week number, 1-18"}

TOOL_SCHEMAS = [
    _schema("get_nfl_state", "Current NFL season and week.", {}, []),
    _schema("get_week_matchups",
            "Fantasy points for each league member in a week, lowest first.",
            {"week": WEEK}, ["week"]),
    _schema("resolve_player",
            "Look up an NFL player from messy text (nickname, surname, typo). Returns candidates "
            "with a confidence score. Several candidates at low confidence means the text is "
            "ambiguous. You may call it again with a full name you believe the text refers to.",
            {"name_text": {"type": "string"}}, ["name_text"]),
    _schema("resolve_team",
            "Look up an NFL team from a city, nickname or abbreviation. Returns candidates with confidence.",
            {"name_text": {"type": "string"}}, ["name_text"]),
    _schema("get_game_result",
            "Final score for a team's game in a week: opponent, both scores, margin "
            "(positive = that team won) and total points. Check 'final' before grading.",
            {"team": {"type": "string", "description": "Team abbreviation from resolve_team, e.g. CHI"},
             "week": WEEK}, ["team", "week"]),
    _schema("get_player_stats",
            "A player's stats for a week: pass_yd, pass_td, rush_yd, rush_td, rec (receptions), "
            "rec_yd, rec_td, anytime_tds (touchdowns scored, not thrown), xpm, fgm. "
            "'played': false means he did not play.",
            {"player_id": {"type": "string", "description": "player_id from resolve_player"},
             "week": WEEK}, ["player_id", "week"]),
    _schema("submit_verdict",
            "Finish the leg. This is the only way to end. Call it exactly once.",
            {
                "parsed": {
                    "type": "object",
                    "description": "What the pick means.",
                    "properties": {
                        "type": {"type": "string", "enum": [
                            "moneyline", "spread", "game_total", "player_over_under", "player_td", "unknown"]},
                        "subject": {"type": "string", "description": "Full player or team name(s)"},
                        "stat": {"type": "string", "description":
                                 "e.g. rec_yd, rush_yd, pass_yd, pass_td, rec, xpm, rush_rec_yd, "
                                 "anytime_td, margin, total_points"},
                        "line": {"type": ["number", "null"], "description":
                                 "The number to beat. 'N+' is N-0.5. Anytime TD is 0.5. Moneyline is 0. "
                                 "Spread is the signed spread, e.g. -3.5."},
                        "direction": {"type": ["string", "null"], "enum": ["over", "under", "cover", "win", None],
                                      "description": "over/under for props and totals, cover for spreads, win for moneyline"},
                    },
                    "required": ["type", "subject", "stat", "line", "direction"],
                },
                "verdict": {"type": "string", "enum": ["HIT", "MISS", "PUSH", "VOID", "NEEDS_REVIEW"]},
                "confidence": {"type": "number", "description": "0 to 1: how sure you are of the verdict"},
                "evidence": {
                    "type": "object",
                    "properties": {
                        "value": {"type": ["number", "null"], "description":
                                  "The real number from the tools: the stat total, the game's total points, "
                                  "or for spread/moneyline the team's margin (team score minus opponent score)."},
                        "source": {"type": "string"},
                        "game": {"type": "string"},
                    },
                    "required": ["value", "source", "game"],
                },
                "reasoning": {"type": "string", "description": "One or two plain sentences."},
                "new_aliases": {
                    "type": "array",
                    "description": "Nicknames you had to work out yourself, e.g. 'Henny' -> Derrick Henry.",
                    "items": {
                        "type": "object",
                        "properties": {"alias": {"type": "string"}, "player_id": {"type": "string"},
                                       "confidence": {"type": "number"}},
                        "required": ["alias", "player_id", "confidence"],
                    },
                },
            },
            ["parsed", "verdict", "confidence", "evidence", "reasoning"]),
]

_FUNCTIONS = {
    "get_nfl_state": get_nfl_state,
    "get_week_matchups": get_week_matchups,
    "resolve_player": resolve_player,
    "resolve_team": resolve_team,
    "get_game_result": get_game_result,
    "get_player_stats": get_player_stats,
}


def run_tool(name, tool_input):
    """Run one tool call from the model. Errors are returned as data, not raised,
    so the model can read them and try something else."""
    if name not in _FUNCTIONS:
        return {"error": f"Unknown tool {name!r}"}
    try:
        return _FUNCTIONS[name](**tool_input)
    except Exception as error:  # e.g. network down, bad arguments
        return {"error": f"{type(error).__name__}: {error}"}
