#!/usr/bin/env python3
"""No-loss reconciliation for the corpus-inventory workflow.

Reads the frozen census and the append-only record files in the inventory
workspace, applies "latest line per ID wins", and reports every artifact and
directory that is not yet in a terminal accounted state.

Exit codes: 0 = fully reconciled (or --batch complete); 1 = incomplete;
2 = record errors (bad JSON, unknown IDs, path mismatch, invalid status, or a
latest record that lacks the evidence its status needs). Records are UTF-8, or
UTF-16 with a byte-order mark.
Output is byte-identical to reconcile.ps1. Python 3.8+, standard library only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys

ARTIFACT_STATUSES = {"UNSEEN", "QUEUED", "PARTIAL", "REVIEWED", "METADATA_ONLY",
                     "EXCLUDED_BY_RULE", "FAILED", "INACCESSIBLE", "NEEDS_REVIEW"}
ARTIFACT_TERMINAL = {"REVIEWED", "METADATA_ONLY", "EXCLUDED_BY_RULE", "FAILED",
                     "INACCESSIBLE", "NEEDS_REVIEW"}
DIRECTORY_STATUSES = {"UNSEEN", "ACTIVE", "PARTIAL", "COMPLETE", "EXCLUDED_BY_RULE", "INACCESSIBLE"}
DIRECTORY_TERMINAL = {"COMPLETE", "EXCLUDED_BY_RULE", "INACCESSIBLE"}
CENSUS_NEEDED = ("item_id", "item_type", "path", "census_status")


def read_text(path):
    """UTF-8 with or without a byte-order mark, or UTF-16 with one. Bad bytes never stop the run."""
    with open(path, "rb") as f:
        data = f.read()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return data.decode(encoding, errors="replace")


def strict_object(pairs):
    """PowerShell cannot hold an empty key or two keys that differ only in case, so neither may we."""
    spellings = {}
    for key, _ in pairs:
        if not key or spellings.setdefault(key.upper(), key) != key:
            raise ValueError("unusable key")
    return dict(pairs)


def not_json(constant):
    raise ValueError(constant)  # NaN and Infinity are not JSON


def read_jsonl(path, errors, label):
    items = []
    if not os.path.exists(path):
        return items
    lines = read_text(path).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        if "\x00" in line:  # usually UTF-16 text appended to a UTF-8 file
            errors.append(f"{label}:{n}: invalid JSON")
            continue
        try:
            obj = json.loads(line, object_pairs_hook=strict_object, parse_constant=not_json)
        except ValueError:
            errors.append(f"{label}:{n}: invalid JSON")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{label}:{n}: not a JSON object")
            continue
        items.append((n, obj))
    return items


def shown(value):
    """Echo a value only when both languages will print it the same way."""
    if value is None:
        return "null"
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", value):
        return f'"{value}"'
    return "(not a valid value)"


def id_list(value):
    return value if isinstance(value, list) and all(isinstance(i, str) for i in value) else None


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def covers_every_segment(record):
    total, done = record.get("segments_total"), record.get("segments_done")
    if type(total) is not int or total < 1 or not isinstance(done, list) or len(done) < total:
        return False
    numbers = {k for k in done if type(k) is int}
    return all(k in numbers for k in range(1, total + 1))


def evidence_errors(artifacts, latest, oversized):
    """What each item's latest record must show for the status it claims."""
    found = []
    for iid in sorted(latest):
        n, record = latest[iid]
        status = record["status"]
        where = f"ARTIFACT_RECORDS.jsonl:{n}:"
        census = artifacts[iid]["census"]
        if census == "EXCLUDED_BY_RULE" and status in ("REVIEWED", "PARTIAL"):
            found.append(f"{where} {iid} was excluded by rule and must not be reviewed")
            continue
        if census == "UNSEEN" and status == "EXCLUDED_BY_RULE":
            found.append(f"{where} {iid} was not excluded by the census; use METADATA_ONLY with a reason in notes")
            continue
        unread = census == "UNSEEN" and status in ("METADATA_ONLY", "INACCESSIBLE")
        if status == "REVIEWED":
            if not has_text(record.get("summary")):
                found.append(f"{where} REVIEWED needs a summary for {iid}")
            if iid in oversized and not covers_every_segment(record):
                found.append(f"{where} REVIEWED needs every segment for oversized {iid}")
        elif (unread or status in ("FAILED", "NEEDS_REVIEW")) and not has_text(record.get("notes")):
            found.append(f"{where} {status} needs a reason in notes for {iid}")
    return found


