/* Public read-only requests. Current routing headers must be supplied by the caller. */
"use strict";

const DK_ORIGIN = "https://sportsbook-nash.draftkings.com";
const DK_READ_PATHS = [
  /^\/sites\/US-SB\/api\/sportslayout\/v1\/manifest$/,
  /^\/sites\/US-SB\/api\/sportslayout\/v1\/templates\/[^/]+\/navigation$/,
  /^\/sites\/US-SB\/api\/sportsstructure\/v2\/templates\/[^/]+$/,
  /^\/sites\/US-SB\/api\/sportscontent\/pagedata\/v1\/sports\/[^/]+\/leagues\/[^/]+\/seoids$/,
  /^\/sites\/US-SB\/api\/sportscontent\/pagedata\/v1\/events\/[^/]+\/parentIds$/,
  /^\/sites\/US-SB\/api\/sportscontent\/pagedata\/event\/v1\/events$/,
  /^\/sites\/US-SB\/api\/sportscontent\/navigation\/[^/]+\/v2\/nav\/leagues\/[^/]+$/,
  /^\/sites\/US-SB\/api\/sportscontent\/controldata\/(home|league)\/leagueSubcategory\/v1\/markets$/,
  /^\/sites\/US-SB\/api\/sportscontent\/controldata\/event\/eventSubcategory\/v1\/markets$/,
  /^\/sites\/US-SB\/api\/sportscontent\/prepacks\/event\/v2\/events\/contentcards\/all$/,
  /^\/api\/search\/v5\/search\/(recommendations|autocomplete)?$/,
  /^\/api\/sportscontent\/views\/[^/]+\/v1\/live$/,
  /^\/sites\/US-SB\/api\/sportscontent\/selectiontimeline\/v1\/(metadata|prices)$/,
  /^\/api\/sportscontent\/[^/]+\/v1\/events\/[^/]+\/categories\/$/,
];

function dkUrl(path, query = {}) {
  if (typeof path !== "string" || !path.startsWith("/") || path.includes("?") || path.includes("#")) {
    throw new TypeError("Supply an observed API path and separate query values.");
  }
  const url = new URL(path, DK_ORIGIN);
  if (url.origin !== DK_ORIGIN || !DK_READ_PATHS.some(pattern => pattern.test(url.pathname))) {
    throw new TypeError("The path is outside the documented public read endpoints.");
  }
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) continue;
    if (!["string", "number", "boolean"].includes(typeof value)) throw new TypeError(`Invalid query value: ${key}`);
    if (/token|cookie|authorization|password|secret/i.test(key)) throw new TypeError("Credential query parameters are unsupported.");
    url.searchParams.set(key, String(value));
  }
  return url.href;
}

function dkId(value, name) {
  if (typeof value !== "string" || value.length === 0) throw new TypeError(`${name} must be an opaque nonempty string.`);
  return value.replace(/'/g, "''");
}

function dkLeagueQuery(leagueId, subcategoryId) {
  const league = dkId(leagueId, "leagueId");
  const subcategory = dkId(subcategoryId, "subcategoryId");
  return {
    isBatchable: "false",
    templateVars: leagueId,
    eventsQuery: `$filter=leagueId eq '${league}' AND clientMetadata/Subcategories/any(s: s/Id eq '${subcategory}')`,
    marketsQuery: `$filter=clientMetadata/subCategoryId eq '${subcategory}' AND tags/all(t: t ne 'SportcastBetBuilder')`,
    include: "Events",
    entity: "events",
  };
}

async function dkRead(path, query, routingHeaders, options = {}) {
  const headers = {Accept: "application/json"};
  for (const key of ["x-pe-loc", "x-pe-ep", "x-pe-cn", "x-pe-cv"]) {
    if (typeof routingHeaders?.[key] !== "string" || !routingHeaders[key]) {
      throw new TypeError(`The current observed ${key} value is required by this helper.`);
    }
    headers[key] = routingHeaders[key];
  }
  const url = dkUrl(path, query);
  const timeoutMs = options.timeoutMs ?? 15000;
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw new TypeError("timeoutMs must be positive.");
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await (options.fetch ?? fetch)(url, {
      method: "GET", headers, credentials: "omit", redirect: "error", signal: controller.signal,
    });
    const contentType = response.headers.get("content-type") ?? "";
    if (!response.ok) {
      const error = new Error(`DraftKings read returned HTTP ${response.status}. No retry was attempted.`);
      error.name = "DraftKingsReadError";
      error.status = response.status;
      error.retryAfter = response.headers.get("retry-after");
      throw error;
    }
    if (!/^application\/json(?:\s*;|$)/i.test(contentType)) {
      throw new TypeError(`Expected JSON; received ${contentType || "no Content-Type"}.`);
    }
    const data = await response.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new TypeError("Expected a JSON object.");
    return {url, status: response.status, receivedAt: new Date().toISOString(), data};
  } finally {
    clearTimeout(timer);
  }
}

function dkNavigation(navigation) {
  if (!Array.isArray(navigation)) throw new TypeError("navigation must be an array.");
  const result = [];
  const stack = [...navigation].reverse().map(node => ({node, inherited: {}}));
  while (stack.length) {
    const {node, inherited} = stack.pop();
    const parameters = {...inherited, ...node.parameters};
    result.push({id: node.id, title: node.title, seoId: node.seoId, parameters});
    for (const child of [...(node.children ?? [])].reverse()) stack.push({node: child, inherited: parameters});
  }
  return result;
}

function dkNormalize(snapshot, parentEvents = []) {
  if (!snapshot || typeof snapshot !== "object") throw new TypeError("snapshot must be an object.");
  const warnings = [];
  function index(items, kind) {
    if (!Array.isArray(items)) throw new TypeError(`${kind} must be an array.`);
    const map = new Map();
    for (const item of items) {
      if (typeof item.id !== "string") throw new TypeError(`${kind} ID must be a string.`);
      if (map.has(item.id)) throw new TypeError(`Duplicate ${kind} ID: ${item.id}`);
      map.set(item.id, item);
    }
    return map;
  }
  const events = index(parentEvents, "parent events");
  for (const [id, event] of index(snapshot.events ?? [], "events")) events.set(id, event);
  const markets = index(snapshot.markets ?? [], "markets");
  const selections = index(snapshot.selections ?? [], "selections");
  const rows = [];
  for (const selection of selections.values()) {
    const market = markets.get(selection.marketId);
    const event = market ? events.get(market.eventId) : undefined;
    if (!market) warnings.push({kind: "missing_market", selectionId: selection.id, marketId: selection.marketId});
    else if (!event) warnings.push({kind: "missing_event", marketId: market.id, eventId: market.eventId});
    const americanRaw = selection.displayOdds?.american ?? null;
    rows.push({selectionId: selection.id, marketId: selection.marketId,
      eventId: market?.eventId ?? null, eventName: event?.name ?? null,
      startEventDate: event?.startEventDate ?? null, status: event?.status ?? null,
      marketName: market?.name ?? null, subcategoryId: market?.subcategoryId ?? null,
      label: selection.label ?? null, points: selection.points ?? null,
      americanRaw, american: typeof americanRaw === "string" ? americanRaw.replace(/\u2212/g, "-") : null,
      decimalDisplay: selection.displayOdds?.decimal ?? null, trueOdds: selection.trueOdds ?? null,
      tags: selection.tags ?? [], marketTags: market?.tags ?? [],
    });
  }
  return {rows, warnings};
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {dkUrl, dkLeagueQuery, dkRead, dkNavigation, dkNormalize};
}
