# K-water read-only handoff source digest

Read the published collection report before writing the handoff. Compare its parsed content with the in-memory report used to construct that handoff. Reject a mismatch and record SHA-256 of the exact published bytes as `b_source_sha256` on new handoffs.

An existing handoff keeps its original bytes. A historical handoff with no source digest remains unbound. A handoff with a digest refuses a different source payload on replay. Attachment validation and the read-only dispatch guard remain in effect.

A replay with an archived report produced the digest and all four attachment records. It also checked replay stability, legacy handoff preservation, inconsistent input rejection, and refusal to substitute source bytes for an existing bound handoff. The independent receiver continues to record its input handoff digest. This change does not add a source-digest check to that receiver or authorize sending.
