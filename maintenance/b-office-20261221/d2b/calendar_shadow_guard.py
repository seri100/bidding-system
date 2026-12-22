"""Pure guards for a D2B read-only Calendar shadow.

Credentials, Calendar identifiers, notice data and runtime evidence stay off GitHub.
The installed validator supplies redacted event states to these helpers.
"""


class CalendarShadowError(RuntimeError):
    pass


def validate_boundary(source):
    if source.get("production_send_allowed") is not False:
        raise CalendarShadowError("production sending must remain disabled")
    if int(source.get("calendar_writes") or 0) != 0:
        raise CalendarShadowError("Calendar writes are forbidden")
    if int(source.get("owned_event_count") or 0) < 1:
        raise CalendarShadowError("owned Calendar evidence is missing")


def validate_current_window(source):
    compared = int(source.get("current_window_compared_count") or 0)
    exact = int(source.get("exact_match_count") or 0)
    if compared < 1:
        raise CalendarShadowError("no current-window owned event was compared")
    if int(source.get("duplicate_count") or 0) != 0:
        raise CalendarShadowError("duplicate Calendar event detected")
    if int(source.get("field_mismatch_count") or 0) != 0:
        raise CalendarShadowError("owned Calendar fields differ from policy")
    if exact != compared:
        raise CalendarShadowError("not every current-window event matched")
    return {"compared": compared, "exact": exact, "calendar_writes": 0}


def classify_owned_event(event):
    if event.get("status") == "cancelled":
        return "skip_cancelled_existing"
    if event.get("revision") is None:
        return "hold_legacy_revision"
    if not event.get("in_current_window"):
        return "hold_outside_window"
    mismatches = list(event.get("mismatch_fields") or [])
    if int(event.get("active_match_count") or 1) > 1:
        return "duplicate_blocker"
    if mismatches:
        return "update_required"
    return "skip"
