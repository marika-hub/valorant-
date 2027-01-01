"use strict";

const teamFile = document.getElementById("team-file");
const opponentFile = document.getElementById("opponent-file");
const teamChoice = document.getElementById("team-choice");
const opponentChoice = document.getElementById("opponent-choice");
const gridTeamChoice = document.getElementById("grid-team-choice");
const gridOpponentChoice = document.getElementById("grid-opponent-choice");
const teamFileName = document.getElementById("team-file-name");
const opponentFileName = document.getElementById("opponent-file-name");
const appStatus = document.getElementById("app-status");
const aiStatus = document.getElementById("ai-status");
const analyzeButton = document.getElementById("analyze-button");
const generateButton = document.getElementById("generate-button");
const aiConclusion = document.getElementById("ai-conclusion");
const coachChat = document.getElementById("coach-chat");
const coachChatForm = document.getElementById("coach-chat-form");
const coachQuestion = document.getElementById("coach-question");
const coachSendButton = document.getElementById("coach-send-button");
const coachChatStatus = document.getElementById("coach-chat-status");
const resultsSection = document.getElementById("results");
const gridAnalyzeButton = document.getElementById("grid-analyze-button");
const gridResultsSection = document.getElementById("grid-results");
const gridStatus = document.getElementById("grid-status");
const gridPositionMapChoice = document.getElementById("grid-position-map-choice");
const gridPositionTeamChoice = document.getElementById("grid-position-team-choice");
const gridPositionMapFrame = document.getElementById("grid-position-map-frame");
const gridPositionMapImage = document.getElementById("grid-position-map-image");
const gridPositionMapOverlay = document.getElementById("grid-position-map-overlay");
const gridPositionStatus = document.getElementById("grid-position-status");
const gridPositionTeamLabel = document.getElementById("grid-position-team-label");

const GRID_MAP_CATALOG_URL = "https://raw.githubusercontent.com/marika-hub/valorant-/main/valorant_map_feature/maps.json";
const GRID_MAP_IMAGE_BASE_URL = "https://raw.githubusercontent.com/marika-hub/valorant-/main/valorant_map_feature/web/maps";

let teamCatalog = [];
let gridTeamCatalog = [];
let activeCsv = null;
let activeChatMessages = [];
let gridMapCatalogPromise = null;
let activePositionMaps = [];
let activePositionTeams = [];
let positionMapRenderRequest = 0;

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
  label.textContent = file ? file.name : fallback;
}

async function selectedHistory(input, choice) {
  const file = input.files && input.files[0];
  if (file) return file.text();
  if (!choice.value) return "";
  const savedHistory = await requestJson(`/api/teams/${encodeURIComponent(choice.value)}`);
  return savedHistory.team_csv;
}

function savedHistoryLabel(choice) {
  const team = teamCatalog.find((item) => item.id === choice.value);
  return team ? `Saved history · ${team.name}` : "Choose a .csv file";
}

function invalidateAnalysis() {
  activeCsv = null;
  generateButton.disabled = true;
  coachSendButton.disabled = true;
  activeChatMessages = [];
  aiConclusion.replaceChildren();
  aiConclusion.classList.add("hidden");
  document.getElementById("possibilities").replaceChildren();
  document.getElementById("coach-messages").replaceChildren();
  coachChat.classList.add("hidden");
  setStatus(coachChatStatus, "");
  if (!resultsSection.classList.contains("hidden")) {
    setStatus(appStatus, "Team histories changed. Analyze again before generating coaching possibilities.");
  }
}

