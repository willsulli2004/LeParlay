// Reads site/data/season.json and draws the page. No libraries, no build step.
// All text goes in through textContent, so pick text can never inject HTML.

// Small helper: make an element with a class and some text.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function renderLeaderboard(season) {
  const body = document.querySelector("#leaderboard tbody");
  for (const row of season.leaderboard) {
    const tr = document.createElement("tr");
    tr.append(
      el("td", "", row.rank),
      el("td", "left", row.member),
      el("td", "", row.correct),
      el("td", "", row.wrong),
      el("td", "", (row.win_pct * 100).toFixed(1) + "%"),
      el("td", "", row.times_paid),
      el("td", "", "$" + row.dollars_paid)
    );
    body.append(tr);
  }
}

function renderRound(round) {
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const payer = round.paid_by ? "Paid by " + round.paid_by : "No payer yet";
  summary.append(
    el("span", "round-title", round.round_label),
    el("span", "round-meta muted", payer),
    el("span", "badge " + round.status, round.status)
  );
  details.append(summary);

  const hasPicks = round.legs.some((leg) => leg.text || leg.result);
  if (!hasPicks) {
    details.append(el("p", "empty-note muted", "No picks recorded for this round."));
    return details;
  }

  const list = el("ul", "legs");
  for (const leg of round.legs) list.append(renderLeg(leg));
  details.append(list);
  return details;
}

// Short labels for the verdict column.
const VERDICT_LABEL = { HIT: "W", MISS: "L", PUSH: "PUSH", VOID: "VOID", NEEDS_REVIEW: "REVIEW" };
const GRADED_BY_LABEL = { human: "human-graded", review: "human-reviewed", agent: "agent-graded" };

// One leg row. If the agent looked at the leg, tapping the row opens its reasoning.
function renderLeg(leg) {
  const li = document.createElement("li");
  const verdict = el("span", "leg-result " + (leg.verdict || ""), VERDICT_LABEL[leg.verdict] || "–");
  if (leg.graded_by) verdict.append(el("span", "graded-by", GRADED_BY_LABEL[leg.graded_by]));
  const row = [
    el("span", "leg-member", leg.member),
    el("span", "leg-text" + (leg.text ? "" : " muted"), leg.text || "no pick"),
    verdict,
  ];
  if (!leg.agent) {
    const plain = el("div", "leg-row");
    plain.append(...row);
    li.append(plain);
    return li;
  }

  const details = el("details", "leg-details");
  const summary = el("summary", "leg-row");
  summary.append(...row);
  details.append(summary);

  const agent = leg.agent;
  const box = el("div", "agent-box");
  box.append(el("p", "agent-title",
    "Agent: " + agent.verdict.replace("_", " ") + " · " + Math.round(agent.confidence * 100) + "% sure"));
  box.append(el("p", "", agent.reasoning));
  const evidence = agent.evidence || {};
  if (evidence.value !== null && evidence.value !== undefined) {
    const line = agent.parsed && agent.parsed.line !== null ? " vs line " + agent.parsed.line : "";
    box.append(el("p", "muted", "Evidence: " + evidence.value + line +
      (evidence.game ? " · " + evidence.game : "") + (evidence.source ? " · " + evidence.source : "")));
  }
  if (leg.graded_by !== "agent") {
    box.append(el("p", "muted", "The official result comes from a human, not from the agent."));
  }
  details.append(box);
  li.append(details);
  return li;
}

function renderRounds(season) {
  const container = document.querySelector("#rounds");
  // Newest first. Skip future weeks that have no payer and no picks at all.
  const rounds = season.rounds
    .filter((r) => r.paid_by || r.legs.some((leg) => leg.text || leg.result))
    .reverse();
  for (const round of rounds) container.append(renderRound(round));
}

function renderHeaderAndFooter(season) {
  const s = season.summary;
  document.querySelector("#summary").textContent =
    season.season + " season · " + s.parlays_hit + " hit, " + s.parlays_missed +
    " missed · $" + s.total_spent + " spent";
  const updated = new Date(season.data_updated);
  document.querySelector("#updated").textContent =
    "Sheet last updated " + updated.toLocaleDateString(undefined, { dateStyle: "medium" }) + ".";
}

// Relative path, so it works from any GitHub Pages sub-folder.
fetch("data/season.json")
  .then((response) => {
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  })
  .then((season) => {
    renderHeaderAndFooter(season);
    renderLeaderboard(season);
    renderRounds(season);
  })
  .catch((error) => {
    document.querySelector("#summary").textContent = "Could not load the data (" + error.message + ").";
  });
