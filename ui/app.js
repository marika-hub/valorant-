"use strict";

const teamFile = document.getElementById("team-file");
const opponentFile = document.getElementById("opponent-file");
const teamFileName = document.getElementById("team-file-name");
const opponentFileName = document.getElementById("opponent-file-name");
const appStatus = document.getElementById("app-status");
const aiStatus = document.getElementById("ai-status");
const analyzeButton = document.getElementById("analyze-button");
const generateButton = document.getElementById("generate-button");
const resultsSection = document.getElementById("results");

let sampleHistory = null;
let activeCsv = null;

function node(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value !== undefined) element.textContent = value;
  return element;
}

function setStatus(element, message, kind = "") {
  element.textContent = message;
  element.classList.remove("status-error", "status-success");
  if (kind) element.classList.add(`status-${kind}`);
}

async function requestJson(path, data) {
  const options = data === undefined
    ? { method: "GET" }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status}).`);
  return body;
}

function setFileLabel(input, label, fallback) {
  const file = input.files && input.files[0];
  label.textContent = file ? file.name : (sampleHistory ? fallback : "Choose a .csv file");
}

async function selectedHistory(input, sampleKey) {
  const file = input.files && input.files[0];
  if (file) return file.text();
  return sampleHistory ? sampleHistory[sampleKey] : "";
}

document.getElementById("load-samples").addEventListener("click", async () => {
  const button = document.getElementById("load-samples");
  button.disabled = true;
  setStatus(appStatus, "Loading the included sample histories…");
  try {
    sampleHistory = await requestJson("/api/samples");
    setFileLabel(teamFile, teamFileName, "Demo history · Cloud9");
    setFileLabel(opponentFile, opponentFileName, "Demo history · Sentinels");
    setStatus(appStatus, "Demo histories loaded. Analyze them or replace either file with your own CSV.", "success");
  } catch (error) {
    setStatus(appStatus, error.message, "error");
  } finally {
    button.disabled = false;
  }
});

function handleFileChange(input, label, fallback) {
  setFileLabel(input, label, fallback);
  activeCsv = null;
  generateButton.disabled = true;
  if (!resultsSection.classList.contains("hidden")) {
    setStatus(appStatus, "Files changed. Analyze again before generating coaching possibilities.");
  }
}

teamFile.addEventListener("change", () => handleFileChange(teamFile, teamFileName, "Demo history · Cloud9"));
opponentFile.addEventListener("change", () => handleFileChange(opponentFile, opponentFileName, "Demo history · Sentinels"));

function addOverviewCard(container, analysis) {
  const card = node("article", "team-card");
  const top = node("div", "team-card-top");
  const totalWins = analysis.map_stats.reduce((sum, item) => sum + item.wins, 0);
  top.append(node("h3", "", analysis.team), node("span", "team-card-meta", `${analysis.total_matches} matches in sample`));
  const stats = node("div", "team-card-stats");
  [[`${totalWins}/${analysis.total_rounds}`, "round wins"], [analysis.total_rounds, "rounds"], [analysis.total_matches, "matches"]].forEach(([value, label]) => {
    const item = node("div", "");
    item.append(node("div", "big-stat", String(value)), node("div", "big-stat-label", label));
    stats.append(item);
  });
  card.append(top, stats);
  container.append(card);
}

function addRateRow(card, teamName, summary, opponent = false) {
  const row = node("div", "comparison-team-row");
  const label = node("span", "comparison-team-name", teamName);
  const value = node("span", "comparison-value", `${summary.wins}/${summary.rounds} · ${(summary.win_rate * 100).toFixed(0)}%`);
  const track = node("div", "bar-track");
  const fill = node("div", opponent ? "bar-fill opponent" : "bar-fill");
  fill.style.width = `${Math.max(3, summary.win_rate * 100)}%`;
  track.append(fill);
  row.append(label, value, track);
  card.append(row);
}

function renderComparisons(targetId, comparisons, scope, teamName, opponentName) {
  const container = document.getElementById(targetId);
  container.replaceChildren();
  if (!comparisons.length) {
    container.append(node("p", "empty-state", `No ${scope} appears in both histories, so a direct comparison is not available.`));
    return;
  }
  comparisons.forEach((comparison) => {
    const card = node("article", "comparison-card");
    card.append(node("div", "comparison-card-title", comparison.label));
    addRateRow(card, teamName, comparison.team);
    addRateRow(card, opponentName, comparison.opponent, true);
    if (comparison.sample_note) card.append(node("p", "sample-hint", comparison.sample_note));
    container.append(card);
  });
}

function addPatternSection(parent, title, summaries) {
  const section = node("div", "pattern-section");
  section.append(node("div", "pattern-label", title));
  if (!summaries.length) {
    section.append(node("p", "empty-state", `No ${title.toLowerCase()} available in this sample.`));
  } else {
    summaries.forEach((summary) => {
      const row = node("div", "pattern-row");
      row.append(node("span", "", summary.label), node("span", "", `${summary.wins}/${summary.rounds} · ${(summary.win_rate * 100).toFixed(0)}%`));
      section.append(row);
      section.append(node("p", "pattern-note", summary.sample_note));
    });
  }
  parent.append(section);
}

function renderTeamPatterns(analyses) {
  const container = document.getElementById("team-patterns");
  container.replaceChildren();
  analyses.forEach((analysis) => {
    const card = node("article", "pattern-team");
    card.append(node("h4", "", analysis.team));
    addPatternSection(card, "Agent compositions · round results", analysis.composition_stats);
    addPatternSection(card, "Event tags · tagged round results", analysis.event_tag_stats);
    container.append(card);
  });
}

function renderAnalysis(report) {
  document.getElementById("report-title").textContent = `${report.team_analysis.team} vs ${report.opponent_analysis.team}`;
  const overview = document.getElementById("team-overview");
  overview.replaceChildren();
  addOverviewCard(overview, report.team_analysis);
  addOverviewCard(overview, report.opponent_analysis);
  renderComparisons("map-comparisons", report.map_comparisons, "map", report.team_analysis.team, report.opponent_analysis.team);
  renderComparisons("side-comparisons", report.side_comparisons, "side", report.team_analysis.team, report.opponent_analysis.team);
  renderTeamPatterns([report.team_analysis, report.opponent_analysis]);

  const limitations = document.getElementById("limitations-list");
  limitations.replaceChildren();
  report.limitations.forEach((item) => limitations.append(node("li", "", item)));
  document.getElementById("possibilities").replaceChildren();
  setStatus(aiStatus, "");
  resultsSection.classList.remove("hidden");
  generateButton.disabled = false;
}

analyzeButton.addEventListener("click", async () => {
  analyzeButton.disabled = true;
  generateButton.disabled = true;
  setStatus(appStatus, "Validating CSVs and calculating comparison…");
  try {
    const payload = {
      team_csv: await selectedHistory(teamFile, "team_csv"),
      opponent_csv: await selectedHistory(opponentFile, "opponent_csv"),
    };
    if (!payload.team_csv.trim() || !payload.opponent_csv.trim()) {
      throw new Error("Choose both team CSV files or load the included demo histories first.");
    }
    const report = await requestJson("/api/analyze", payload);
    activeCsv = payload;
    renderAnalysis(report);
    setStatus(appStatus, "Analysis complete. Compare the counts and sample limitations below.", "success");
  } catch (error) {
    setStatus(appStatus, error.message, "error");
    generateButton.disabled = !activeCsv;
  } finally {
    analyzeButton.disabled = false;
  }
});

function renderEvidence(container, evidence) {
  const evidenceList = node("div", "evidence-list");
  evidence.forEach((item) => {
    const evidenceItem = node("div", "evidence-item");
    evidenceItem.append(node("div", "evidence-id", `${item.evidence_id} · ${item.scope} · ${item.label}`));
    evidenceItem.append(node("div", "evidence-observation", item.observation));
    evidenceItem.append(node("div", "evidence-limit", item.sample_note));
    evidenceList.append(evidenceItem);
  });
  container.append(evidenceList);
}

function renderPossibilities(result) {
  const container = document.getElementById("possibilities");
  container.replaceChildren();
  const evidenceById = new Map(result.evidence.map((item) => [item.evidence_id, item]));
  result.possibilities.forEach((possibility) => {
    const card = node("article", "possibility-card");
    const top = node("div", "possibility-top");
    top.append(node("h3", "", possibility.title), node("span", "possibility-badge", "OPTION · NOT A GUARANTEE"));
    card.append(top);
    card.append(node("p", "possibility-text", possibility.possibility));
    card.append(node("p", "possibility-rationale", `Why consider it: ${possibility.rationale}`));
    const citedEvidence = possibility.evidence_ids.map((id) => evidenceById.get(id)).filter(Boolean);
    renderEvidence(card, citedEvidence);
    const caveat = node("div", "possibility-caveat");
    caveat.append(node("p", "", `Limitations: ${possibility.limitations}`));
    caveat.append(node("p", "", `Uncertainty: ${possibility.uncertainty}`));
    card.append(caveat);
    container.append(card);
  });
  container.append(node("p", "coach-note", result.coach_note));
}

generateButton.addEventListener("click", async () => {
  if (!activeCsv) return;
  generateButton.disabled = true;
  document.getElementById("possibilities").replaceChildren();
  setStatus(aiStatus, "Asking the configured AI provider for evidence-linked options…");
  try {
    const result = await requestJson("/api/synthesize", activeCsv);
    renderPossibilities(result);
    setStatus(aiStatus, "Possibilities are ready for coach review.", "success");
  } catch (error) {
    setStatus(aiStatus, error.message, "error");
  } finally {
    generateButton.disabled = false;
  }
});