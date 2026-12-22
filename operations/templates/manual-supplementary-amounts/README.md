# Manual checking of supplementary amounts

The operator elected to stop amount-only API requests for initial calendar/report enrichment and subsequent amount refresh. Standard notice collection and mandatory eligibility/region/detail checks remain enabled, as do cancellation, send deduplication, estimated-price filtering and calendar synchronization.

The source transforms:
- Remove the initial per-notice construction/goods basis API and local document amount enrichment loop from the normal main path.
- Pass manual_amounts=True to background amount refresh. It still performs its independent inspection-title maintenance, then returns without selecting amount candidates, issuing amount API calls or changing amount-refresh state.
- Show basis amount, pure construction cost and A-value as manual checks using the existing detailed notice URL. Do not display unknown amounts as confirmed zero.
- Existing calendar entries are not mass-edited; updated/generated entries use the new wording. Previously saved data is retained.

Apply patch_sources.main_source to the reviewed collector and refresh_source to its amount-refresh module while holding the existing run lock, after backing up both files. Syntax-check and replace atomically. Rollback restores those backups, not collection watermarks.

Validation: real refreshed run function was isolated with an API callback that raises if invoked, a synthetic empty event list and a stub title maintainer; manual mode performed zero API calls and zero amount updates. AST inspection confirmed the normal main function no longer calls either initial amount enricher. Both files compiled and the combined 38-test cooldown/cache/alert suite passed. No live API call or calendar/message mutation was made during verification.

The current daily quota remains exhausted; backfill recovery must be verified on the next normal collection. Automatic amount completion is no longer a recovery requirement, because these amounts are now explicitly manual.
