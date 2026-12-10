"""Tests for the agent's safety nets. No real API calls: the model is faked."""
from types import SimpleNamespace

import pytest

from commish import agent, config, sheet
from commish.leaderboard import round_status


@pytest.mark.parametrize("direction, line, value, expected", [
    ("over", 56.5, 77, "HIT"), ("over", 56.5, 40, "MISS"), ("over", 2, 2, "PUSH"),
    ("under", 52.5, 50, "HIT"), ("under", 52.5, 60, "MISS"),
    ("cover", -7, 3, "MISS"), ("cover", -3, 3, "PUSH"), ("cover", 13.5, -10, "HIT"),
    ("win", 0, 4, "HIT"), ("win", 0, -1, "MISS"),
    ("over", 0.5, 1, "HIT"), ("over", 116.5, 117, "HIT"),  # anytime TD, and "117+"
])
def test_settle(direction, line, value, expected):
    assert agent.settle(direction, line, value) == expected


def verdict(verdict="HIT", confidence=0.95, line=56.5, direction="over", value=77):
    return {"parsed": {"type": "player_over_under", "subject": "x", "stat": "rec_yd",
                       "line": line, "direction": direction},
            "verdict": verdict, "confidence": confidence,
            "evidence": {"value": value, "source": "s", "game": "g"}, "reasoning": "because"}


def test_check_verdict_passes_a_consistent_answer():
    assert agent.check_verdict(verdict())["verdict"] == "HIT"
    assert agent.check_verdict(verdict("VOID", value=None))["verdict"] == "VOID"


def test_check_verdict_catches_bad_arithmetic():
    checked = agent.check_verdict(verdict("HIT", value=40))  # 40 is not over 56.5
    assert checked["verdict"] == "NEEDS_REVIEW" and "MISS" in checked["reasoning"]


def test_check_verdict_sends_low_confidence_to_review():
    assert agent.check_verdict(verdict(confidence=0.5))["verdict"] == "NEEDS_REVIEW"


def test_check_verdict_needs_numbers():
    assert agent.check_verdict(verdict(value=None))["verdict"] == "NEEDS_REVIEW"
    assert agent.check_verdict(verdict(line=None))["verdict"] == "NEEDS_REVIEW"


def test_no_line_never_reaches_the_model():
    class ExplodingClient:
        def __getattr__(self, name):
            raise AssertionError("the model must not be called for a leg with no line")
    result = agent.grade_leg("Nabers over", 1, client=ExplodingClient())
    assert result["verdict"] == "NEEDS_REVIEW" and result["reasoning"] == "no line recorded"


class FakeClient:
    """Replays canned model responses and records what it was sent."""
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def tool_use(name, tool_input, call_id="t1"):
    block = SimpleNamespace(type="tool_use", name=name, input=tool_input, id=call_id)
    return SimpleNamespace(stop_reason="tool_use", content=[block])


def test_agent_loop_runs_tools_then_returns_the_verdict():
    submitted = verdict("HIT", line=0, direction="win", value=4)
    client = FakeClient([
        tool_use("resolve_team", {"name_text": "Bears"}),
        tool_use("submit_verdict", submitted, "t2"),
    ])
    result, trace = agent.run_agent("Bears ML", 12, {"kind": "moneyline", "line": 0.0}, client)
    assert result == submitted
    assert trace == [{"tool": "resolve_team", "input": {"name_text": "Bears"}}]
    # The tool result went back to the model, tied to the call that asked for it.
    tool_result = client.requests[1]["messages"][-1]["content"][0]
    assert tool_result["tool_use_id"] == "t1" and "CHI" in tool_result["content"]


def test_agent_loop_gives_up_after_the_turn_limit():
    endless = [tool_use("resolve_team", {"name_text": "Bears"}) for _ in range(config.MAX_AGENT_TURNS)]
    result, _ = agent.run_agent("Bears ML", 12, None, FakeClient(endless))
    assert result["verdict"] == "NEEDS_REVIEW"


def test_humans_always_beat_the_agent():
    agent_says = {"verdict": "HIT"}
    assert sheet.final_verdict({"result": "L"}, agent_says, None) == ("MISS", "human")
    assert sheet.final_verdict({"result": None}, agent_says, None) == ("HIT", "agent")
    assert sheet.final_verdict({"result": "L"}, agent_says, {"verdict": "PUSH"}) == ("PUSH", "review")
    assert sheet.final_verdict({"result": None}, None, None) == (None, None)


def test_push_and_void_count_as_wins():
    # League rule: a push or a voided leg is a win for the member and the parlay.
    legs = [{"result": "W"}] * 8 + [{"result": "P"}, {"result": "V"}]
    assert round_status(legs) == "HIT"
    legs[0] = {"result": None}  # still waiting on review
    assert round_status(legs) == "PENDING"
    assert sheet.VERDICT_TO_RESULT["PUSH"] == "W" and sheet.VERDICT_TO_RESULT["VOID"] == "W"
    assert sheet.final_verdict({"result": "P"}, None, None) == ("PUSH", "human")


def test_backtest_summary_counts_every_leg_once():
    from commish.backtest import summarize
    rows = [
        {"bucket": "agree", "sheet": "W", "agent": "HIT"},
        {"bucket": "agree", "sheet": "L", "agent": "MISS"},
        {"bucket": "agree", "sheet": "L", "agent": "MISS"},
        {"bucket": "disagree", "sheet": "W", "agent": "MISS"},
        {"bucket": "abstained", "sheet": "W", "agent": "NEEDS_REVIEW"},
        {"bucket": "no_line", "sheet": "L", "agent": "NEEDS_REVIEW"},
    ]
    s = summarize(rows)
    assert (s["human_graded_legs"], s["no_line"], s["sent_to_agent"]) == (6, 1, 5)
    assert (s["agree"], s["disagree"], s["agent_abstained"]) == (3, 1, 1)
    assert s["accuracy"] == 0.75           # 3 of the 4 it committed to
    assert s["auto_graded_correctly"] == 0.5  # 3 of all 6
    assert s["confusion"]["W"] == {"HIT": 1, "MISS": 1, "PUSH": 0, "VOID": 0, "NEEDS_REVIEW": 1}
    assert s["confusion"]["L"]["NEEDS_REVIEW"] == 0  # the no-line leg is not in the table


def test_week_last_is_resolved_and_numbers_pass_through(monkeypatch):
    from commish import __main__ as cli
    monkeypatch.setattr(cli.sources, "latest_final_week", lambda: 13)
    assert cli.week_number("last") == 13 and cli.week_number("7") == 7


def test_parse_weeks():
    from commish.__main__ import parse_weeks
    assert parse_weeks("1-3") == [1, 2, 3] and parse_weeks("7") == [7]
