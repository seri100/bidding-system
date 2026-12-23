# K-water shadow-review retry guard

A NO_SEND shadow-validation helper could reprocess unchanged, known-stale handoff files on every timer tick. The guard now:

- keys decisions to input, source, policy, and reader SHA-256 fingerprints;
- quarantines only the deterministic stale-source condition while those fingerprints remain unchanged;
- automatically reviews again when any fingerprint changes;
- applies bounded exponential backoff to other failures (60 seconds initially, capped at 6 hours);
- preserves the existing process lock, five-item cycle limit, atomic state writes, and NO_SEND guarantees.

Verification completed after backup and syntax checks. Existing stale entries were migrated only after exact fingerprint and exact-error matching. Two later scheduled cycles completed successfully with zero repeated inputs and an unchanged state hash. The production collector, send path, calendar path, and cutover state were not changed.
