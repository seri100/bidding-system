# D2B revision and cancellation tie regression (synthetic)

## Scope

Read-only review of the archived collection and notification selection loops. This is a test specification, not a replacement collector, deployment, or statement about any current installation. Use fabricated records only; do not include live notice IDs, provider ledgers, credentials, or calendar records.

The public G2B revision suffix and the native request revision are separate fields until verified from the authoritative source. A visible original row and a later cancellation row can share the same public suffix. Do not infer a native revision from that suffix alone.

## Regression matrix

For each pair, run the collection selector and the pre-notification selector twice, reversing input order. The same current outcome is required for both orders. The base record is a synthetic active notice with a fixed year, agency, notice number, decision ID, and native revision 1.

| Synthetic pair | Required result |
| --- | --- |
| Active native revision 1, cancelled native revision 2 | Select the cancellation, no new send candidate. |
| Same native revision and timestamp, explicit confirmed cancellation flag | Select the cancellation, no new send candidate. |
| Same native revision, demonstrably newer cancellation timestamp | Select the cancellation, no new send candidate. |
| Same native revision, missing/tied timestamps and missing cancellation flag, but official cancellation status text present | Do not choose an active row based on input order. Confirm exact identity and sequence from authoritative evidence or hold; zero new send/calendar writes while ambiguous. |
| Same public grouping and rank, distinct official decision IDs | Preserve distinct identities for verification; hold any conflicting legacy send/calendar key. Never silently replace one with the other. |

## Isolated reproduction

The selection loops in the archived collection and notification snapshots were extracted and executed in isolation on the five synthetic pairs above. Neither application entry point nor any network or provider code was executed. In both selectors, the first three cases selected cancellation in both input orders. The fourth case selected whichever row occurred first. The fifth case retained just the first decision ID. These are observations about archived selection logic only; later guards or different deployed versions may already handle them.

## Follow-up acceptance

Compare the deployed collection, notification preflight, and calendar lifecycle versions with their backups before changing any of them. Inspect native decision ID, native request revision, publication/update order, status text and explicit cancellation flag using existing source evidence. Preserve original rows and record ambiguous alternatives. Do not use an arbitrary tie-break for unknown or conflicting identities.

Run this matrix against the actual deployed selectors in isolated NO_SEND staging, then the genuine official change/cancellation cases and owner-matched state. Record the exact version and evidence, demonstrate zero provider/calendar writes in the read-only test, and verify the existing state and schedules are unchanged. Synthetic tests alone are not operational cutover evidence.

No production source code was modified by this document.