function selectDemoMatchup() {
  const cloud9 = teamCatalog.find((team) => team.name.toLowerCase() === "cloud9") || teamCatalog[0];
  const sentinels = teamCatalog.find((team) => team.name.toLowerCase() === "sentinels");
  const otherTeam = teamCatalog.find((team) => team.id !== cloud9?.id);
  teamChoice.value = cloud9 ? cloud9.id : "";
  opponentChoice.value = sentinels?.id || otherTeam?.id || "";
  teamFile.value = "";
  opponentFile.value = "";
  setFileLabel(teamFile, teamFileName, savedHistoryLabel(teamChoice));
  setFileLabel(opponentFile, opponentFileName, savedHistoryLabel(opponentChoice));
  invalidateAnalysis();
  setStatus(appStatus, "Demo teams selected. Click Analyze match history when you're ready.", "success");
}

async function loadTeamCatalog() {
  teamChoice.disabled = true;
  opponentChoice.disabled = true;
  try {
    const response = await requestJson("/api/teams");
    teamCatalog = Array.isArray(response.teams) ? response.teams : [];
    [teamChoice, opponentChoice].forEach((choice) => {
      choice.replaceChildren();
      const placeholder = node("option", "", teamCatalog.length ? "Choose a saved team" : "No saved teams available");
      placeholder.value = "";
      choice.append(placeholder);
      teamCatalog.forEach((team) => {
        const option = node("option", "", `${team.name} · ${team.match_count} matches · ${team.round_count} rounds`);
        option.value = team.id;
        choice.append(option);
      });
    });
    teamChoice.disabled = !teamCatalog.length;
    opponentChoice.disabled = !teamCatalog.length;
    selectDemoMatchup();
  } catch (error) {
    teamChoice.replaceChildren(node("option", "", "Saved teams unavailable"));
    opponentChoice.replaceChildren(node("option", "", "Saved teams unavailable"));
    setStatus(appStatus, error.message, "error");
  }
}

document.getElementById("load-samples").addEventListener("click", selectDemoMatchup);

function handleFileChange(input, label, choice) {
  if (input.files && input.files[0]) choice.value = "";
  setFileLabel(input, label, savedHistoryLabel(choice));
  invalidateAnalysis();
}

function handleChoiceChange(choice, input, label) {
  input.value = "";
  setFileLabel(input, label, savedHistoryLabel(choice));
  invalidateAnalysis();
}

teamFile.addEventListener("change", () => handleFileChange(teamFile, teamFileName, teamChoice));
opponentFile.addEventListener("change", () => handleFileChange(opponentFile, opponentFileName, opponentChoice));
teamChoice.addEventListener("change", () => handleChoiceChange(teamChoice, teamFile, teamFileName));
opponentChoice.addEventListener("change", () => handleChoiceChange(opponentChoice, opponentFile, opponentFileName));
loadTeamCatalog();

async function loadGridCatalog() {
  gridTeamChoice.disabled = true;
  gridOpponentChoice.disabled = true;
  gridAnalyzeButton.disabled = true;
  try {
    const response = await requestJson("/api/grid/teams");
    gridTeamCatalog = Array.isArray(response.teams) ? response.teams : [];
    [gridTeamChoice, gridOpponentChoice].forEach((choice) => {
      choice.replaceChildren();
      const placeholder = node("option", "", gridTeamCatalog.length ? "Choose a GRID team" : "No valid GRID teams found");
      placeholder.value = "";
      choice.append(placeholder);
      gridTeamCatalog.forEach((team) => {
        const option = node("option", "", `${team.name} · ${team.game_count} maps`);
        option.value = team.id;
        choice.append(option);
      });
    });
    gridTeamChoice.disabled = gridTeamCatalog.length < 2;
    gridOpponentChoice.disabled = gridTeamCatalog.length < 2;
    setStatus(
      gridStatus,
      gridTeamCatalog.length > 1
        ? "Local GRID teams loaded."
        : (gridTeamCatalog.length === 1 ? "Only one team has usable GRID maps. Choose two teams to compare." : "No completed VALORANT maps were found."),
    );
  } catch (error) {
    gridTeamChoice.replaceChildren(node("option", "", "Local GRID data unavailable"));
    gridOpponentChoice.replaceChildren(node("option", "", "Local GRID data unavailable"));
    setStatus(gridStatus, error.message, "error");
  }
}

