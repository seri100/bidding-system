# Verify bounded collector retries and scheduled recovery

Service-manager records confirmed a five-minute automatic restart following failure in read-only staging. The recovered process wrote a report with an incomplete official list. The next scheduled start was rate-limited. A later scheduled run produced a complete source list and verified attachments for its target.

A separate staged collector recorded two automatic retries and rejected the additional start at its configured limit. Its later scheduled run verified four candidates. The three retained reports matched their synchronized copies.

The findings show that retry and later scheduled recovery work. A successful process exit does not establish procurement integrity or readiness to transfer production.
