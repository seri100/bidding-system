# NR notice schedule and calendar integrity

This note records the secret-free implementation rules for the National Railroad Authority migration validator.

## Scope

- Collect notice categories `01` (construction) and `04` (goods).
- Exclude categories `02` (services) and `03` (purchase).
- Keep production sending disabled on B until the separate migration gate passes.

## Corrections

1. Candidate discovery recognizes `전력설비` and `소방공사` in addition to the existing electrical, fire-protection, and mechanical-equipment terms.
2. Official attachments are identified by file signature before extension. A file named `.hwpx` may contain legacy compound-file HWP data; HTML/error responses fail closed.
3. The official notice text is the source of bid submission start, bid submission end, opening time, and agreement deadline.
4. Spreadsheet ingestion uses string dtype so trade code `0037` is not reduced to `37`.
5. Calendar planning uses verified schedule fields from the current report. A legacy fixture table is only a fallback.
6. Calendar event lookup uses a year-relative window spanning the preceding year through two years ahead. This prevents a year-boundary notice from being recreated because a fixed calendar window omitted it.
7. Dry-run planning must record `calendar_write=false`, a unique action, duplicate count, and zero mutation.

## Verified case (2026-12-22 KST)

- Notice: `2026-01-000276-00`
- Category: construction
- Trade code: `0037`
- Official amount: 3,639,635,000 KRW
- Participation: nationwide with a mandatory Incheon local joint partner
- Attachments: 5 of 5 saved with SHA-256 evidence
- Official schedule: 2027-01-04 09:00 through 2027-01-06 10:00; opening 2027-01-06 11:00
- List parity: at least three consecutive 19/19 runs with no A/B field differences
- A scheduled dispatch: one successful send at 10:45; the 11:00 scheduled rerun suppressed the same send and preserved one history key
- A scheduled calendar sync: one event created at 10:50; readback found exactly one event and zero duplicates
- Post-fix calendar dry run: existing event action `skip`, duplicate count zero, zero calendar mutation
- B validation at 10:50: official 19/19, list complete, 5/5 attachments, and official schedule fields present
- Two cancelled notices had no A ownership evidence and remained explicit `NO_OP_UNOWNED` with zero writes
- The internal proof was copied to NAS and matched by SHA-256

## Remaining gate

The institution remains `UNVERIFIED` and B remains `NO_SEND` until three consecutive post-fix scheduled validation runs, an owned cancellation/change positive case, and the remaining send-history/calendar lifecycle review pass. Detailed operational evidence remains on the authorized internal operations Page.
