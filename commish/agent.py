"""The Commish: grades one parlay leg with Claude and tool use.

Flow for a leg:
  1. parser.parse_line() looks for a line. None -> NEEDS_REVIEW, no AI call.
  2. Otherwise Claude reads the pick, calls tools to get facts, and must end
     by calling submit_verdict.
  3. check_verdict() re-does the arithmetic in plain Python. If the model's
     HIT/MISS does not match its own numbers, or it is not confident enough,
     the leg goes to NEEDS_REVIEW instead.
"""
import json

import anthropic

from . import cache, config, parser, sources, tools

PROMPT_VERSION = "v1"  # bump to throw away cached verdicts after changing the prompt

SYSTEM_PROMPT = f"""You are the Commish, the grader for a friends' fantasy football league. Each week \
all 10 members add one leg to a shared parlay. You are given one leg as free text, written casually \
with nicknames, typos, slang and emoji. Work out what the pick means, get the real numbers with the \
tools, and finish by calling submit_verdict. Never answer in plain text: the leg is only graded \
when submit_verdict is called.

The members argue about these grades, so being wrong is much worse than saying you are unsure. \
NEEDS_REVIEW sends the leg to the human commissioner, and it is the right answer whenever a careful \
person would hesitate.

Verdicts:
- HIT / MISS: the pick won or lost, based on numbers from the tools. Never from memory.
- PUSH: a spread or total landed exactly on the line.
- VOID: the player did not play in that week's game (tool says played: false).
- NEEDS_REVIEW: the player or team is ambiguous (for example "JJ" could be Justin Jefferson or \
J.J. McCarthy), the stat is not stated and not obvious (for example "Bijan 125+" with no stat), \
the line is unclear, the game is not final, or data is missing. Say which in the reasoning.

Conventions in this league:
- A bare "TD" or "anytime TD" pick means the player scores at least one touchdown himself \
(anytime_tds >= 1). Line 0.5, direction over.
- "N+" means N or more: line N-0.5, direction over.
- "All purpose yards" means rushing + receiving yards (rush_yd + rec_yd). Say that you used this \
definition in the reasoning.
- "XPM" is extra points made by a kicker. "Bucs kicker" means whoever kicked for that team.
- Spread: evidence.value is the team's margin (its score minus the opponent's). It covers when \
margin + spread > 0, pushes at exactly 0.
- Moneyline: the team simply wins. evidence.value is the margin, line 0, direction win.
- Game total: evidence.value is both teams' points added together.

Names: use resolve_player and resolve_team. If the lookup is ambiguous but you recognise a nickname \
with real confidence (for example "CMC", "JSN"), look up the full name to confirm, and report it in \
new_aliases with your confidence. If two real players fit, do not pick one: NEEDS_REVIEW.

Confidence is your honest probability that the verdict is correct. Anything under \
{config.CONFIDENCE_THRESHOLD} is sent to review automatically. Keep reasoning to one or two plain \
sentences that a league member would accept as an explanation, including the actual number."""


def needs_review(reason, parsed=None):
    """A verdict that was never sent to the model, or that failed a check."""
    return {
        "parsed": parsed, "verdict": "NEEDS_REVIEW", "confidence": 0.0,
        "evidence": {"value": None, "source": "", "game": ""},
        "reasoning": reason,
    }


def settle(direction, line, value):
    """Plain-Python arithmetic for a verdict. Returns HIT, MISS or PUSH.

    over/under compare value with line. cover adds the spread to the margin.
    win is a moneyline: margin above zero.
    """
    if direction == "under":
        difference = line - value
    elif direction == "cover":
        difference = value + line
    elif direction == "win":
        difference = value
    else:  # over
        difference = value - line
    if difference > 0:
        return "HIT"
    return "PUSH" if difference == 0 else "MISS"


