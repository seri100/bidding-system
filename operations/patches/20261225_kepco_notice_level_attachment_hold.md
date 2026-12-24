# Keep attachment hash holds scoped to one notice

When the official uploader returns the same null SHA-256 on confirmation, the read-only collector records a hold for the notice and revision, closes that detail view and continues with remaining candidates within the existing time and count limits. The batch remains incomplete. An unrelated fatal error still takes precedence over the hold result.

The notice-level branch was replayed with retained official attachment metadata and a substituted null hash. The subsequent valid notice was reached. Invalid file size and metadata change during confirmation still failed. The first normal scheduled run with the revised code and recovery of the missing official hash remain pending.
