const SVG = "http://www.w3.org/2000/svg";
const SIZE = 1000;
const LABEL_HEIGHT = 23;
const PIN_SIZE = 32;
const REGION_COLORS = { A: "#ff4655", B: "#2dd4bf", C: "#f5b942" };
const OTHER_COLOR = "#a9b8bd";

const STYLE = `
  :host { display: block; font: 14px/1.4 "Segoe UI", system-ui, sans-serif; color: #ece8e1; }
  svg { display: block; width: 100%; height: auto; background: #0f1923; }
  .callout rect { fill: #0f1923; fill-opacity: .92; stroke-width: 2; }
  .callout text { fill: #ece8e1; font-size: 14px; font-weight: 700; text-anchor: middle; dominant-baseline: central; }
  .callout { pointer-events: none; }
  :host([hide-callouts]) .callout { display: none; }
  .area { fill: #ffe14d; fill-opacity: .25; stroke: #ffe14d; stroke-width: 2; }
  .angle { fill: #ffe14d; fill-opacity: .2; stroke: #ffe14d; stroke-width: 2; stroke-linejoin: round; pointer-events: none; }
  .path { stroke: #ffe14d; stroke-width: 4; stroke-dasharray: 12 8; fill: none; }
  .start { fill: #0f1923; stroke: #ffe14d; stroke-width: 4; }
  .pin { cursor: pointer; outline: none; }
  .pin .dot { fill: #ffe14d; stroke: #0f1923; stroke-width: 3; }
  .pin text { fill: #0f1923; font-size: 17px; font-weight: 800; text-anchor: middle; dominant-baseline: central; }
  .pin .halo { fill: none; stroke: #ffe14d; stroke-width: 3; opacity: 0; }
  .pin:focus-visible .dot { stroke: #fff; stroke-width: 5; }
  .pin.selected .halo { opacity: 1; animation: pulse 1.4s ease-out infinite; }
  .pin.selected .dot { fill: #fff; }
  @keyframes pulse { from { r: 16px; opacity: 1; } to { r: 44px; opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { .pin.selected .halo { animation: none; r: 24px; } }
`;

function element(name, attributes = {}, text) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function checkPoint(point) {
  const valid = (value) => Number.isFinite(value) && value >= 0 && value <= 1;
  if (!valid(point.x) || !valid(point.y)) {
    throw new RangeError("map coordinates must be normalized between 0 and 1");
  }
}

function placeLabels(callouts, pinPoints) {
  const labels = callouts.map((callout) => {
    checkPoint(callout);
    const width = callout.label.length * 8 + 16;
    const inside = (value, half) => Math.min(SIZE - half - 2, Math.max(half + 2, value));
    return { ...callout, width, cx: inside(callout.x * SIZE, width / 2), cy: inside(callout.y * SIZE, LABEL_HEIGHT / 2) };
  });
  const obstacles = pinPoints.map((point) => ({ cx: point.x * SIZE, cy: point.y * SIZE }));
  // Labels must not overlap each other or hide under a pin: move them apart vertically.
  for (let pass = 0; pass < 60; pass += 1) {
    let moved = false;
    for (const label of labels) {
      for (const pin of obstacles) {
        const overlapX = (label.width + PIN_SIZE) / 2 - Math.abs(label.cx - pin.cx);
        const overlapY = (LABEL_HEIGHT + PIN_SIZE) / 2 + 2 - Math.abs(label.cy - pin.cy);
        if (overlapX > 0 && overlapY > 0.1) {
          label.cy += label.cy < pin.cy ? -overlapY : overlapY;
          moved = true;
        }
      }
    }
    for (let i = 0; i < labels.length; i += 1) {
      for (let j = i + 1; j < labels.length; j += 1) {
        const [a, b] = [labels[i], labels[j]];
        const overlapX = (a.width + b.width) / 2 + 3 - Math.abs(a.cx - b.cx);
        const overlapY = LABEL_HEIGHT + 3 - Math.abs(a.cy - b.cy);
        if (overlapX > 0 && overlapY > 0.1) {
          const direction = a.cy <= b.cy ? 1 : -1;
          a.cy -= (direction * overlapY) / 2;
          b.cy += (direction * overlapY) / 2;
          moved = true;
        }
      }
    }
    if (!moved) break;
  }
  return labels;
}