loadGridCatalog();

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
  renderComparisons("composition-comparisons", report.composition_comparisons, "composition", report.team_analysis.team, report.opponent_analysis.team);
  renderComparisons("tag-comparisons", report.event_tag_comparisons, "event tag", report.team_analysis.team, report.opponent_analysis.team);
  renderTeamPatterns([report.team_analysis, report.opponent_analysis]);

  const limitations = document.getElementById("limitations-list");
  limitations.replaceChildren();
  report.limitations.forEach((item) => limitations.append(node("li", "", item)));
  document.getElementById("possibilities").replaceChildren();
  setStatus(aiStatus, "");
  resultsSection.classList.remove("hidden");
  generateButton.disabled = false;
}

function addGridOverviewCard(container, name, games, wins, roundsFor, roundsAgainst) {
  const card = node("article", "team-card");
  const top = node("div", "team-card-top");
  top.append(node("h3", "", name), node("span", "team-card-meta", `${games} valid map games`));
  const stats = node("div", "team-card-stats");
  [[`${wins}/${games}`, "map wins"], [`${games - wins}`, "map losses"], [`${roundsFor}–${roundsAgainst}`, "round score"]].forEach(([value, label]) => {
    const item = node("div", "");
    item.append(node("div", "big-stat", value), node("div", "big-stat-label", label));
    stats.append(item);
  });
  card.append(top, stats);
  container.append(card);
}

function addGridRateRow(card, teamName, summary, opponent = false) {
  const row = node("div", "comparison-team-row");
  const label = node("span", "comparison-team-name", teamName);
  const value = node("span", "comparison-value", `${summary.wins}/${summary.games} maps · ${(summary.win_rate * 100).toFixed(0)}%`);
  const track = node("div", "bar-track");
  const fill = node("div", opponent ? "bar-fill opponent" : "bar-fill");
  fill.style.width = `${Math.max(3, summary.win_rate * 100)}%`;
  track.append(fill);
  row.append(label, value, track);
  card.append(row);
}

function renderGridComparisons(targetId, comparisons, scope, teamName, opponentName) {
  const container = document.getElementById(targetId);
  container.replaceChildren();
  if (!comparisons.length) {
    container.append(node("p", "empty-state", `No shared ${scope} appears in both teams' valid GRID history.`));
    return;
  }
  comparisons.forEach((comparison) => {
    const card = node("article", "comparison-card");
    card.append(node("div", "comparison-card-title", comparison.label));
    addGridRateRow(card, teamName, comparison.team);
    addGridRateRow(card, opponentName, comparison.opponent, true);
    card.append(node(
      "p",
      "sample-hint",
      `Round scores: ${teamName} ${comparison.team.rounds_for}–${comparison.team.rounds_against}; ${opponentName} ${comparison.opponent.rounds_for}–${comparison.opponent.rounds_against}.`,
    ));
    card.append(node("p", "sample-hint", comparison.sample_note));
    container.append(card);
  });
}

