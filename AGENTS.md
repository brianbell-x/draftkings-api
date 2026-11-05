# Development instructions

- Read `README.md` and `reference/openapi.json` before changing API behavior.
- Keep this project limited to public read operations. Do not add account or wagering mutations.
- Maintain `reference/openapi.json` directly. Preserve unknown response fields and observed nullable values; do not invent upstream guarantees.
- Discover template, league, event, category, selection, and window IDs from responses. Keep IDs as opaque strings.
- Preserve `subTabId` casing and encode complete nested query values once.
- Obtain routing headers from the current successful DraftKings browser request. Do not embed location, site, client-version, credential, or token defaults.
- Omit credentials. Stop on access denial, throttling, redirects, or unexpected content; do not retry with substituted identities or jurisdictions.
- Distinguish browser-observed behavior, standalone denial, source inference, and unverified behavior when documenting changes.
- Join selections to markets by `marketId`, then markets to events by `eventId`. Report incomplete joins; never join by array position.
- Keep timeline metadata arrays separate from the prices dictionary. Preserve timestamps, bucket closes, provider probability, and displayed odds independently.
- Do not infer game-closing prices, fill historical gaps, or treat timeline metadata as authoritative final results.
- Keep tests synthetic and offline. Do not retain captures, HAR files, reports, downloaded bundles, credentials, local environments, or generated datasets.
- Store temporary investigation notes in ignored `.codex-notes/`; keep them out of releases.
- Use passive voice in persistent documentation and direct commands in agent instructions.
- Run `python -B scripts/verify.py`, `python -B -m unittest discover -s tests -p "test_*.py" -v`, and `node --test tests/browser-client.test.js` after relevant changes.
- Exercise the timeline CLI with temporary explicit input/output paths after export changes; preserve its coverage diagnostics and rejection of empty histories.
