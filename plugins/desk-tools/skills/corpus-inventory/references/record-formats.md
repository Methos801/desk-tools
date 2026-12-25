# Inventory record formats

All files live in the inventory workspace. The census writes the first five; you append to the `.jsonl` files and update `PROCESS_STATE.json`.

| File | Written by | Rule |
|---|---|---|
| `CORPUS_CENSUS.csv` | census | Frozen. Never edit. |
| `DIRECTORY_LEDGER.jsonl` | census, then you | Append status lines. Latest line per `directory_id` wins. |
| `ARTIFACT_RECORDS.jsonl` | you | One line per record. Latest line per `item_id` wins. |
| `RELATIONSHIPS.jsonl` | census (exact matches), then you | Append only. |
| `QUEUE.jsonl` | census | Frozen batch plan. |
| `PROCESS_STATE.json` | census, then you | Small state file; rewrite whole file. |
| `RECONCILE_REPORT.json` | reconcile `--write` | Regenerated each audit. |
| `MANIFEST.md`, `GLOSSARY.md`, `CORPUS_OVERVIEW.md`, `RUN_REPORT.md` | you | Human-readable; derived from records only. |

**Append, don't rewrite.** To change a status, append a new line with the same ID. Never delete or edit earlier lines in a `.jsonl` file. A new line replaces the earlier one as a whole, so repeat every field the new status needs.

Write the `.jsonl` files as UTF-8 (a byte-order mark is accepted; so is a whole file in UTF-16 with its byte-order mark). Do not append in a different encoding from the one already in the file; Windows PowerShell 5.1's `>>` writes UTF-16.

## Census columns

`item_id, item_type, path, parent_id, name, ext, size_bytes, mtime_utc, sha256, likely_binary, link_target, census_status, note`

- `item_type`: `DIRECTORY`, `FILE`, `LINK` (symlink or junction; never followed), `OTHER` (special file).
- `census_status`: `UNSEEN` (needs your review), or already terminal: `METADATA_ONLY`, `EXCLUDED_BY_RULE`, `INACCESSIBLE`.
- `likely_binary`: `true` when the first 8 KB contains a NUL byte. UTF-16 text that starts with a byte-order mark is `false`. Binary files usually get `METADATA_ONLY` unless you have a way to read them.

## Artifact record (append to `ARTIFACT_RECORDS.jsonl`, one line)

```json
{"item_id":"F004821","path":"src/router/config.ts","status":"REVIEWED","inspection_level":"STANDARD","artifact_role":"configuration module","summary":"…","key_contents":[],"tags":[],"relationships":[],"uncertainty":null,"notes":null}
```

Required: `item_id`, `status`. Include `path` exactly as in the census (reconcile rejects a mismatch). Do not force a classification; use `uncertainty` instead.

Artifact statuses: `UNSEEN`, `QUEUED`, `PARTIAL` (not terminal); `REVIEWED`, `METADATA_ONLY`, `EXCLUDED_BY_RULE`, `FAILED`, `INACCESSIBLE`, `NEEDS_REVIEW` (terminal). `FAILED` and `NEEDS_REVIEW` are reportable exceptions, not omissions — include a `notes` reason and the useful next action.

For `PARTIAL` oversized artifacts add `"segments_total": N, "segments_done": [1,2]`.

`reconcile` checks the latest line for each item and reports an error (exit code 2) when:

| The latest status is | and |
|---|---|
| `REVIEWED` | `summary` is missing or blank |
| `REVIEWED`, item in an `oversized` batch | `segments_total` is not a whole number of at least 1, or `segments_done` does not list every number from 1 to it |
| `FAILED` or `NEEDS_REVIEW` | `notes` is missing or blank |
| `METADATA_ONLY` or `INACCESSIBLE`, census status `UNSEEN` | `notes` is missing or blank |
| `EXCLUDED_BY_RULE` | the census did not mark the item `EXCLUDED_BY_RULE` |
| `REVIEWED` or `PARTIAL` | the census marked the item `EXCLUDED_BY_RULE` |

So every record that leaves a file unread says why in `notes`; at the `CENSUS` inspection level a short note such as `census level only` is enough.

It also reports an error when `CORPUS_CENSUS.csv` has no header, when `DIRECTORY_LEDGER.jsonl` or `QUEUE.jsonl` is missing or no longer covers the census, and when a line is not strict JSON (no comments, trailing commas, unquoted names, `NaN`, or keys that are empty or differ only in case).

To clear an error, append a corrected line, except that an invalid line must itself be repaired. These checks cannot prove that a file was read.

## Inspection levels

| Level | Record content |
|---|---|
| `CENSUS` | Metadata only (status `METADATA_ONLY`) |
| `QUICK` | Apparent role plus one-line summary |
| `STANDARD` | Role, concise summary, important contents, relationships, uncertainty (default) |
| `DEEP` | Adds internal structure, dependencies/references, version significance, material issues |

## Directory status line (append to `DIRECTORY_LEDGER.jsonl`)

```json
{"directory_id":"D000042","status":"COMPLETE","summary":"…built only from this directory's records and completed child summaries…"}
```

Directory statuses: `UNSEEN`, `ACTIVE`, `PARTIAL` (not terminal); `COMPLETE`, `EXCLUDED_BY_RULE`, `INACCESSIBLE` (terminal). Reconcile flags any `COMPLETE` directory that still has a non-terminal artifact or child directory.

## Relationship line (append to `RELATIONSHIPS.jsonl`)

```json
{"type":"VERSION_OF","from":"F000120","to":"F000118","certainty":"PROBABLE","evidence":"same title, later date in header"}
```

Types: `EXACT_CONTENT_MATCH`, `NEAR_CONTENT_MATCH`, `VERSION_OF`, `SUPERSEDES`, `DERIVED_FROM`, `SOURCE_OF`, `EXPORT_OF`, `GENERATED_FROM`, `TESTS`, `CONFIGURES`, `REFERENCES`, `IMPLEMENTS`, `DOCUMENTS`, `ATTACHED_TO`, `RELATED_TO`. Certainty: `CONFIRMED`, `PROBABLE`, `POSSIBLE`. The census already wrote `EXACT_CONTENT_MATCH` lines for identical non-empty files; both records stay.

## PROCESS_STATE.json fields you maintain

`phase` (`CENSUS_FROZEN` → `PROCESSING` → `SYNTHESIS` → `AUDITED`), `profile`, `inspection_level`, `last_completed_batch`, `active_batch`, `next_action`, `exceptions` (IDs currently `FAILED` / `INACCESSIBLE` / `NEEDS_REVIEW` with reasons), and optionally `active_directory`, `oversized_in_progress` (IDs with segment progress), `open_relationship_questions`. Keep the census-written `counts` and `config` unchanged.
