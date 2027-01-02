"""D2B diagnostic sequencing candidate; apply only to verified existing NO_SEND wrapper.

A provider no-current-history-route hold is not a calendar verdict. Preserve
its non-retry status, and allow the existing read-only calendar shadow once
within its original time budget. Other provider failures must stop as before.
The diagnostic must not turn a provider hold into success.
"""
MARKER = ("[PROVIDER_HISTORY_BLOCKED] no actual sent route matched current "
          "validation; retry next scheduled check")


def integrate_source(source):
    """Patch the D2B branch only; no filesystem writes."""
    old = '''   # BEGIN D2B_PROVIDER_HISTORY_SHADOW_V1
   D2B_SHADOW_BUDGET=$((220 - SECONDS))
   if (( D2B_SHADOW_BUDGET >= 15 )); then
    /usr/bin/timeout -k 5s "${D2B_SHADOW_BUDGET}s" /usr/bin/python3 -u d2b/d2b_provider_history_shadow_NO_SEND.py
   else
    echo "[D2B_PROVIDER_HISTORY_NOT_EXERCISED] remaining service budget=${D2B_SHADOW_BUDGET}s"
    exit 43
   fi
   # END D2B_PROVIDER_HISTORY_SHADOW_V1
   # BEGIN D2B_CALENDAR_SHADOW_V1
   D2B_CALENDAR_BUDGET=$((225 - SECONDS))
   if (( D2B_CALENDAR_BUDGET >= 15 )); then
    /usr/bin/timeout -k 5s "${D2B_CALENDAR_BUDGET}s" /usr/bin/python3 -u d2b/d2b_calendar_shadow_NO_SEND.py
   else
    echo "[D2B_CALENDAR_NOT_EXERCISED] remaining service budget=${D2B_CALENDAR_BUDGET}s"
    exit 45
   fi
   # END D2B_CALENDAR_SHADOW_V1'''
    new = '''   # BEGIN D2B_PROVIDER_HISTORY_SHADOW_V1
   D2B_SHADOW_BUDGET=$((220 - SECONDS))
   D2B_PROVIDER_STATUS=0
   if (( D2B_SHADOW_BUDGET >= 15 )); then
    /usr/bin/timeout -k 5s "${D2B_SHADOW_BUDGET}s" /usr/bin/python3 -u d2b/d2b_provider_history_shadow_NO_SEND.py || D2B_PROVIDER_STATUS=$?
   else
    echo "[D2B_PROVIDER_HISTORY_NOT_EXERCISED] remaining service budget=${D2B_SHADOW_BUDGET}s"
    exit 43
   fi
   if (( D2B_PROVIDER_STATUS != 0 )); then
    if (( D2B_PROVIDER_STATUS == 3 )) && /usr/bin/grep -Fqx -- "''' + MARKER + '''" "$LOG"; then
     echo "[D2B_PROVIDER_HELD] independent read-only calendar diagnostic; provider remains held"
    else
     exit "$D2B_PROVIDER_STATUS"
    fi
   fi
   # END D2B_PROVIDER_HISTORY_SHADOW_V1
   # BEGIN D2B_CALENDAR_SHADOW_V1
   D2B_CALENDAR_BUDGET=$((225 - SECONDS))
   D2B_CALENDAR_STATUS=0
   if (( D2B_CALENDAR_BUDGET >= 15 )); then
    /usr/bin/timeout -k 5s "${D2B_CALENDAR_BUDGET}s" /usr/bin/python3 -u d2b/d2b_calendar_shadow_NO_SEND.py || D2B_CALENDAR_STATUS=$?
   else
    echo "[D2B_CALENDAR_NOT_EXERCISED] remaining service budget=${D2B_CALENDAR_BUDGET}s"
    D2B_CALENDAR_STATUS=45
   fi
   if (( D2B_PROVIDER_STATUS == 3 )); then
    echo "[D2B_PROVIDER_HELD_CALENDAR_RESULT] status=${D2B_CALENDAR_STATUS}; retain provider hold and next normal timer"
    exit 3
   fi
   if (( D2B_CALENDAR_STATUS != 0 )); then exit "$D2B_CALENDAR_STATUS"; fi
   # END D2B_CALENDAR_SHADOW_V1'''
    if source.count(old) != 1 or source.count("# BEGIN D2B_PROVIDER_HISTORY_SHADOW_V1") != 1:
        raise ValueError("verified D2B source anchor missing or repeated")
    if source.count("   d2b)") != 1 and source.count("  d2b)") != 1:
        raise ValueError("expected single D2B branch")
    return source.replace(old, new, 1)