def counted(d):
    return {k: d[k] for k in sorted(d)}


def run() -> int:
    ap = argparse.ArgumentParser(description="Reconcile inventory records against the frozen census.")
    ap.add_argument("--out", default=".inventory-manifest", help="Inventory workspace (default: ./.inventory-manifest)")
    ap.add_argument("--batch", help="Check only this queue batch (e.g. B00012)")
    ap.add_argument("--limit", type=int, default=50, help="Max IDs listed per category (default 50)")
    ap.add_argument("--write", action="store_true", help="Also write RECONCILE_REPORT.json to the workspace")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes default to a legacy code page
    except (AttributeError, ValueError):
        pass

    out = os.path.abspath(args.out)
    census_path = os.path.join(out, "CORPUS_CENSUS.csv")
    if not os.path.exists(census_path):
        print(f"ERROR: no census at {census_path}", file=sys.stderr)
        return 2

    errors = []
    artifacts = {}   # id -> {"path":..., "status":...}
    census_directories = set()
    reader = csv.DictReader(io.StringIO(read_text(census_path), newline=""))
    if not set(CENSUS_NEEDED) <= set(reader.fieldnames or ()):
        errors.append("CORPUS_CENSUS.csv: missing header")
    else:
        for row in reader:
            if row["item_type"] != "DIRECTORY":
                artifacts[row["item_id"]] = {"path": row["path"], "status": row["census_status"],
                                             "census": row["census_status"]}
            else:
                census_directories.add(row["item_id"])

    directories = {}  # id -> ledger entry with current status
    ledger_path = os.path.join(out, "DIRECTORY_LEDGER.jsonl")
    if not os.path.exists(ledger_path):
        errors.append("DIRECTORY_LEDGER.jsonl: missing")
    for n, obj in read_jsonl(ledger_path, errors, "DIRECTORY_LEDGER.jsonl"):
        did = obj.get("directory_id")
        if not isinstance(did, str):
            errors.append(f"DIRECTORY_LEDGER.jsonl:{n}: missing directory_id")
            continue
        status = obj.get("status")
        if status is not None and not isinstance(status, str):
            errors.append(f"DIRECTORY_LEDGER.jsonl:{n}: invalid status {shown(status)} for {did}")
            continue
        if did not in directories:
            if "direct_artifact_ids" not in obj:
                errors.append(f"DIRECTORY_LEDGER.jsonl:{n}: unknown directory_id {did}")
                continue
            directories[did] = {"path": obj.get("path", ""),
                                "direct": list(obj.get("direct_artifact_ids") or []),
                                "children": list(obj.get("child_directory_ids") or []),
                                "status": status}
        elif status is not None:
            if "path" in obj and obj["path"] != directories[did]["path"]:
                errors.append(f"DIRECTORY_LEDGER.jsonl:{n}: path mismatch for {did}")
            directories[did]["status"] = status
        if status is not None and status not in DIRECTORY_STATUSES:
            errors.append(f"DIRECTORY_LEDGER.jsonl:{n}: invalid status {shown(status)} for {did}")

    lost = sorted(census_directories - set(directories))
    if lost and os.path.exists(ledger_path):
        errors.append(f"DIRECTORY_LEDGER.jsonl: census directories missing: {len(lost)}, first {lost[0]}")

    latest = {}  # id -> (line number, record) for the line that decides the item's status
    for n, obj in read_jsonl(os.path.join(out, "ARTIFACT_RECORDS.jsonl"), errors, "ARTIFACT_RECORDS.jsonl"):
        iid = obj.get("item_id")
        if not isinstance(iid, str) or iid not in artifacts:
            errors.append(f"ARTIFACT_RECORDS.jsonl:{n}: unknown item_id {shown(iid)}")
            continue
        if "path" in obj and obj["path"] != artifacts[iid]["path"]:
            errors.append(f"ARTIFACT_RECORDS.jsonl:{n}: path mismatch for {iid}")
        status = obj.get("status")
        if not isinstance(status, str) or status not in ARTIFACT_STATUSES:
            errors.append(f"ARTIFACT_RECORDS.jsonl:{n}: invalid status {shown(status)} for {iid}")
            continue
        artifacts[iid]["status"] = status
        latest[iid] = (n, obj)

    batch, oversized, queued = None, set(), set()
    queue_path = os.path.join(out, "QUEUE.jsonl")
    if not os.path.exists(queue_path):
        errors.append("QUEUE.jsonl: missing")
    for n, obj in read_jsonl(queue_path, errors, "QUEUE.jsonl"):
        if args.batch and obj.get("batch_id") == args.batch:
            batch = obj
        members = id_list(obj.get("item_ids"))
        if members is None:
            errors.append(f"QUEUE.jsonl:{n}: item_ids is not a list of IDs")
            continue
        queued.update(members)
        if obj.get("oversized") is True:
            oversized.update(members)
    unqueued = sorted(i for i, a in artifacts.items() if a["census"] == "UNSEEN" and i not in queued)
    if unqueued and os.path.exists(queue_path):
        errors.append(f"QUEUE.jsonl: census items missing from every batch: {len(unqueued)}, first {unqueued[0]}")
    errors.extend(evidence_errors(artifacts, latest, oversized))

    report = {}
    if args.batch:
        if batch is None:
            errors.append(f"QUEUE.jsonl: batch {args.batch} not found")
            ids = []
        else:
            ids = id_list(batch.get("item_ids")) or []
        pending = sorted(i for i in ids if i not in artifacts or artifacts[i]["status"] not in ARTIFACT_TERMINAL)
        report = {
            "mode": "batch",
            "batch_id": args.batch,
            "expected": len(ids),
            "terminal": len(ids) - len(pending),
            "pending_count": len(pending),
            "pending_ids": pending[: args.limit],
            "errors": errors[: args.limit],
            "error_count": len(errors),
            "result": "ERRORS" if errors else ("BATCH_COMPLETE" if not pending else "BATCH_INCOMPLETE"),
        }
    else:
        a_status, d_status = {}, {}
        for a in artifacts.values():
            a_status[a["status"]] = a_status.get(a["status"], 0) + 1
        for d in directories.values():
            d_status[d["status"]] = d_status.get(d["status"], 0) + 1
        unaccounted_a = sorted(i for i, a in artifacts.items() if a["status"] not in ARTIFACT_TERMINAL)
        unaccounted_d = sorted(i for i, d in directories.items() if d["status"] not in DIRECTORY_TERMINAL)
        premature = []
        for did in sorted(directories):
            d = directories[did]
            if d["status"] != "COMPLETE":
                continue
            open_a = [i for i in d["direct"] if artifacts.get(i, {}).get("status") not in ARTIFACT_TERMINAL]
            open_d = [c for c in d["children"] if directories.get(c, {}).get("status") not in DIRECTORY_TERMINAL]
            if open_a or open_d:
                premature.append(did)
        ok = not errors and not unaccounted_a and not unaccounted_d and not premature
        report = {
            "mode": "full",
            "artifacts": len(artifacts),
            "directories": len(directories),
            "artifacts_by_status": counted(a_status),
            "directories_by_status": counted(d_status),
            "unaccounted_artifact_count": len(unaccounted_a),
            "unaccounted_artifact_ids": unaccounted_a[: args.limit],
            "unaccounted_directory_count": len(unaccounted_d),
            "unaccounted_directory_ids": unaccounted_d[: args.limit],
            "premature_complete_count": len(premature),
            "premature_complete_ids": premature[: args.limit],
            "error_count": len(errors),
            "errors": errors[: args.limit],
            "result": "ERRORS" if errors else ("RECONCILED" if ok else "INCOMPLETE"),
        }

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.write:
        with open(os.path.join(out, "RECONCILE_REPORT.json"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
    print(text)
    if report["result"] == "ERRORS":
        return 2
    return 0 if report["result"] in ("RECONCILED", "BATCH_COMPLETE") else 1


def main() -> int:
    try:
        return run()
    except Exception as exc:  # damaged workspace: report it, and never pass it off as "incomplete"
        print(f"ERROR: cannot reconcile: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
