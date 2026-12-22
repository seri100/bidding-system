# Count physical API transport attempts

Apply the source transform under the existing collector lock after backing up the reviewed entry point. Syntax-check and atomically replace. Rollback restores that backup without changing pending collection or cooldown state.

The marker is emitted after cooldown and pacing checks and immediately before requests.get. Each line counts one transport attempt, including retries. Cache hits and blocked calls emit no physical marker. Only operation name, page, attempt and a generated request correlation ID are logged. Query strings, credentials and raw responses are omitted.

Validation used the actual isolated request function with a synthetic transport: one successful transmission emitted one marker, a blocked subsequent call emitted none, and the synthetic secret did not appear in logs. No live network or message/calendar action was executed by the verification.

Aggregate per START/END execution: physical markers by operation, request cache hits and complete range snapshot hits. Incomplete runs must be marked incomplete. No complete pre-change production baseline exists; report measured post-change counts and reuse events, not an invented measured daily percentage. Do not rerun the old network workload just to create a comparison.
