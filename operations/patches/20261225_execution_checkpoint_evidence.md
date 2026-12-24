# Execution checkpoint evidence and duplicate completion

The recorder accepts the terminal hook only for the matching unfinished systemd invocation. Replayed and superseded hooks leave the latest checkpoint in place. After replacing the checkpoint atomically, the recorder flushes the containing directory.

Collection streak eligibility now requires a source timestamp from the current execution, a source timestamp distinct from the preceding checkpoint, clean active data, and an explicitly empty list of blocking identifier collisions. Historical review counts remain visible.

Three saved reports from regular staging runs reached the collection streak in isolated replay. Negative cases rejected a stale or repeated report, a blocking collision, and missing collision evidence. The duplicate completion check preserved the existing checkpoint. The first normal scheduled run with the new recorder is pending. These results cover collection evidence and checkpoint recording. Production readiness requires its own evidence.