function renderGridEventSummary(container, summary) {
  const card = node("article", "event-team-card");
  card.append(node("h4", "", summary.team));
  const metrics = [
    ["Rounds with a result", `${summary.round_wins}/${summary.rounds_recorded} · ${(summary.round_win_rate * 100).toFixed(0)}%`],
    ["Attack", `${summary.attack_wins}/${summary.attack_rounds} · ${(summary.attack_win_rate * 100).toFixed(0)}%`],
    ["Defense", `${summary.defense_wins}/${summary.defense_rounds} · ${(summary.defense_win_rate * 100).toFixed(0)}%`],
    ["Pistol rounds (1 & 13)", `${summary.pistol_wins}/${summary.pistol_rounds} · ${(summary.pistol_win_rate * 100).toFixed(0)}%`],
    ["First kills", `${summary.opening_kills} · ${(summary.opening_kill_conversion * 100).toFixed(0)}% conversion`],
    ["Kills / deaths", `${summary.kills} / ${summary.deaths}`],
    ["Damage events", `${summary.damage_events} enemy · ${summary.team_damage_events} teammate · ${summary.self_damage_events} self`],
    ["Plant / defuse / explode", `${summary.plants} / ${summary.defuses} / ${summary.spike_explosions}`],
    ["Defuse starts / stops", `${summary.defuse_attempts} / ${summary.defuse_stops}`],
    ["Orbs / item pickups / drops", `${summary.ultimate_orbs} / ${summary.items_picked_up} / ${summary.items_dropped}`],
    ["Average starting loadout", summary.loadout_rounds ? `${summary.average_starting_loadout.toLocaleString()} · ${summary.loadout_rounds} rounds` : "No loadout samples"],
    ["Feed-linked ability samples", `${summary.in_grid_supplement_casts} / ${summary.ability_casts} GRID ability events`],
    ["Team kills", summary.team_kills],
  ];
  const grid = node("div", "event-stat-grid");
  metrics.forEach(([label, value]) => {
    const item = node("div", "event-stat");
    item.append(node("span", "event-stat-label", label), node("strong", "event-stat-value", value));
    grid.append(item);
  });
  card.append(grid);
  if (summary.round_win_types.length) {
    const wins = summary.round_win_types.map((item) => `${item.label}: ${item.count}`).join(" · ");
    card.append(node("p", "pattern-note", `Recorded round win types: ${wins}`));
  }
  container.append(card);
}

function renderGridAbilityUsage(container, summary) {
  const card = node("article", "event-team-card");
  card.append(node("h4", "", `${summary.team} · ${summary.ability_casts} GRID casts`));
  const usage = summary.agent_ability_usage.length ? summary.agent_ability_usage : summary.ability_usage;
  if (!usage.length) {
    card.append(node("p", "empty-state", "No ability events were recorded for these selected maps."));
  } else {
    const list = node("div", "event-count-list");
    usage.slice(0, 8).forEach((item) => {
      const row = node("div", "event-count-row");
      row.append(node("span", "", item.label), node("strong", "", `${item.count} casts`));
      list.append(row);
    });
    card.append(list);
  }
  card.append(node(
    "p",
    "pattern-note",
    `Ability start locations: ${summary.quality_ok_positions} could be placed on a map out of ${summary.supplement_casts} recorded casts; ${summary.unmapped_positions} could not be placed.`,
  ));
  container.append(card);
}

function renderGridScoutingSignals(container, signals) {
  container.replaceChildren();
  if (!signals.length) {
    container.append(node("p", "empty-state", "No timestamped event signals were available for the selected teams."));
    return;
  }
  signals.forEach((signal) => {
    const card = node("article", "event-team-card");
    card.append(node("h4", "", signal.team));
    const timing = signal.median_contact_to_first_cast_seconds;
    const timingText = timing === null
      ? "Not enough timestamped rounds"
      : `${Math.abs(timing).toFixed(2)}s ${timing < 0 ? "before" : "after"} contact · ${signal.contact_and_cast_rounds} rounds`;
    const tradeRate = signal.untraded_death_rate === null
      ? "n/a"
      : `${(signal.untraded_death_rate * 100).toFixed(0)}%`;
    const metrics = [
      ["First cast vs contact", timingText],
      ["Trade window", `${signal.traded_deaths} traded · ${signal.untraded_deaths}/${signal.timestamped_deaths} untraded (${tradeRate})`],
      ["Casts before contact", signal.casts_before_contact],
    ];
    const grid = node("div", "event-stat-grid");
    metrics.forEach(([label, value]) => {
      const item = node("div", "event-stat");
      item.append(node("span", "event-stat-label", label), node("strong", "event-stat-value", String(value)));
      grid.append(item);
    });
    card.append(grid);

    card.append(node("div", "pattern-label scouting-signal-label", "Similar ability casts"));
    if (!signal.ability_fingerprints.length) {
      card.append(node("p", "empty-state", "No similar ability casts were found in the selected matches."));
    } else {
      const fingerprints = node("div", "event-count-list");
      signal.ability_fingerprints.forEach((fingerprint) => {
        fingerprints.append(node(
          "p",
          "scouting-signal-row",
          `${fingerprint.map_name} · ${fingerprint.agent} ${fingerprint.ability} · from ${fingerprint.origin_cell} · aimed ${fingerprint.aim_sector} · ${fingerprint.movement} · seen ${fingerprint.casts} times across ${fingerprint.players} players`,
        ));
      });
      card.append(fingerprints);
    }

    card.append(node("div", "pattern-label scouting-signal-label", "Deaths not followed by a teammate's kill"));
    if (!signal.untraded_hotspots.length) {
      card.append(node("p", "empty-state", "No locations for these deaths could be placed on the map."));
    } else {
      const hotspots = node("div", "event-count-list");
      signal.untraded_hotspots.forEach((hotspot) => {
        hotspots.append(node(
          "p",
          "scouting-signal-row",
          `${hotspot.map_name} · ${hotspot.cell} · ${hotspot.deaths} deaths in ${hotspot.rounds} rounds`,
        ));
      });
      card.append(hotspots);
    }
    container.append(card);
  });
}

