# KEPCO SRM scheduled-maintenance hold

The public SRM site announced maintenance from 2026-12-24 18:00 until 2026-12-28 00:00 KST, expressed on the notice as 12-27 24:00.

- The read-only collector checks the already-loaded official SRM document before interactively locating the procurement menu. An exact official maintenance title, official HTTPS origin and a single active published window are required.
- The collector normalizes 24:00 to midnight of the following day. Malformed, ambiguous and expired notices continue through the normal collection/error path.
- Verified maintenance produces an atomic notice record tied to the current service invocation and uses the existing exit status excluded from immediate restart. The regular timer continues. The execution recorder accepts the hold only when the current invocation, source, timestamps and read-only flags agree. A hold does not count toward a successful integrity streak.
- Regression checks covered window boundaries, a wrong origin, malformed or duplicate windows, and an attempt to reuse evidence from an earlier invocation.
- The deployed NO_SEND retry on 2026-12-25 at 11:29 KST observed the real maintenance page and recorded a hold with integrity unverified. The state and maintenance evidence matched their backup copies by SHA-256. The attachment verification changes await a run with the procurement menu available.

For rollback, restore the backed-up collector and execution recorder from before this change. The existing service and timer configuration is unchanged.