# K-water complete official attachment review

The read-only reviewer previously downloaded the primary HWP to check procurement terms. The detailed attachment grid showed additional official files that were outside that check.

The reviewer now compares the full visible document list with the official attachment grid, requires unique identities and positive declared sizes, and downloads each listed document within the existing deadline. Each downloaded filename and byte count must match the official record. The result includes SHA-256 evidence for every file. A missing file, an unexpected size or a catalog change leaves the review incomplete. The primary HWP still supplies the eligibility and prices.

An isolated live NO_SEND check on 2026-12-25 at 13:22 KST obtained all four official attachments. All four files and the report matched their NAS copies by SHA-256. The primary HWP hash matched the previous ordinary run. The test did not send notifications or write calendar records. The official revision remains unverified.

Regression checks rejected a missing visible link, a duplicate official identity, a path-like name and a zero-byte declaration. For rollback, restore the pre-change review module. The existing scheduler and the A routing policy stay in place.

The first regular NO_SEND execution with this change, on 2026-12-25 at 14:33 KST, collected two official listing rows and completed review of one candidate. Its four official files and the collection and handoff reports matched the NAS copies by SHA-256. The shadow handoff had zero candidate recipients. The official revision and production lifecycle remain unverified.
