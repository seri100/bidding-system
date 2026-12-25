# Read-only calendar ownership and deadline validation

A calendar event is eligible for unchanged status only when its private properties match both the complete notice identifier and the responsible institution. The verifier compares the opening marker start and end in Asia/Seoul and compares the separate official submission deadline against a single explicit deadline line in the event description.

Missing ownership, invalid official times, missing or ambiguous event times, and duplicate events are reported separately. A different valid deadline is classified as an update candidate in read-only mode. Dispatch comparison requires the current verifier contract as well as the matching report filename and digest. Older evidence without these checks cannot qualify.

The verification covers an owned event, a missing owner, missing and duplicate deadline lines, a deadline-only mismatch, timezone conversion and mismatch, invalid source time, and read-only cancellation decisions. The change performs no calendar writes or notifications. Production handoff still requires confirmed real change and cancellation cases and the usual production cutover checks.