function renderGridUtilityGrids(container, grids, teamName, opponentName) {
  container.replaceChildren();
  if (!grids.length) {
    container.append(node("p", "empty-state", "No ability start locations could be placed on these maps."));
    return;
  }
  grids.forEach((grid) => {
    const card = node("article", "utility-map-card");
    card.append(node("h4", "", grid.map_name));
    card.append(node("p", "pattern-note", `${teamName}: ${grid.team_samples} samples · ${opponentName}: ${grid.opponent_samples} samples`));
    const cells = node("div", "utility-cell-grid");
    const maximum = Math.max(1, ...grid.team_cells, ...grid.opponent_cells);
    grid.team_cells.forEach((teamCount, index) => {
      const opponentCount = grid.opponent_cells[index] || 0;
      const cell = node("div", "utility-cell", `${teamCount} / ${opponentCount}`);
      cell.setAttribute("role", "gridcell");
      cell.setAttribute("aria-label", `Zone ${index + 1}: ${teamName} ${teamCount}, ${opponentName} ${opponentCount}`);
      const intensity = Math.min(0.55, Math.max(teamCount, opponentCount) / maximum * 0.55);
      cell.style.backgroundColor = `rgba(116, 230, 210, ${intensity})`;
      cells.append(cell);
    });
    card.append(cells);
    card.append(node("p", "pattern-note", "Numbers show your team's / the opponent's ability uses from each box."));
    container.append(card);
  });
}

async function loadGridMapCatalog() {
  if (!gridMapCatalogPromise) {
    gridMapCatalogPromise = fetch(GRID_MAP_CATALOG_URL).then(async (response) => {
      if (!response.ok) throw new Error(`Map calibration request failed (${response.status}).`);
      const catalog = await response.json();
      if (!Array.isArray(catalog.maps)) throw new Error("Map calibration data is unavailable.");
      return catalog.maps;
    });
  }
  try {
    return await gridMapCatalogPromise;
  } catch (error) {
    gridMapCatalogPromise = null;
    throw error;
  }
}

