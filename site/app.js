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
  let payer = round.paid_by ? "Paid by " + round.paid_by : "No payer yet";
  // Sleeper's lowest scorer the week before should be the payer. Say so when they differ.
  if (round.sleeper_lowest_scorer && round.paid_by && round.sleeper_lowest_scorer !== round.paid_by) {
    payer += " (Sleeper low score: " + round.sleeper_lowest_scorer + ")";
  }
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
    "Data last updated " + updated.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) + ".";
  document.querySelector("#stake").textContent = season.buy_in;
}

// 4326.6 -> "$4,326.60"
function money(amount) {
  return "$" + amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function statBox(value, label) {
  const box = el("div", "stat");
  box.append(el("span", "stat-value", value), el("span", "stat-label", label));
  return box;
}

function renderSank(stats) {
  // One bar per member, sized against the highest count.
  const bars = document.querySelector("#sank-bars");
  const most = Math.max(1, ...stats.sank.by_member.map((row) => row.count));
  for (const row of stats.sank.by_member) {
    const line = el("div", "bar-row");
    const track = el("div", "bar-track");
    const fill = el("div", "bar-fill");
    fill.style.width = (row.count / most) * 100 + "%";
    track.append(fill);
    line.append(el("span", "bar-name", row.member), track, el("span", "bar-count", row.count));
    bars.append(line);
  }

  const list = document.querySelector("#one-leg-away");
  if (stats.sank.one_leg_away.length === 0) {
    list.append(el("p", "muted", "No parlay has missed by exactly one leg yet."));
  }
  for (const item of stats.sank.one_leg_away) {
    const card = el("div", "note-card");
    card.append(el("p", "note-title", item.round_label + " · " + item.member + " · " + item.text));
    card.append(el("p", "", item.cost === null
      ? "The only miss. Odds not recorded, so no dollar figure."
      : item.member + "'s leg cost us " + money(item.cost) + "."));
    list.append(card);
  }
}

function renderPayouts(stats) {
  const pay = stats.payouts;
  document.querySelector("#paid-intro").textContent =
    "What each parlay would have returned on the $" + stats.stake + " stake, from the odds recorded in the sheet.";
  const boxes = document.querySelector("#paid-stats");
  boxes.append(statBox(money(pay.left_on_table),
    "left on the table across " + pay.missed_rounds_with_odds + " missed parlays"));
  if (pay.biggest_near_miss) {
    const near = pay.biggest_near_miss;
    boxes.append(statBox(money(near.payout),
      "biggest near-miss: " + near.round_label + ", " + near.losses + (near.losses === 1 ? " leg" : " legs") + " short"));
  }
  boxes.append(statBox(pay.missed_rounds_without_odds, "missed parlays with odds not recorded"));

  const body = document.querySelector("#payouts tbody");
  for (const row of pay.rounds) {
    const tr = document.createElement("tr");
    tr.append(
      el("td", "left", row.round_label),
      el("td", row.status, row.status),
      el("td", row.odds === null ? "muted" : "", row.odds === null ? "–" : (row.odds > 0 ? "+" : "") + row.odds),
      el("td", row.payout === null ? "muted" : "", row.payout === null ? "odds not recorded" : money(row.payout))
    );
    body.append(tr);
  }
}

function renderLegTypes(stats) {
  const data = stats.leg_types;
  // Leave out a type nobody has picked, so the table stays narrow on a phone.
  const types = data.types.filter((type) => data.overall[type].w + data.overall[type].l > 0);
  const table = document.querySelector("#leg-types");
  const head = document.createElement("tr");
  head.append(el("th", "left", "Member"));
  for (const type of types) head.append(el("th", "", type));
  table.append(head);

  const cell = (record) => (record.w + record.l === 0 ? "–" : record.w + "-" + record.l);
  for (const row of data.by_member) {
    const tr = document.createElement("tr");
    tr.append(el("td", "left", row.member));
    for (const type of types) tr.append(el("td", "", cell(row[type])));
    table.append(tr);
  }
  const total = document.createElement("tr");
  total.className = "total-row";
  total.append(el("td", "left", "Everyone"));
  for (const type of types) {
    const record = data.overall[type];
    total.append(el("td", "", Math.round((record.w / (record.w + record.l)) * 100) + "%"));
  }
  table.append(total);
}

// One card per leg in the report card lists.
function noteCard(row) {
  const card = el("div", "note-card");
  card.append(
    el("p", "note-title", row.round_label + " · " + row.member + " · " + row.text),
    el("p", "", "Sheet: " + row.sheet + " · Agent: " + row.agent.replace("_", " ")),
    el("p", "muted", row.reasoning)
  );
  if (row.human_check) card.append(el("p", "human-check", row.human_check));
  return card;
}

function renderReportCard(report) {
  const s = report.summary;
  document.querySelector("#report-intro").textContent =
    "The agent re-graded " + s.human_graded_legs + " legs from weeks " + report.weeks +
    " without seeing our results, then we compared. " + s.no_line +
    " had no line written down, so it was not asked about those. A push or void counts as a win.";

  const stats = document.querySelector("#report-stats");
  // Headline = the score before any sheet result was corrected on the agent's say-so.
  const before = s.accuracy_before_corrections;
  const accuracy = before === null || before === undefined ? "–" : (before * 100).toFixed(1) + "%";
  for (const [value, label] of [
    [accuracy, "agreed with our sheet when it gave a verdict (" + s.agree_before_corrections + " of " + s.agent_decided + ")"],
    [s.disagree, "disagreements"],
    [s.agent_abstained, "sent to human review"],
  ]) {
    const box = el("div", "stat");
    box.append(el("span", "stat-value", value), el("span", "stat-label", label));
    stats.append(box);
  }

  // Confusion table: rows are the sheet's result, columns are the agent's verdict.
  const columns = ["HIT", "MISS", "PUSH", "VOID", "NEEDS_REVIEW"];
  const table = document.querySelector("#confusion");
  const head = document.createElement("tr");
  head.append(el("th", "left", "Sheet"));
  for (const column of columns) head.append(el("th", "", column === "NEEDS_REVIEW" ? "REVIEW" : column));
  table.append(head);
  for (const sheetResult of ["W", "L"]) {
    const tr = document.createElement("tr");
    tr.append(el("td", "left", sheetResult));
    for (const column of columns) tr.append(el("td", "", s.confusion[sheetResult][column]));
    table.append(tr);
  }

  const corrected = document.querySelector("#corrected");
  if (report.corrected.length > 0) {
    document.querySelector("#corrected-intro").textContent =
      "The agent disagreed with our sheet on these " + report.corrected.length +
      " legs. We checked each against the sportsbook's own bet slip, the sheet was wrong, and it has " +
      "been corrected. They are not counted in the score above.";
    for (const row of report.corrected) corrected.append(noteCard(row));
  } else {
    document.querySelector("#corrected-block").hidden = true;
  }

  const disagreements = document.querySelector("#disagreements");
  if (report.disagreements.length === 0) disagreements.append(el("p", "muted", "None."));
  for (const row of report.disagreements) disagreements.append(noteCard(row));
  const abstained = document.querySelector("#abstained");
  for (const row of report.abstained) abstained.append(noteCard(row));

  const payer = report.payer_check;
  document.querySelector("#payer-intro").textContent =
    payer.rule + " Sleeper agrees with the sheet in " + payer.matched + " of " + payer.checked + " weeks.";
  const list = document.querySelector("#payer-list");
  for (const check of payer.weeks) {
    if (check.match === false) {
      list.append(el("li", "", "Week " + check.week + ": sheet says " + check.sheet_paid_by +
        ", Sleeper's lowest scorer the week before was " + check.sleeper_lowest + "."));
    }
  }
  document.querySelector("#report-card").hidden = false;
}

// The report card is optional: the page still works before a backtest has been run.
fetch("data/report_card.json")
  .then((response) => (response.ok ? response.json() : null))
  .then((report) => { if (report) renderReportCard(report); })
  .catch(() => {});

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
    renderSank(season.stats);
    renderPayouts(season.stats);
    renderLegTypes(season.stats);
  })
  .catch((error) => {
    document.querySelector("#summary").textContent = "Could not load the data (" + error.message + ").";
  });
