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
  for (const leg of round.legs) {
    const li = document.createElement("li");
    const result = el("span", "leg-result " + (leg.result || ""), leg.result || "–");
    if (leg.graded_by) result.append(el("span", "graded-by", leg.graded_by + "-graded"));
    li.append(
      el("span", "leg-member", leg.member),
      el("span", "leg-text" + (leg.text ? "" : " muted"), leg.text || "no pick"),
      result
    );
    list.append(li);
  }
  details.append(list);
  return details;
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
