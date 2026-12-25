# NR detail evidence and interrupted handoff

The NO_SEND collector previously treated zero expected and zero downloaded attachments as matches even when the official notice text was missing. The publisher could then copy raw data before it checked that the matching notice text existed.

The detail check now uses the official positive attachment count, the saved count and the number of locally hashed files. The publisher checks the notice text exists, has content and matches its recorded SHA-256 before it copies raw data. Active records require complete attachment evidence. A missing count in the official listing logs category, page, HTTP status and response length without copying the response body.

During replay, a byte-identical artifact may be reused and conflicting bytes stop publication. The complete manifest remains the handoff boundary. A previous read-only review can be reused only when its manifest hash matches and its reported notification, calendar and history writes are zero.

Regression coverage used saved official responses for a five-attachment success and a missing-detail failure. An isolated replay confirmed a missing document exports no raw file, a byte-identical partial copy resumes, a complete manifest stays unchanged, a second replay avoids a second review, and a byte mismatch does not overwrite evidence.

Roll back by restoring the backed-up validator and handoff publisher. Collection and retry schedules remain configured as before.