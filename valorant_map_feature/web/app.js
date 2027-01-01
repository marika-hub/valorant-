const filters = document.querySelector("#filters");
const place = document.querySelector("#place");
const map = document.querySelector("#map");
const findings = document.querySelector("#findings");
const warnings = document.querySelector("#warnings");
const source = document.querySelector("#source");
const sample = document.querySelector("#sample");

let current = null;
let latestRequest = 0;

async function request(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Request failed");
  return body;
}

function showWarnings(messages) {
  warnings.replaceChildren(...messages.map((message) => {
    const item = document.createElement("li");
    item.textContent = message;
    return item;
  }));
}

function select(index) {
  map.select(index);
  findings.querySelectorAll("button").forEach((button, position) => {
    button.setAttribute("aria-pressed", String(position === index));
  });
}

function showMap() {
  map.data = current;
  findings.replaceChildren(...current.annotations.map((annotation, index) => {
    const button = document.createElement("button");
    button.type = "button";
    const title = document.createElement("strong");
    title.textContent = `${index + 1}. ${annotation.label}`;
    const detail = document.createElement("span");
    const confidence = annotation.confidence === null ? "" : ` AI confidence: ${Math.round(annotation.confidence * 100)}%.`;
    const holdSeconds = annotation.facts?.max_hold_seconds;
    const hold = Number.isFinite(holdSeconds) ? ` Observed stationary for ${holdSeconds} seconds.` : "";
    detail.textContent = `${annotation.summary}${hold}${confidence}`;
    button.append(title, detail);
    button.addEventListener("click", () => select(index));
    const item = document.createElement("li");
    item.append(button);
    return item;
  }));
  if (!current.annotations.length) {
    findings.textContent = current.context === "operator_hold"
      ? "No Operator shot position or qualifying stationary angle hold was found."
      : "No matching positions were found.";
  } else {
    select(0);
  }
}

function showSource({ sample: isSample, series, rounds, observations, skipped }) {
  sample.hidden = !isSample;
  const left = Object.entries(skipped).map(([reason, count]) => `${count} × ${reason}`);
  source.textContent = `${observations} positions from ${rounds} rounds (${series} GRID file${series === 1 ? "" : "s"} read).`
    + (left.length ? ` Not used, all files: ${left.join(", ")}.` : "");
}

async function refresh() {
  const id = ++latestRequest;
  const values = new FormData(filters);
  const query = new URLSearchParams();
  for (const name of ["map", "context", "player", "side"]) {
    if (values.get(name)) query.set(name, values.get(name));
  }
  if (values.has("ai")) query.set("ai", "1");
  try {
    const result = await request(`api/analysis?${query}`);
    if (id !== latestRequest) return;
    current = result;
    const player = filters.elements.player;
    const chosen = player.value;
    player.replaceChildren(new Option("All players", ""), ...result.players.map((item) => new Option(item.name, item.id)));
    if (chosen && !result.players.some((item) => item.id === chosen)) {
      refresh();
      return;
    }
    player.value = chosen;
    showMap();
    showSource(result.source);
    showWarnings(result.warnings);
  } catch (error) {
    if (id === latestRequest) showWarnings([error.message]);
  }
}

filters.addEventListener("change", (event) => {
  if (event.target.name === "callouts") {
    map.toggleAttribute("hide-callouts", !event.target.checked);
  } else {
    refresh();
  }
});

map.addEventListener("annotationselect", (event) => select(current.annotations.indexOf(event.detail)));

place.addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = new FormData(place);
  const shown = current;
  try {
    const pin = await request("api/pin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        map: shown.mapId,
        context: shown.context,
        x: Number(values.get("x")),
        y: Number(values.get("y")),
        label: values.get("label"),
      }),
    });
    if (shown !== current) return;
    pin.summary = `Near ${pin.callout}. Entered by hand, not checked against match data.`;
    current.annotations.push(pin);
    showMap();
    select(current.annotations.length - 1);
    showWarnings([]);
  } catch (error) {
    showWarnings([error.message]);
  }
});

try {
  const { maps, aiConfigured } = await request("api/maps");
  filters.elements.map.append(...maps.map((item) => new Option(item.mapName, item.mapId)));
  const wanted = new URLSearchParams(location.search);
  filters.elements.map.value = maps.some((item) => item.mapId === wanted.get("map")) ? wanted.get("map") : "ascent";
  if (wanted.get("context")) filters.elements.context.value = wanted.get("context");
  filters.elements.ai.disabled = !aiConfigured;
  filters.elements.ai.parentElement.title = aiConfigured ? "" : "Set the MATCHPREP_AI_* variables to enable";
  await refresh();
} catch (error) {
  showWarnings([error.message]);
}
