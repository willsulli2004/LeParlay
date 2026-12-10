"""Turns messy pick text ("Henny", "Pats", "McCaffery") into real players and teams.

Every match comes back with a confidence between 0 and 1. The agent is told
to send anything ambiguous to review instead of picking one.
"""
import difflib
import json
import re

from . import config, sources

# Sleeper abbreviation -> (city, nickname, extra names people actually type)
TEAMS = {
    "ARI": ("Arizona", "Cardinals", ["cards"]),
    "ATL": ("Atlanta", "Falcons", []),
    "BAL": ("Baltimore", "Ravens", []),
    "BUF": ("Buffalo", "Bills", []),
    "CAR": ("Carolina", "Panthers", []),
    "CHI": ("Chicago", "Bears", []),
    "CIN": ("Cincinnati", "Bengals", ["cinci", "cincy"]),
    "CLE": ("Cleveland", "Browns", []),
    "DAL": ("Dallas", "Cowboys", ["boys"]),
    "DEN": ("Denver", "Broncos", []),
    "DET": ("Detroit", "Lions", []),
    "GB": ("Green Bay", "Packers", ["pack"]),
    "HOU": ("Houston", "Texans", []),
    "IND": ("Indianapolis", "Colts", ["indy"]),
    "JAX": ("Jacksonville", "Jaguars", ["jags"]),
    "KC": ("Kansas City", "Chiefs", []),
    "LAC": ("Los Angeles", "Chargers", ["bolts"]),
    "LAR": ("Los Angeles", "Rams", []),
    "LV": ("Las Vegas", "Raiders", ["vegas"]),
    "MIA": ("Miami", "Dolphins", ["fins"]),
    "MIN": ("Minnesota", "Vikings", ["vikes"]),
    "NE": ("New England", "Patriots", ["pats"]),
    "NO": ("New Orleans", "Saints", []),
    "NYG": ("New York", "Giants", []),
    "NYJ": ("New York", "Jets", []),
    "PHI": ("Philadelphia", "Eagles", ["philly"]),
    "PIT": ("Pittsburgh", "Steelers", []),
    "SEA": ("Seattle", "Seahawks", ["hawks"]),
    "SF": ("San Francisco", "49ers", ["niners"]),
    "TB": ("Tampa Bay", "Buccaneers", ["bucs", "tampa"]),
    "TEN": ("Tennessee", "Titans", []),
    "WAS": ("Washington", "Commanders", ["commies"]),
}


def normalize(text):
    """Lowercase and keep only letters and digits: "Smith-Njigba" -> "smithnjigba"."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def resolve_team(name_text):
    """Return candidate teams, best first: [{"team", "name", "confidence"}]."""
    wanted = normalize(name_text)
    exact, fuzzy = [], []
    for abbr, (city, nickname, extras) in TEAMS.items():
        names = [normalize(n) for n in [abbr, city, nickname, f"{city} {nickname}", *extras]]
        entry = {"team": abbr, "name": f"{city} {nickname}"}
        if wanted in names:
            exact.append(entry)
        elif difflib.get_close_matches(wanted, names, n=1, cutoff=0.8):
            fuzzy.append(entry)
    if exact:
        # "New York" or "Los Angeles" match two teams: that is ambiguous, not certain.
        confidence = 1.0 if len(exact) == 1 else 0.5
        return [dict(entry, confidence=confidence) for entry in exact]
    confidence = 0.7 if len(fuzzy) == 1 else 0.4
    return [dict(entry, confidence=confidence) for entry in fuzzy]


def load_aliases():
    if not config.ALIASES.exists():
        return {}
    return json.loads(config.ALIASES.read_text(encoding="utf-8"))


def save_aliases(aliases):
    text = json.dumps(dict(sorted(aliases.items())), indent=2, ensure_ascii=False)
    config.ALIASES.write_text(text + "\n", encoding="utf-8")


def _initials(player):
    """"Jaxon Smith-Njigba" -> "jsn", "Christian McCaffrey" -> "cm"."""
    parts = re.split(r"[\s\-]+", player["name"])
    return "".join(part[0] for part in parts if part).lower()


def resolve_player(name_text):
    """Return up to 5 candidate players, best first.

    Each is {"player_id", "name", "team", "position", "confidence", "matched_on"}.
    Order of checks: saved alias, exact full name, then surname / first name /
    initials together, then a typo-tolerant match.
    """
    all_players = sources.players()
    wanted = normalize(name_text)
    if not wanted:
        return []

    alias = load_aliases().get(wanted)
    if alias and alias.get("status") != "needs_review" and alias["player_id"] in all_players:
        player = all_players[alias["player_id"]]
        return [_candidate(player, alias["confidence"], "saved alias")]

    def matches(test):
        found = [p for p in all_players.values() if test(p)]
        return sorted(found, key=lambda p: p["search_rank"])

    full = matches(lambda p: normalize(p["name"]) == wanted)
    if full:
        # Two players can share a name, so only a single hit is certain.
        return [_candidate(p, 1.0 if len(full) == 1 else 0.5, "full name") for p in full[:5]]

    # Surname, first name and initials are checked together, so "JJ" finds both
    # J.J. McCarthy (first name) and Justin Jefferson (initials) and stays ambiguous.
    partial = {}
    for label, test in [
        ("last name", lambda p: normalize(p["last_name"]) == wanted),
        ("first name", lambda p: normalize(p["first_name"]) == wanted),
        ("initials", lambda p: len(wanted) >= 2 and _initials(p) == wanted),
    ]:
        for player in matches(test):
            partial.setdefault(player["player_id"], (player, label))
    if partial:
        # Real name matches first, then initials; best-known players first within each.
        found = sorted(partial.values(), key=lambda pair: (pair[1] == "initials", pair[0]["search_rank"]))
        if len(found) == 1:
            # A unique surname is a strong match; a lone first name or initials less so.
            confidence = 0.85 if found[0][1] == "last name" else 0.6
        else:
            confidence = 0.4  # several players fit: a coin flip, so the agent must not pick
        return [_candidate(player, confidence, label) for player, label in found[:5]]

    # Typos: "McCaffery" -> "McCaffrey", "Fergeson" -> "Ferguson"
    names = {}
    for p in all_players.values():
        names.setdefault(normalize(p["name"]), []).append(p)
        names.setdefault(normalize(p["last_name"]), []).append(p)
    close = difflib.get_close_matches(wanted, list(names), n=3, cutoff=0.82)
    found = sorted({p["player_id"]: p for name in close for p in names[name]}.values(),
                   key=lambda p: p["search_rank"])
    confidence = 0.7 if len(found) == 1 else 0.4
    return [_candidate(p, confidence, "similar spelling") for p in found[:5]]


def _candidate(player, confidence, matched_on):
    return {"player_id": player["player_id"], "name": player["name"], "team": player["team"],
            "position": player["position"], "confidence": confidence, "matched_on": matched_on}