def check_verdict(verdict):
    """Safety net after the model answers. Returns the verdict, possibly downgraded."""
    if verdict["verdict"] in ("HIT", "MISS", "PUSH"):
        parsed, value = verdict["parsed"], verdict["evidence"].get("value")
        if parsed.get("line") is None or parsed.get("direction") is None or value is None:
            return dict(verdict, verdict="NEEDS_REVIEW",
                        reasoning="Agent gave a verdict without a line and a number to back it. "
                                  "Its note: " + verdict["reasoning"])
        expected = settle(parsed["direction"], parsed["line"], value)
        if expected != verdict["verdict"]:
            return dict(verdict, verdict="NEEDS_REVIEW",
                        reasoning=f"Agent said {verdict['verdict']} but its own numbers "
                                  f"({value} vs line {parsed['line']}, {parsed['direction']}) give "
                                  f"{expected}. Its note: " + verdict["reasoning"])
    if verdict["verdict"] != "NEEDS_REVIEW" and verdict["confidence"] < config.CONFIDENCE_THRESHOLD:
        return dict(verdict, verdict="NEEDS_REVIEW",
                    reasoning=f"Low confidence ({verdict['confidence']:.2f}). Agent leaned "
                              f"{verdict['verdict']}: " + verdict["reasoning"])
    return verdict


def run_agent(text, week, hint, client):
    """The tool-use loop. Returns (verdict dict, list of tool calls made)."""
    messages = [{"role": "user", "content":
                 f"NFL season {config.SEASON}, week {week}.\n"
                 f"Pick text: {text!r}\n"
                 f"A simple text scan found this line (may be wrong, use your judgement): {json.dumps(hint)}"}]
    trace = []
    for _ in range(config.MAX_AGENT_TURNS):
        response = client.messages.create(
            model=config.MODEL,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            tools=tools.TOOL_SCHEMAS,
            output_config={"effort": "medium"},
            messages=messages,
        )
        if response.stop_reason == "refusal":
            return needs_review("The model declined to grade this leg."), trace

        tool_calls = [block for block in response.content if block.type == "tool_use"]
        if not tool_calls:
            # It answered in text instead of submitting. Remind it once per turn.
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": "Finish by calling submit_verdict."})
            continue

        for call in tool_calls:
            if call.name == "submit_verdict":
                return dict(call.input), trace

        # Run every requested tool and send all results back in one message.
        results = []
        for call in tool_calls:
            output = tools.run_tool(call.name, call.input)
            trace.append({"tool": call.name, "input": call.input})
            results.append({"type": "tool_result", "tool_use_id": call.id,
                            "content": json.dumps(output)})
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": results})

    return needs_review(f"Agent did not finish within {config.MAX_AGENT_TURNS} turns."), trace


def grade_leg(text, week, client=None, fresh=False):
    """Grade one leg. Returns a verdict dict (without leg_id; the caller adds it)."""
    hint = parser.parse_line(text)
    if hint is None:
        return needs_review("no line recorded")

    # Cache key = everything that could change the answer.
    key = json.dumps([config.MODEL, PROMPT_VERSION, config.SEASON, week, text])
    cached = None if fresh else cache.load("verdicts", key)
    if cached:
        return cached

    client = client or anthropic.Anthropic()
    raw, trace = run_agent(text, week, hint, client)
    verdict = {
        "parsed": raw.get("parsed"),
        "verdict": raw.get("verdict", "NEEDS_REVIEW"),
        "confidence": float(raw.get("confidence", 0)),
        "evidence": raw.get("evidence") or {"value": None, "source": "", "game": ""},
        "reasoning": raw.get("reasoning", ""),
        "new_aliases": raw.get("new_aliases") or [],
        "tool_calls": trace,
        "model": config.MODEL,
    }
    verdict = check_verdict(verdict)
    # Only keep the answer for good once the week's games are all over.
    if sources.week_is_final(week):
        cache.save("verdicts", key, verdict)
    return verdict
