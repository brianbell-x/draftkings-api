"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {dkUrl, dkLeagueQuery, dkRead, dkNavigation, dkNormalize} = require("../examples/browser-client.js");
const root = path.resolve(__dirname, "..");
const load = file => JSON.parse(fs.readFileSync(path.join(root, file), "utf8"));
const contract = load("reference/openapi.json");
// Synthetic values are used only with mocked fetch; no routing defaults are supplied.
const headers = {"x-pe-loc":"test-location", "x-pe-ep":"test-product", "x-pe-cn":"test-client", "x-pe-cv":"test-version"};
const leaguePath = "/sites/US-SB/api/sportscontent/controldata/league/leagueSubcategory/v1/markets";
const manifestPath = "/sites/US-SB/api/sportslayout/v1/manifest";
const snapshot = {
  events: [{id:"event:a", name:"Example A", status:"NOT_STARTED"}, {id:"event:b", name:"Example B", status:"STARTED"}],
  markets: [{id:"market_b", eventId:"event:b", name:"Market B"}, {id:"market_a", eventId:"event:a", name:"Market A"}],
  selections: [
    {id:"selection:a", marketId:"market_a", points:0, displayOdds:{american:"−110", decimal:"1.90"}},
    {id:"selection:b", marketId:"market_b", points:2.5, displayOdds:{american:"+120", decimal:"2.20"}},
  ],
};

test("Every contract route is supported, with nested queries encoded exactly once", () => {
  for (const [template, methods] of Object.entries(contract.paths)) {
    const pathname = template.replace(/\{([^}]+)\}/g, (_, name) => `test-${name}`);
    const query = Object.fromEntries(methods.get.parameters.filter(p => p.in === "query")
      .map(p => [p.name, `test ${p.name} & + / ' %`]));
    const rebuilt = new URL(dkUrl(pathname, query));
    assert.equal(rebuilt.pathname, pathname);
    assert.deepEqual(Object.fromEntries(rebuilt.searchParams), query, methods.get.operationId);
  }
  const nested = "$filter=eventId eq 'a&b'&$top=20";
  assert.equal(new URL(dkUrl(leaguePath, {eventsQuery:nested})).searchParams.get("eventsQuery"), nested);
});

test("League IDs remain opaque and filter string literals are escaped", () => {
  const query = dkLeagueQuery("x'y", "cat_123");
  assert.ok(query.eventsQuery.includes("'x''y'"));
  assert.ok(query.marketsQuery.includes("'cat_123'"));
  assert.equal(query.templateVars, "x'y");
  assert.throws(() => dkLeagueQuery(88808, "4518"), /opaque/);
  assert.throws(() => dkLeagueQuery("", "4518"), /opaque/);
});

test("Undocumented origins, transaction paths, and credential query parameters are rejected", () => {
  for (const bad of ["https://evil.example/", "//evil.example/api/", "/bets/place", "/../account", `${manifestPath}?token=x`]) {
    assert.throws(() => dkUrl(bad), TypeError);
  }
  assert.throws(() => dkUrl(manifestPath, {access_token:"synthetic-secret"}), /Credential/);
});

test("Public reads omit cookies, ignore extra caller headers, and return timestamped JSON", async () => {
  let calls = 0;
  const result = await dkRead(manifestPath, {format:"json"}, {...headers, Authorization:"synthetic-secret"}, {
    fetch: async (url, options) => {
      calls++;
      assert.equal(options.method, "GET");
      assert.equal(options.credentials, "omit");
      assert.equal(options.redirect, "error");
      assert.equal(options.headers.Authorization, undefined);
      return new Response(JSON.stringify({routes:[], batches:[]}), {headers:{"content-type":"application/json; charset=utf-8"}});
    },
  });
  assert.equal(calls, 1);
  assert.deepEqual(result.data, {routes:[], batches:[]});
  assert.ok(!Number.isNaN(Date.parse(result.receivedAt)));
  await assert.rejects(dkRead(manifestPath, {}, {}), /x-pe-loc/);
});

test("403 and throttling stop after one request, preserving Retry-After", async () => {
  for (const status of [403, 429]) {
    let calls = 0;
    await assert.rejects(dkRead(manifestPath, {}, headers, {fetch:async()=>{
      calls++;
      return new Response("not-json", {status,headers:{"retry-after":"30","content-type":"text/html"}});
    }}), error => error.status === status && error.retryAfter === "30");
    assert.equal(calls, 1);
  }
});