async function renderCurrentGridPositionMap() {
  const request = ++positionMapRenderRequest;
  const mapName = gridPositionMapChoice.value;
  const teamName = gridPositionTeamChoice.value;
  const positionMap = activePositionMaps.find((item) => item.map_name === mapName);
  gridPositionMapOverlay.replaceChildren();
  gridPositionMapFrame.classList.add("hidden");
  if (!positionMap || !teamName) return;

  try {
    const mapCatalog = await loadGridMapCatalog();
    if (request !== positionMapRenderRequest) return;
    const mapDefinition = mapCatalog.find((item) => item.name.toLowerCase() === mapName.toLowerCase());
    if (!mapDefinition) throw new Error(`No calibrated map image is available for ${mapName}.`);

    const hotspots = positionMap.hotspots.filter((item) => item.team === teamName && item.rounds >= 2);
    gridPositionMapImage.alt = `${mapName} map with repeated position hotspots for ${teamName}`;
    gridPositionMapImage.onerror = () => {
      if (request === positionMapRenderRequest) {
        setStatus(gridPositionStatus, `The ${mapName} map image could not be loaded. Check your internet connection.`, "error");
      }
    };
    gridPositionMapImage.src = `${GRID_MAP_IMAGE_BASE_URL}/${encodeURIComponent(mapDefinition.id)}.png`;
    gridPositionMapOverlay.setAttribute("aria-label", `${mapName} repeated player-position hotspots for ${teamName}`);
    gridPositionTeamLabel.textContent = teamName;
    gridPositionMapFrame.classList.remove("hidden");

    if (!hotspots.length) {
      setStatus(gridPositionStatus, `No player spot for ${teamName} appeared in multiple rounds on ${mapName}.`);
      return;
    }
    setStatus(gridPositionStatus, `Showing ${hotspots.length} repeated player spots for ${teamName} on ${mapName}.`);
    hotspots.forEach((hotspot) => {
      const x = Number(mapDefinition.x_multiplier) * hotspot.x + Number(mapDefinition.x_offset);
      const y = Number(mapDefinition.y_multiplier) * hotspot.y + Number(mapDefinition.y_offset);
      if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 1 || y < 0 || y > 1) return;
      const radius = Math.min(37, 15 + hotspot.rounds * 2);
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", String(x * 1000));
      circle.setAttribute("cy", String(y * 1000));
      circle.setAttribute("r", String(radius));
      circle.setAttribute("fill", "#74e6d2");
      circle.setAttribute("fill-opacity", "0.82");
      const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
      title.textContent = `${hotspot.rounds} rounds · ${hotspot.players} players · ${hotspot.appearances} player-round visits`;
      circle.append(title);
      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", String(x * 1000));
      label.setAttribute("y", String(y * 1000));
      label.textContent = String(hotspot.rounds);
      gridPositionMapOverlay.append(circle, label);
    });
  } catch (error) {
    if (request !== positionMapRenderRequest) return;
    setStatus(gridPositionStatus, `Map view unavailable: ${error.message}`, "error");
  }
}

function renderGridPositionMaps(positionMaps, teamName, opponentName) {
  activePositionMaps = Array.isArray(positionMaps) ? positionMaps : [];
  activePositionTeams = [teamName, opponentName];
  gridPositionMapChoice.replaceChildren();
  gridPositionTeamChoice.replaceChildren();
  activePositionMaps.forEach((positionMap) => {
    const option = node("option", "", positionMap.map_name);
    option.value = positionMap.map_name;
    gridPositionMapChoice.append(option);
  });
  activePositionTeams.forEach((name) => {
    const option = node("option", "", name);
    option.value = name;
    gridPositionTeamChoice.append(option);
  });
  if (!activePositionMaps.length) {
    gridPositionMapFrame.classList.add("hidden");
    setStatus(gridPositionStatus, "No player locations were recorded for these teams.");
    return;
  }
  gridPositionMapChoice.value = activePositionMaps[0].map_name;
  gridPositionTeamChoice.value = teamName;
  renderCurrentGridPositionMap();
}

gridPositionMapChoice.addEventListener("change", renderCurrentGridPositionMap);
gridPositionTeamChoice.addEventListener("change", renderCurrentGridPositionMap);

