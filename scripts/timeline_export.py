"""Timeline price points are exported without inferred closing odds or filled gaps."""

import argparse
import csv
import json
import math
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def parse_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Timestamp must be a string.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include its timezone.")
    return parsed


def validate_timeline_prices(body):
    failures = []
    if not isinstance(body, dict) or not isinstance(body.get("selections"), dict):
        return ["Timeline selections must be a keyed object, not a snapshot array."]
    for name in ("windowStart", "windowEnd"):
        try:
            parse_timestamp(body.get(name))
        except (ValueError, TypeError):
            failures.append(f"Invalid {name} timestamp.")
    if not failures and parse_timestamp(body["windowStart"]) > parse_timestamp(body["windowEnd"]):
        failures.append("The reported window starts after it ends.")
    for selection_id, selection in body["selections"].items():
        if not isinstance(selection_id, str) or not selection_id or not isinstance(selection, dict) or not isinstance(selection.get("points"), list):
            failures.append(f"Invalid timeline series for {selection_id!r}.")
            continue
        seen = set()
        for point in selection["points"]:
            if not isinstance(point, dict):
                failures.append(f"{selection_id}: a price point must be an object.")
                continue
            try:
                timestamp = parse_timestamp(point.get("timestamp"))
            except (ValueError, TypeError):
                failures.append(f"{selection_id}: invalid point timestamp.")
                continue
            if timestamp in seen:
                failures.append(f"{selection_id}: duplicate point timestamp {point['timestamp']}.")
            seen.add(timestamp)
            close = point.get("close")
            if not isinstance(close, dict) or not isinstance(close.get("displayOdds"), dict):
                failures.append(f"{selection_id}: missing close.displayOdds object.")
                continue
            probability = close.get("probability")
            if probability is not None and (isinstance(probability, bool) or not isinstance(probability, (int, float))
                    or not math.isfinite(probability) or not 0 <= probability <= 1):
                failures.append(f"{selection_id}: invalid supplied probability.")
            for name, value in close["displayOdds"].items():
                if value is not None and not isinstance(value, str):
                    failures.append(f"{selection_id}: display odds {name} must remain text.")
    return failures


def export_rows(captures):
    metadata = {}
    def index(items, kind):
        if not isinstance(items, list):
            raise ValueError(f"Timeline metadata {kind} must be an array.")
        result = {}
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                raise ValueError(f"Invalid {kind} ID in timeline metadata.")
            if item["id"] in result:
                raise ValueError(f"Duplicate {kind} ID in timeline metadata: {item['id']}.")
            result[item["id"]] = item
        return result
    for capture in captures:
        body = capture.get("body", {})
        if capture.get("status") != 200 or not urlsplit(capture["url"]).path.endswith("/metadata"):
            continue
        events = index(body["events"], "events")
        markets = index(body["markets"], "markets")
        for selection in index(body["selections"], "selections").values():
            market = markets.get(selection["marketId"], {})
            metadata[selection["id"]] = (selection, market, events.get(market.get("eventId"), {}))
    rows, diagnostics = [], []
    for capture in captures:
        if capture.get("status") != 200 or not urlsplit(capture["url"]).path.endswith("/prices"):
            continue
        body = capture["body"]
        failures = validate_timeline_prices(body)
        if failures:
            raise ValueError("; ".join(failures))
        query = parse_qs(urlsplit(capture["url"]).query)
        window = query.get("window", [""])[0]
        for requested in query.get("selectionIds", [""])[0].split(","):
            if requested and requested not in body["selections"]:
                diagnostics.append({"kind": "missing_requested_selection", "selectionId": requested, "window": window})
        end = parse_timestamp(body["windowEnd"])
        for selection_id, series in body["selections"].items():
            selection, market, event = metadata.get(selection_id, ({}, {}, {}))
            if not selection:
                diagnostics.append({"kind": "missing_metadata", "selectionId": selection_id})
            if not series["points"]:
                diagnostics.append({"kind": "empty_series", "selectionId": selection_id, "window": window})
            for point in series["points"]:
                close = point["close"]
                odds = close["displayOdds"]
                after_end = parse_timestamp(point["timestamp"]) > end
                rows.append({"eventId": event.get("id"), "eventName": event.get("name"),
                    "eventStatusFromTimeline": event.get("status"), "marketId": market.get("id"),
                    "selectionId": selection_id, "selectionName": selection.get("name"),
                    "timestamp": point["timestamp"], "americanRaw": odds.get("american"),
                    "american": odds["american"].replace("\u2212", "-") if isinstance(odds.get("american"), str) else None,
                    "decimalDisplay": odds.get("decimal"), "providerProbability": close.get("probability"),
                    "granularity": body["granularity"], "requestedWindow": window,
                    "reportedWindowStart": body["windowStart"], "reportedWindowEnd": body["windowEnd"],
                    "afterReportedWindowEnd": after_end, "sourceUrl": capture["url"],
                    "capturedAt": capture["capturedAt"]})
    rows.sort(key=lambda row: (row["selectionId"], row["requestedWindow"], parse_timestamp(row["timestamp"])))
    return rows, diagnostics


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON array of metadata/prices response records")
    parser.add_argument("output", type=Path, help="Destination CSV file")
    args = parser.parse_args(argv)
    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output paths must differ.")
    try:
        captures = json.loads(args.input.read_text(encoding="utf-8-sig"))
        if not isinstance(captures, list):
            raise ValueError("Input must be a JSON array of response records.")
        rows, diagnostics = export_rows(captures)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))
    if not rows:
        raise SystemExit("No price points were available; an empty history was not reported as coverage.")
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"points": len(rows),
        "selections": sorted({row["selectionId"] for row in rows}), "diagnostics": diagnostics,
        "afterReportedWindowEnd": sum(row["afterReportedWindowEnd"] for row in rows),
        "interpretation": "Bucket close fields were preserved as observed. Pregame closing prices, complete tick history, and metadata freshness were not inferred."}))


if __name__ == "__main__":
    main()