test("HTML success, malformed JSON, and nonobject JSON cannot be mistaken for data", async () => {
  for (const [body, contentType] of [["<html>denied</html>","text/html"],["{broken","application/json"],["null","application/json"],["[]","application/json"]]) {
    await assert.rejects(dkRead(manifestPath, {}, headers, {fetch:async()=>new Response(body,{headers:{"content-type":contentType}})}));
  }
});

test("A hanging request is aborted within the configured deadline", async () => {
  let observedSignal;
  await assert.rejects(dkRead(manifestPath, {}, headers, {timeoutMs:5, fetch:async(_url, options)=>{
    observedSignal=options.signal;
    return new Promise((_resolve,reject)=>options.signal.addEventListener("abort",()=>reject(new Error("aborted")),{once:true}));
  }}), /aborted/);
  assert.equal(observedSignal.aborted, true);
});

test("Selection joins survive shuffled arrays and dynamically replaced IDs", () => {
  const original = dkNormalize(snapshot);
  assert.equal(original.warnings.length, 0);
  assert.equal(original.rows.length, snapshot.selections.length);
  assert.equal(original.rows[0].eventName, "Example A");
  assert.equal(original.rows[1].eventName, "Example B");
  const changed = structuredClone(snapshot);
  for (const key of ["events","markets","selections"]) changed[key].reverse();
  for (const event of changed.events) event.id="event:"+event.id;
  for (const market of changed.markets) {market.id="market:"+market.id; market.eventId="event:"+market.eventId;}
  for (const selection of changed.selections) selection.marketId="market:"+selection.marketId;
  const normalized=dkNormalize(changed);
  assert.equal(normalized.warnings.length, 0);
  assert.equal(normalized.rows.length, original.rows.length);
  for (const row of normalized.rows) {
    const before = original.rows.find(x=>x.selectionId===row.selectionId);
    assert.equal(row.eventName,before.eventName);
    assert.equal(row.marketName,before.marketName);
    assert.equal(row.points,before.points);
  }
});

test("Partial event snapshots are explicit, and duplicate or numeric IDs are rejected", () => {
  const partial = structuredClone(snapshot);
  delete partial.events;
  const missing = dkNormalize(partial);
  assert.equal(missing.rows.length, partial.selections.length);
  assert.ok(missing.warnings.every(w=>w.kind==="missing_event"));
  assert.equal(dkNormalize(partial, snapshot.events).warnings.length,0);
  const orphan = structuredClone(snapshot);
  orphan.selections[0].marketId="unresolved";
  assert.equal(dkNormalize(orphan).warnings[0].kind,"missing_market");
  const duplicate = structuredClone(snapshot);
  duplicate.markets.push(duplicate.markets[0]);
  assert.throws(()=>dkNormalize(duplicate),/Duplicate markets/);
  duplicate.markets = [{id:1}];
  assert.throws(()=>dkNormalize(duplicate),/ID must be a string/);
});

test("Unicode minus, zero lines, and missing odds remain distinguishable", () => {
  const result = dkNormalize({markets:[{id:"m",eventId:"e"}],events:[{id:"e"}],selections:[
    {id:"a",marketId:"m",points:0,displayOdds:{american:"−110",decimal:"1.90"},trueOdds:1.90909091},
    {id:"b",marketId:"m"},
  ]});
  assert.equal(result.rows[0].american,"-110");
  assert.equal(result.rows[0].americanRaw,"−110");
  assert.equal(result.rows[0].points,0);
  assert.equal(result.rows[1].points,null);
  assert.equal(result.rows[1].american,null);
});

test("Navigation discovery follows nested IDs and inherits parameters without array-position assumptions", () => {
  const flattened=dkNavigation([{id:"root",parameters:{leagueId:"new-league"},children:[
    {id:"other",parameters:{subcategoryId:"b"}},
    {id:"passing",title:"Passing",parameters:{subcategoryId:"a"}},
  ]}]);
  const passing=flattened.find(x=>x.title==="Passing");
  assert.deepEqual(passing.parameters,{leagueId:"new-league",subcategoryId:"a"});
});
