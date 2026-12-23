# 2026-12-23 KEPCO HWPX and Road attachment identity guards

This note records public, non-secret collector changes. It intentionally omits credentials, contact details, network addresses, device identifiers, internal logs, and deployment topology.

## KEPCO notice document support

### Problem

The A-side KEPCO enrichment selected labels containing only `공고문` and archived the result as `.hwp`. Some official construction notices use a label such as `공사전자입찰공고` and an HWPX document, so the document was skipped.

### Change

- Accept official attachment labels containing either `공고문` or `입찰공고`.
- Preserve the official `.hwp` or `.hwpx` suffix.
- Parse HWPX text from `Contents/section*.xml`.
- Keep the existing HWP parser unchanged.

### Validation

- Python syntax validation passed.
- A real official HWPX was selected, archived with its original format, and parsed.
- Its size and SHA-256 matched an independently collected B-side official attachment.
- A legacy HWP regression case still parsed successfully.
- The targeted enrichment made no notification send.

## Road detail-response identity guard

### Problem

After changing notice detail pages, the page component could briefly expose the preceding notice's attachment response. The existing official-document-number check rejected the mismatched document, preventing an incorrect attachment from being accepted, but the run was correctly treated as incomplete.

### Change

`wait_for_exroad_detail_files` now accepts the requested row identity and returns attachment rows only when the current official detail response matches both:

- `noti_id`
- `noti_cont_id`

Both the initial detail path and the later attachment reload path pass this identity.

### Validation

- The original collector was backed up before editing.
- Python syntax and a focused wait-loop regression test passed.
- A NO_SEND live verification processed all requested notice documents with no identity errors.
- Provider calls, history writes, notification sends, and calendar writes remained zero.
- Production readiness remains false until the required scheduled consecutive runs, real change/cancellation cases, and rollback checks are complete.