/**
 * Shows a Valorant map with callouts and highlighted positions.
 *
 * Set `data` to the JSON returned by /api/analysis. Fires `annotationselect`
 * with the annotation in `event.detail` when a pin is chosen.
 */
class ValorantMapOverlay extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.pins = [];
  }

  set data(value) {
    this.render(value);
  }

  select(index) {
    this.pins.forEach((pin, position) => pin.classList.toggle("selected", position === index));
  }

  render(data) {
    if (!data || typeof data.mapId !== "string" || typeof data.imageUrl !== "string") {
      throw new TypeError("mapId and imageUrl are required");
    }
    if (!Array.isArray(data.annotations)) {
      throw new TypeError("annotations must be an array");
    }

    const style = document.createElement("style");
    style.textContent = STYLE;
    const svg = element("svg", {
      viewBox: `0 0 ${SIZE} ${SIZE}`,
      role: "group",
      "aria-label": `${data.mapName || data.mapId} map`,
    });
    svg.append(element("image", { href: data.imageUrl, width: SIZE, height: SIZE }));

    const areas = element("g");
    const pins = element("g");
    this.pins = data.annotations.map((annotation, index) => {
      checkPoint(annotation);
      const [x, y] = [annotation.x * SIZE, annotation.y * SIZE];
      if (annotation.radius) areas.append(element("circle", { class: "area", cx: x, cy: y, r: annotation.radius * SIZE }));
      if (Number.isFinite(annotation.direction)) {
        const angle = (annotation.direction * Math.PI) / 180;
        const spread = ((Number.isFinite(annotation.spread) ? annotation.spread : 8) * Math.PI) / 180;
        const length = 100;
        const left = angle - spread;
        const right = angle + spread;
        const firstX = x + Math.cos(left) * length;
        const firstY = y + Math.sin(left) * length;
        const secondX = x + Math.cos(right) * length;
        const secondY = y + Math.sin(right) * length;
        areas.append(element("path", {
          class: "angle",
          d: `M ${x} ${y} L ${firstX} ${firstY} A ${length} ${length} 0 0 1 ${secondX} ${secondY} Z`,
        }));
      }
      if (annotation.path?.length > 1) {
        annotation.path.forEach(checkPoint);
        const points = annotation.path.map((point) => `${point.x * SIZE},${point.y * SIZE}`).join(" ");
        areas.append(element("polyline", { class: "path", points }));
        areas.append(element("circle", {
          class: "start", cx: annotation.path[0].x * SIZE, cy: annotation.path[0].y * SIZE, r: 9,
        }));
      }
      const label = String(annotation.label || `Position ${index + 1}`);
      const pin = element("g", {
        class: "pin", tabindex: 0, role: "button", "aria-label": `${index + 1}: ${label}`,
        transform: `translate(${x} ${y})`,
      });
      pin.append(
        element("title", {}, label),
        element("circle", { class: "halo", r: 16 }),
        element("circle", { class: "dot", r: 15 }),
        element("text", {}, String(index + 1)),
      );
      const choose = () => {
        this.select(index);
        this.dispatchEvent(new CustomEvent("annotationselect", { bubbles: true, composed: true, detail: annotation }));
      };
      pin.addEventListener("click", choose);
      pin.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose();
        }
      });
      pins.append(pin);
      return pin;
    });

    const callouts = element("g");
    const pinPoints = data.annotations.flatMap((annotation) => [annotation, ...(annotation.path || [])]);
    for (const label of placeLabels(data.callouts || [], pinPoints)) {
      const group = element("g", { class: "callout" });
      group.append(
        element("rect", {
          x: label.cx - label.width / 2, y: label.cy - LABEL_HEIGHT / 2, width: label.width, height: LABEL_HEIGHT,
          stroke: REGION_COLORS[label.region] || OTHER_COLOR,
        }),
        element("text", { x: label.cx, y: label.cy }, label.label),
      );
      callouts.append(group);
    }

    svg.append(areas, callouts, pins);
    this.shadowRoot.replaceChildren(style, svg);
  }
}

if (!customElements.get("valorant-map-overlay")) {
  customElements.define("valorant-map-overlay", ValorantMapOverlay);
}
