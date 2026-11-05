# DraftKings public-read helpers

Browser reads, snapshot joins, and historical timeline export are provided for an unofficial, reverse-engineered subset of DraftKings Sportsbook. Eighteen GET operations are described in the [OpenAPI contract](reference/openapi.json).

Browser access was observed with cookies omitted and four current routing headers. Standalone Python requests were denied; general server-side access is not established. Account actions, wagering, and streaming are not implemented.

## Browser reads

The [helper](examples/browser-client.js) is loaded into the current DraftKings page context. CommonJS exports are also provided. Current `x-pe-loc`, `x-pe-ep`, `x-pe-cn`, and `x-pe-cv` values must be supplied in `routingHeaders`.

```javascript
const result = await dkRead(
  "/sites/US-SB/api/sportscontent/controldata/league/leagueSubcategory/v1/markets",
  dkLeagueQuery(leagueId, subcategoryId),
  routingHeaders
);
const {rows, warnings} = dkNormalize(result.data);
```

Template and league IDs are obtained through manifest routes; categories are obtained through navigation with `dkNavigation`. Paths and parameters are defined in the contract. Nested filter values are encoded once by `dkUrl`; `subTabId` casing is preserved.

Selections are joined by `marketId` and `eventId`. Separate event metadata can be supplied as `dkNormalize(snapshot, parentEvents)`. Missing parents are reported in `warnings`; unknown fields remain available in `result.data`. Only documented GET paths are accepted. Cookies are omitted, redirects are rejected, and errors are surfaced without retries.

## Timeline export

The [exporter](scripts/timeline_export.py) requires only Python's standard library:

```console
python -B scripts/timeline_export.py input.json output.csv
```

Input is an array of response records with `url`, `status`, `capturedAt`, and `body`. Metadata arrays and keyed price series are described by `TimelineMetadata` and `TimelinePrices` in the contract. Coverage diagnostics are printed as JSON; empty histories are rejected.

Timestamps, displayed odds, provider probability, and bucket `close` values are preserved. Game-closing odds and complete historical coverage are not inferred. Runtime data are kept outside the source tree.

## Offline checks

Python 3.11+ and Node.js 18+ are required. Python dependencies are used only for contract validation; no JavaScript packages are required.

```console
python -m pip install -r requirements-dev.txt
python -B scripts/verify.py
python -B -m unittest discover -s tests -p "test_*.py" -v
node --test tests/browser-client.test.js
```

Synthetic responses and mocked requests are used. No network access, captures, or credentials are required. The contract is maintained directly; upstream compatibility is not guaranteed.