function renderGridAnalysis(report) {
  document.getElementById("grid-report-title").textContent = `${report.team} vs ${report.opponent}`;
  const overview = document.getElementById("grid-team-overview");
  overview.replaceChildren();
  addGridOverviewCard(
    overview,
    report.team,
    report.team_games,
    report.team_wins,
    report.team_rounds_for,
    report.team_rounds_against,
  );
  addGridOverviewCard(
    overview,
    report.opponent,
    report.opponent_games,
    report.opponent_wins,
    report.opponent_rounds_for,
    report.opponent_rounds_against,
  );
  renderGridComparisons("grid-map-comparisons", report.map_comparisons, "map", report.team, report.opponent);
  renderGridComparisons("grid-composition-comparisons", report.composition_comparisons, "agent composition", report.team, report.opponent);
  renderGridComparisons("grid-agent-comparisons", report.agent_comparisons, "agent", report.team, report.opponent);
  renderGridComparisons("grid-patch-comparisons", report.patch_comparisons, "patch", report.team, report.opponent);
  renderGridComparisons("grid-event-comparisons", report.event_comparisons, "event and stage", report.team, report.opponent);
  const eventPanels = document.getElementById("grid-event-team-panels");
  eventPanels.replaceChildren();
  renderGridEventSummary(eventPanels, report.team_events);
  renderGridEventSummary(eventPanels, report.opponent_events);
  const abilityPanels = document.getElementById("grid-ability-comparisons");
  abilityPanels.replaceChildren();
  renderGridAbilityUsage(abilityPanels, report.team_events);
  renderGridAbilityUsage(abilityPanels, report.opponent_events);
  renderGridScoutingSignals(document.getElementById("grid-scouting-signals"), report.scouting_signals || []);
  renderGridUtilityGrids(document.getElementById("grid-utility-grids"), report.utility_grids, report.team, report.opponent);
  renderGridPositionMaps(report.position_maps, report.team, report.opponent);
  const limitations = document.getElementById("grid-limitations-list");
  limitations.replaceChildren();
  report.limitations.forEach((item) => limitations.append(node("li", "", item)));
  gridResultsSection.classList.remove("hidden");
}

