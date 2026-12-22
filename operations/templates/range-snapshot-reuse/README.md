# Reuse complete supplemental date-range responses

Review finding: the adapter keyed its supplemental cache by both query parameters and identities from the current industry/page list. The supplemental time-range requests themselves do not contain industry/page-list identities, so repeating them for another list needlessly consumes allowance. The short request cache can expire during a long run.

This patch reuses only complete date-range supplemental groups during the same collection process. All query parameters including credentials remain in the private in-memory key. Date, query mode and identity scope must match. Notice-specific fallbacks are never inserted into the shared range cache. Any exception aborts before a snapshot is stored. Empty complete groups are distinguished from missing snapshots. Returned data is copied. The cache is bounded to 16 entries and 8 MiB, and disappears on process exit.

Validation: 38 combined unit tests passed. Run the included integration check with the actual reviewed adapter and its dependencies on the module search path. It disables the short request cache only inside the isolated test process. Five synthetic industry lists reduced common supplemental requests from 20 to 4; two fallback notice identities were independently fetched. This is a fixture comparison, not a production daily reduction estimate. No live API request or sender/calendar operation is executed.

Deploy under the existing collector lock: back up the reviewed adapter, install g2b_range_snapshots.py beside it, apply patch_adapter.transform, syntax-check and replace atomically. Source preconditions must match exactly. Rollback restores the adapter backup. Retain pending/success watermarks and existing cooldown state.

The normal date overlap, pagination, supplemental completeness, industry guards, notice order, deduplication and sending rules are preserved. Basis refresh still requires current eligibility/date checks, so its calls were not removed without separate evidence. Daily quota recovery and actual daily savings remain pending.
