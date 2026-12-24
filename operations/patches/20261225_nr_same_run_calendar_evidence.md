# Bind calendar evidence to the same validation run

The scheduled read-only path now completes the calendar comparison before the dispatch comparison. The dispatch comparison checks the validation report name and SHA-256 in the calendar evidence and requires read-only scope. Existing age, completeness, action and no-write checks remain in effect.

An archived dispatch report referred to calendar evidence from its preceding cycle. In isolated replay, that pairing was rejected and the contemporaneous pair was accepted. Independent checks also rejected an incorrect name or digest, unknown scope, unexpected writes, unresolved action, and stale evidence. The two contemporaneous reports matched their synchronized copies. The first normal run of the updated sequence remains pending.

This change verifies which run the evidence belongs to. Production authorization, an owned calendar lifecycle case, and guarded rollback remain separate requirements.