analyzeButton.addEventListener("click", async () => {
  analyzeButton.disabled = true;
  generateButton.disabled = true;
  setStatus(appStatus, "Validating CSVs and calculating comparison…");
  try {
    const payload = {
      team_csv: await selectedHistory(teamFile, teamChoice),
      opponent_csv: await selectedHistory(opponentFile, opponentChoice),
    };
    if (!payload.team_csv.trim() || !payload.opponent_csv.trim()) {
      throw new Error("Choose a saved history or upload a CSV for each team.");
    }
    if (!teamFile.files?.length && !opponentFile.files?.length && teamChoice.value === opponentChoice.value) {
      throw new Error("Choose two different saved teams to compare.");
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

gridAnalyzeButton.addEventListener("click", async () => {
  gridAnalyzeButton.disabled = true;
  setStatus(gridStatus, "Streaming the selected teams’ GRID feeds and calculating team-level patterns…");
  try {
    if (!gridTeamChoice.value || !gridOpponentChoice.value) {
      throw new Error("Choose a GRID team and an opponent.");
    }
    if (gridTeamChoice.value === gridOpponentChoice.value) {
      throw new Error("Choose two different GRID teams.");
    }
    const report = await requestJson("/api/grid/analyze", {
      team_id: gridTeamChoice.value,
      opponent_id: gridOpponentChoice.value,
    });
    renderGridAnalysis(report);
    setStatus(gridStatus, "Expanded local GRID scouting complete. These data are not sent to Gemini.", "success");
  } catch (error) {
    setStatus(gridStatus, error.message, "error");
  } finally {
    gridAnalyzeButton.disabled = !gridTeamChoice.value || !gridOpponentChoice.value;
  }
});

gridTeamChoice.addEventListener("change", () => {
  gridResultsSection.classList.add("hidden");
  gridAnalyzeButton.disabled = !gridTeamChoice.value || !gridOpponentChoice.value;
});
gridOpponentChoice.addEventListener("change", () => {
  gridResultsSection.classList.add("hidden");
  gridAnalyzeButton.disabled = !gridTeamChoice.value || !gridOpponentChoice.value;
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
    top.append(node("h3", "", possibility.title), node("span", "possibility-badge", "IDEA · NOT A PROMISE"));
    card.append(top);
    card.append(node("p", "possibility-text", possibility.possibility));
    card.append(node("p", "possibility-rationale", `Why consider it: ${possibility.rationale}`));
    const citedEvidence = possibility.evidence_ids.map((id) => evidenceById.get(id)).filter(Boolean);
    renderEvidence(card, citedEvidence);
    const caveat = node("div", "possibility-caveat");
    caveat.append(node("p", "", `What this sample can't show: ${possibility.limitations}`));
    caveat.append(node("p", "", `What is still unknown: ${possibility.uncertainty}`));
    card.append(caveat);
    container.append(card);
  });
  container.append(node("p", "coach-note", result.coach_note));
}

function renderConclusion(result) {
  aiConclusion.replaceChildren();
  const card = node("article", "conclusion-card");
  card.append(node("div", "eyebrow", "MATCHUP CONCLUSION"));
  card.append(node("p", "conclusion-summary", result.conclusion));
  const evidenceById = new Map(result.evidence.map((item) => [item.evidence_id, item]));
  renderEvidence(
    card,
    result.conclusion_evidence_ids.map((id) => evidenceById.get(id)).filter(Boolean),
  );
  aiConclusion.append(card);
  aiConclusion.classList.remove("hidden");
}

function renderCoachMessages(messages) {
  const container = document.getElementById("coach-messages");
  container.replaceChildren();
  messages.forEach((message) => {
    const bubble = node("article", `coach-message ${message.role}`);
    bubble.append(node("div", "chat-speaker", message.role === "assistant" ? "COACH AI" : "YOU"));
    bubble.append(node("p", "chat-message-text", message.content));
    if (message.evidence_ids && message.evidence_ids.length) {
      bubble.append(node("div", "chat-citations", `Evidence: ${message.evidence_ids.join(" · ")}`));
    }
    container.append(bubble);
  });
  container.scrollTop = container.scrollHeight;
}

generateButton.addEventListener("click", async () => {
  if (!activeCsv) return;
  generateButton.disabled = true;
  document.getElementById("possibilities").replaceChildren();
  setStatus(aiStatus, "Asking AI to review the match stats…");
  try {
    const result = await requestJson("/api/synthesize", activeCsv);
    activeChatMessages = [];
    renderConclusion(result);
    renderPossibilities(result);
    renderCoachMessages(activeChatMessages);
    coachChat.classList.remove("hidden");
    coachSendButton.disabled = false;
    setStatus(coachChatStatus, "Ask a follow-up about the conclusion or its evidence.");
    setStatus(aiStatus, "Possibilities are ready for coach review.", "success");
  } catch (error) {
    setStatus(aiStatus, error.message, "error");
  } finally {
    generateButton.disabled = false;
  }
});

coachChatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = coachQuestion.value.trim();
  if (!activeCsv || !question) return;
  coachSendButton.disabled = true;
  setStatus(coachChatStatus, "Checking your question against the match report…");
  try {
    const result = await requestJson("/api/chat", {
      ...activeCsv,
      question,
      history: activeChatMessages.map(({ role, content }) => ({ role, content })),
    });
    activeChatMessages.push(
      { role: "user", content: question },
      { role: "assistant", content: result.answer, evidence_ids: result.evidence_ids },
    );
    activeChatMessages = activeChatMessages.slice(-16);
    renderCoachMessages(activeChatMessages);
    coachQuestion.value = "";
    setStatus(coachChatStatus, "Answer ready. Check the linked stats and how many rounds they cover.", "success");
  } catch (error) {
    setStatus(coachChatStatus, error.message, "error");
  } finally {
    coachSendButton.disabled = false;
  }
});