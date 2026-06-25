const form = document.querySelector("#analyzeForm");
const statusEl = document.querySelector("#status");
const reportTitle = document.querySelector("#reportTitle");
const metricsEl = document.querySelector("#metrics");
const resultsEl = document.querySelector("#results");
const weakPagesEl = document.querySelector("#weakPages");
const weakCountEl = document.querySelector("#weakCount");
const jsonExport = document.querySelector("#jsonExport");
const csvExport = document.querySelector("#csvExport");
const tableFilter = document.querySelector("#tableFilter");
const rankMode = document.querySelector("#rankMode");
const graphEl = document.querySelector("#graph");
const warningsEl = document.querySelector("#warnings");

let currentReport = null;

function parseList(value) {
  return value
    .split(/[\n,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function fmt(value) {
  return Number(value || 0).toFixed(4);
}

function setStatus(text, busy = false) {
  statusEl.textContent = text;
  statusEl.style.color = busy ? "#b45309" : "#0f766e";
}

function updateMetrics(stats) {
  const values = [
    stats.visited_pages || 0,
    stats.node_count || 0,
    stats.edge_count || 0,
    `${stats.elapsed_seconds || 0}s`,
  ];
  metricsEl.querySelectorAll("strong").forEach((node, index) => {
    node.textContent = values[index];
  });
}

function rowMatches(row) {
  const needle = tableFilter.value.trim().toLowerCase();
  return !needle || row.url.toLowerCase().includes(needle) || row.domain.toLowerCase().includes(needle);
}

function renderTable() {
  if (!currentReport) return;
  const rows = currentReport.rows.filter(rowMatches).slice(0, 80);
  resultsEl.innerHTML = rows
    .map(
      (row) => `
      <tr>
        <td class="url-cell">${row.url}</td>
        <td>${fmt(row.pagerank)}</td>
        <td>${fmt(row.authority)}</td>
        <td>${fmt(row.hub)}</td>
        <td>${row.inbound_links}/${row.outbound_links}</td>
      </tr>
    `,
    )
    .join("");
}

function renderWeakPages() {
  const weak = currentReport.rows.filter((row) => row.status === "weak").slice(0, 12);
  weakCountEl.textContent = `${weak.length} shown`;
  weakPagesEl.innerHTML = weak.length
    ? weak.map((row) => `<div class="weak-item">${row.url}<br>Inbound ${row.inbound_links}, outbound ${row.outbound_links}</div>`).join("")
    : `<div class="weak-item">No weak pages found in this crawl.</div>`;
}

function renderWarnings() {
  const errors = currentReport.errors || [];
  const noOutput = currentReport.stats.node_count === 0 || currentReport.rows.length === 0;
  if (!errors.length && !noOutput) {
    warningsEl.hidden = true;
    warningsEl.innerHTML = "";
    return;
  }
  const messages = errors.length
    ? errors.slice(0, 4).map((error) => `${error.url}: ${error.error}`)
    : ["No matching pages were found. Try removing keywords or increasing max depth."];
  warningsEl.hidden = false;
  warningsEl.innerHTML = `<strong>Crawl notice</strong>${messages.map((message) => `<div>${message}</div>`).join("")}`;
}

function rankColor(node) {
  if (node.status === "weak") return "#b45309";
  if (node.authority > node.hub) return "#0f766e";
  return "#2563eb";
}

function renderGraph() {
  if (!currentReport) return;
  const width = graphEl.clientWidth || 700;
  const height = graphEl.clientHeight || 420;
  const mode = rankMode.value;
  const nodes = currentReport.nodes.slice(0, 60).map((node, index) => ({
    ...node,
    x: width / 2 + Math.cos(index) * 110,
    y: height / 2 + Math.sin(index) * 110,
    vx: 0,
    vy: 0,
  }));
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const edges = currentReport.edges
    .filter((edge) => nodeById.has(edge.source) && nodeById.has(edge.target))
    .slice(0, 160)
    .map((edge) => ({ ...edge, sourceNode: nodeById.get(edge.source), targetNode: nodeById.get(edge.target) }));

  for (let tick = 0; tick < 180; tick += 1) {
    for (const a of nodes) {
      for (const b of nodes) {
        if (a === b) continue;
        const dx = a.x - b.x || 0.01;
        const dy = a.y - b.y || 0.01;
        const distSq = dx * dx + dy * dy;
        const force = Math.min(400 / distSq, 0.8);
        a.vx += dx * force;
        a.vy += dy * force;
      }
    }
    for (const edge of edges) {
      const dx = edge.targetNode.x - edge.sourceNode.x;
      const dy = edge.targetNode.y - edge.sourceNode.y;
      edge.sourceNode.vx += dx * 0.006;
      edge.sourceNode.vy += dy * 0.006;
      edge.targetNode.vx -= dx * 0.006;
      edge.targetNode.vy -= dy * 0.006;
    }
    for (const node of nodes) {
      node.vx += (width / 2 - node.x) * 0.008;
      node.vy += (height / 2 - node.y) * 0.008;
      node.x = Math.max(30, Math.min(width - 30, node.x + node.vx));
      node.y = Math.max(30, Math.min(height - 30, node.y + node.vy));
      node.vx *= 0.72;
      node.vy *= 0.72;
    }
  }

  const maxRank = Math.max(...nodes.map((node) => node[mode] || 0), 0.0001);
  graphEl.innerHTML = `
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#98a2b3"></path>
      </marker>
    </defs>
    ${edges
      .map(
        (edge) =>
          `<line class="edge" x1="${edge.sourceNode.x}" y1="${edge.sourceNode.y}" x2="${edge.targetNode.x}" y2="${edge.targetNode.y}" stroke-width="${Math.min(1 + edge.weight, 5)}" marker-end="url(#arrow)"></line>`,
      )
      .join("")}
    ${nodes
      .map((node) => {
        const radius = 8 + Math.sqrt((node[mode] || 0) / maxRank) * 18;
        return `<g class="node" transform="translate(${node.x},${node.y})">
          <circle r="${radius}" fill="${rankColor(node)}"></circle>
          <title>${node.id}\nPageRank ${fmt(node.pagerank)}\nAuthority ${fmt(node.authority)}\nHub ${fmt(node.hub)}</title>
          <text x="${radius + 5}" y="4">${node.label}</text>
        </g>`;
      })
      .join("")}
  `;
}

function loadReport(report) {
  currentReport = report;
  reportTitle.textContent = `Report ${report.id}`;
  updateMetrics(report.stats);
  renderWarnings();
  renderTable();
  renderWeakPages();
  renderGraph();
  jsonExport.href = `/api/export/${report.id}/json`;
  csvExport.href = `/api/export/${report.id}/csv`;
  jsonExport.setAttribute("aria-disabled", "false");
  csvExport.setAttribute("aria-disabled", "false");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  setStatus("Crawling", true);
  reportTitle.textContent = "Analyzing link structure";
  const payload = {
    seeds: parseList(document.querySelector("#seeds").value),
    max_pages: Number(document.querySelector("#maxPages").value),
    max_depth: Number(document.querySelector("#maxDepth").value),
    keywords: parseList(document.querySelector("#keywords").value),
    same_domain: document.querySelector("#sameDomain").checked,
  };

  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    const report = await response.json();
    if (!response.ok) throw new Error(report.error || "Analysis failed");
    loadReport(report);
    setStatus(report.errors.length ? "Done with warnings" : "Done");
  } catch (error) {
    setStatus("Failed");
    reportTitle.textContent = error.message;
  }
});

tableFilter.addEventListener("input", renderTable);
rankMode.addEventListener("change", renderGraph);
window.addEventListener("resize", () => {
  if (currentReport) renderGraph();
});
