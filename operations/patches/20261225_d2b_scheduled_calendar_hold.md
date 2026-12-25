# Defer unsupported calendar comparisons to the next scheduled run

A completed read-only calendar lookup with no owned event in the current source window is a hold. The collector now returns the existing non-retry status for that outcome. The state recorder qualifies the hold only with fresh calendar evidence tied to the current source filename and SHA-256, with read-only scope and zero calendar writes.

The hold leaves integrity unverified and does not advance the successful execution streak. Errors without qualifying evidence continue to use the failure path. An isolated replay verified the hold with saved source data and rejected stale evidence, an incorrect digest, unexpected writes, and unrelated process failure.
