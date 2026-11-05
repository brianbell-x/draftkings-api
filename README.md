# DraftKings public-read helpers

Reusable helpers are provided for an unofficial, reverse-engineered subset of DraftKings Sportsbook: discovery, read-only requests, snapshot joins, and historical timeline export. Eighteen GET operations are described in [the OpenAPI contract](reference/openapi.json).

Browser access was observed with cookies omitted and four routing headers taken from the current DraftKings page. Standalone Python requests were denied; general server-side access is not established. Account actions, wagering, and a streaming reducer are not implemented. Upstream availability and historical completeness are not guaranteed.

## Browser reads

[The browser helper](examples/browser-client.js) can be loaded into the current DraftKings page context. CommonJS exports are also provided for offline tooling. Current values for `x-pe-loc`, `x-pe-ep`, `x-pe-cn`, and `x-pe-cv` must be supplied; no location or version defaults are embedded.

```javascript
// Run after loading browser-client.js in the same browser context.
async function readLeague(leagueId, subcategoryId, routingHeaders) {
  const result = await dkRead(
    "/sites/US-SB/api/sportscontent/controldata/league/leagueSubcategory/v1/markets",
    dkLeagueQuery(leagueId, subcategoryId),
    routingHeaders
  );
  return {receivedAt: result.receivedAt, ...dkNormalize(result.data)};
}
```

Template and league IDs are obtained from manifest routes; category IDs are obtained from navigation with `dkNavigation`. The paths and parameters are defined in the contract. Live tabs are selected with `tabId` and the case-sensitive `subTabId`. Complete nested filter values are encoded once by `dkUrl`.

Selections are joined to markets by `marketId`, then to events by `eventId`. Separately fetched event metadata can be supplied as `dkNormalize(snapshot, parentEvents)`. Missing parents are reported in `warnings`; displayed odds text, provider odds, and zero-valued lines are preserved separately. Normalized rows are a projection; unknown upstream fields are retained in the original response.

Only documented GET paths are accepted. Cookies are omitted, caller headers are restricted to the four routing headers, and redirects are rejected. HTTP errors, non-JSON responses, and timeouts are surfaced without retries; HTTP status and `Retry-After` are attached to HTTP errors.

## Timeline export

[The exporter](scripts/timeline_export.py) uses only the Python standard library:

```console
python -B scripts/timeline_export.py input.json output.csv
```

Input is a JSON array of response records with `url`, `status`, `capturedAt`, and `body`. Successful `/metadata` bodies contain `events`, `markets`, and `selections` arrays. Successful `/prices` bodies contain `granularity`, `windowStart`, `windowEnd`, and a `selections` dictionary whose values contain `points`. These shapes are defined by `TimelineMetadata` and `TimelinePrices` in the contract. The requested `selectionIds` and `window` are read from each price URL.

CSV is written to the supplied destination, and a JSON summary with coverage diagnostics is printed. Empty histories are rejected. Point timestamps, bucket `close` values, provider probability, displayed odds, and observation times are preserved. Bucket closes are not classified as game-closing odds, gaps are not filled, and timeline event status is not treated as an authoritative final result. Input records and exported data are kept outside the source tree.

## Offline checks

Python 3.11+ and Node.js 18+ are required for development. Python dependencies are needed only for contract validation; no JavaScript packages are required.

```console
python -m pip install -r requirements-dev.txt
python -B scripts/verify.py
python -B -m unittest discover -s tests -p "test_*.py" -v
node --test tests/browser-client.test.js
```

Synthetic responses and mocked requests are used by the tests. No network requests, captures, report files, or credentials are required. The OpenAPI contract is maintained directly; additional fields and nullable values are permitted only as described by its schemas.
