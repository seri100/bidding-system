"""NO_SEND binding adapter for new shadow handoffs, called after the existing lock/skip.

The caller supplies its own boundary and state handling; this module never
changes a scheduler, existing evidence, production ledger, dispatch or calendar.
"""
import hashlib
import os
import re
import stat
from pathlib import Path, PurePosixPath

_BIND_MAX_BYTES = 32 * 1024 * 1024

def _binding_read_regular(path, maximum, error_code):
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= maximum:
                raise ValueError(error_code)
            data = handle.read(maximum + 1)
            after = os.fstat(handle.fileno())
            if (len(data) != before.st_size or len(data) > maximum or
                    before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns):
                raise ValueError(error_code)
            return data
    except OSError:
        raise ValueError(error_code) from None

def bind_new_shadow_handoff(data_dir, handoff_name, payload, envelope,
                            candidate_path, candidate_sha256):
    match = re.fullmatch(r"WATER_A_HANDOFF_SHADOW_(\d{8}_\d{6}_\d{6})\.json",
                         handoff_name)
    if not match:
        raise ValueError("EVIDENCE_BINDING_HANDOFF_NAME_INVALID")
    report_name = "WATER_B_NO_SEND_" + match.group(1) + ".json"
    reference = envelope.get("b_source")
    if not isinstance(reference, str) or PurePosixPath(reference).name != report_name:
        raise ValueError("EVIDENCE_BINDING_REPORT_REFERENCE_MISMATCH")

    source = _binding_read_regular(Path(candidate_path), 131072,
                                   "EVIDENCE_BINDING_CANDIDATE_UNAVAILABLE")
    if hashlib.sha256(source).hexdigest() != candidate_sha256:
        raise ValueError("EVIDENCE_BINDING_CANDIDATE_INTEGRITY_MISMATCH")
    namespace = {"__name__": "_water_evidence_binding"}
    exec(compile(source, "<verified_no_send_binding>", "exec"), namespace)
    report = _binding_read_regular(Path(data_dir) / report_name, _BIND_MAX_BYTES,
                                   "EVIDENCE_BINDING_REPORT_UNAVAILABLE")
    bound = namespace["audit"](report, payload, report_name)
    if (bound.get("status") != "BOUND_SHADOW_EVIDENCE_ONLY" or
            bound.get("integrity") != "UNVERIFIED" or
            bound.get("production_send_allowed") is not False or
            bound.get("production_ready_count") != 0 or
            bound.get("production_state_written") is not False):
        raise ValueError("EVIDENCE_BINDING_UNSAFE_RESULT")
    bound["candidate_sha256"] = candidate_sha256
    return bound
