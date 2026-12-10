"""All outside data comes through this file: Sleeper and ESPN, both keyless.

Endpoints and fields are documented in docs/DATA_SOURCES.md.
Every response is cached. A finished week never changes, so it is cached
forever; anything that can still change is cached for a short time only.
"""
import requests

from . import cache, config

SLEEPER = "https://api.sleeper.app/v1"
SLEEPER_STATS = "https://api.sleeper.com/stats/nfl"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"

# The two sources disagree on one abbreviation. We use Sleeper's everywhere.
ESPN_TO_SLEEPER_TEAM = {"WSH": "WAS"}

SHORT_CACHE_HOURS = 1
PLAYERS_CACHE_HOURS = 24  # Sleeper asks for at most one players download a day

# The only stats the agent is shown. Missing ones mean zero.
STAT_FIELDS = ["pass_yd", "pass_td", "pass_att", "pass_cmp", "pass_int",
               "rush_yd", "rush_td", "rush_att",
               "rec", "rec_yd", "rec_td", "rec_tgt",
               "anytime_tds", "xpm", "xpa", "fgm", "fga"]


def _get(url):
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.json()


def _cached_get(url, max_age_hours=None):
    data = cache.load("http", url, max_age_hours)
    if data is None:
        data = _get(url)
        cache.save("http", url, data)
    return data


def nfl_state():
    """Current season and week according to Sleeper."""
    state = _cached_get(f"{SLEEPER}/state/nfl", SHORT_CACHE_HOURS)
    return {"season": int(state["season"]), "week": state["week"],
            "season_type": state["season_type"]}


def players():
    """Sleeper's player list, trimmed to offensive players and kickers on a team.

    The full download is ~15 MB, so we keep only the fields we use and cache
    that small version for a day.
    """
    key = "players-slim"
    slim = cache.load("players", key, PLAYERS_CACHE_HOURS)
    if slim is None:
        slim = {}
        for player_id, p in _get(f"{SLEEPER}/players/nfl").items():
            if p.get("position") in ("QB", "RB", "WR", "TE", "K") and p.get("team"):
                slim[player_id] = {
                    "player_id": player_id,
                    "name": p.get("full_name") or f"{p.get('first_name')} {p.get('last_name')}",
                    "first_name": p.get("first_name") or "",
                    "last_name": p.get("last_name") or "",
                    "position": p["position"],
                    "team": p["team"],
                    # Sleeper's own popularity ranking; lower = better known.
                    "search_rank": p.get("search_rank") or 9999999,
                }
        cache.save("players", key, slim)
    return slim


def scoreboard(week):
    """Every NFL game of the week from ESPN, as a list of simple dicts."""
    url = f"{ESPN}/scoreboard?dates={config.SEASON}&seasontype=2&week={week}"
    data = cache.load("http", url)  # only finished weeks are stored without an age limit
    if data is None:
        data = cache.load("http-live", url, SHORT_CACHE_HOURS)
    if data is None:
        data = _get(url)
        all_final = bool(data["events"]) and all(
            event["competitions"][0]["status"]["type"]["completed"] for event in data["events"])
        cache.save("http" if all_final else "http-live", url, data)

    games = []
    for event in data["events"]:
        competition = event["competitions"][0]
        teams = {}
        for side in competition["competitors"]:
            abbr = side["team"]["abbreviation"]
            teams[side["homeAway"]] = {
                "team": ESPN_TO_SLEEPER_TEAM.get(abbr, abbr),
                "score": int(side["score"] or 0),
            }
        games.append({
            "name": event["shortName"],
            "home": teams["home"], "away": teams["away"],
            "final": competition["status"]["type"]["completed"],
            "status": competition["status"]["type"]["description"],
        })
    return games


def latest_final_week():
    """The most recent week whose games are all finished (used by `--week last`)."""
    for week in range(nfl_state()["week"], 0, -1):
        if week_is_final(week):
            return week
    return None


def week_is_final(week):
    games = scoreboard(week)
    return bool(games) and all(game["final"] for game in games)


def _week_cached_get(url, week):
    """Cache forever once the week is over, otherwise only briefly."""
    return _cached_get(url, None if week_is_final(week) else SHORT_CACHE_HOURS)


def week_stats(week):
    """Sleeper stats for the week: {player_id: {"team", "opponent", "stats"}}."""
    rows = _week_cached_get(f"{SLEEPER_STATS}/{config.SEASON}/{week}?season_type=regular", week)
    return {row["player_id"]: {"team": row.get("team"), "opponent": row.get("opponent"),
                               "stats": row.get("stats") or {}}
            for row in rows}


def league_rosters():
    """[{roster_id, owner_id}] for our fantasy league."""
    rosters = _cached_get(f"{SLEEPER}/league/{config.SLEEPER_LEAGUE_ID}/rosters", 24)
    return [{"roster_id": r["roster_id"], "owner_id": r["owner_id"]} for r in rosters]


def league_users():
    """{user_id: display_name} for our fantasy league."""
    users = _cached_get(f"{SLEEPER}/league/{config.SLEEPER_LEAGUE_ID}/users", 24)
    return {u["user_id"]: u["display_name"] for u in users}


def league_matchups(week):
    """[{roster_id, points}] fantasy scores for the week."""
    rows = _week_cached_get(f"{SLEEPER}/league/{config.SLEEPER_LEAGUE_ID}/matchups/{week}", week)
    return [{"roster_id": row["roster_id"], "points": row["points"]} for row in rows]
