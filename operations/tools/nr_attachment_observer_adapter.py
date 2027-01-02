"""Optional evidence-only adapter for one NR NO_SEND validation row.

Use inside the existing per-run lock, private collector namespace and run directory.
Keep the existing validation output and attachment archive unchanged. Feed the
observer an independent raw-list row, explicit complete-list evidence, and the
existing source manifest. A sidecar is evidence only; never use it to allow
production sends, archive reuse, or mark integrity PASS. The original enrichment
must run exactly once and any original exception must propagate.
"""
from nr_attachment_enrichment_candidate import EnrichmentCapture


def _unverified(reason):
    return {"status": "UNVERIFIED", "reasons": [reason], "mapping": [],
            "chosen_notice": None, "official_attachment_count_verified": False,
            "archive_reuse_allowed": False, "production_send_allowed": False}


class OptionalEnrichmentEvidence:
    _bindings = ("HTTP", "save_all_attachments", "download_attachment",
                 "choose_notice_link", "download_notice", "hwp_to_text")

    def __init__(self, ctx, row, raw_row, list_complete, run):
        self.ctx = ctx
        self.args = (ctx, row, raw_row, list_complete, run)
        self.capture = None
        self.saved = {}
        self.reason = None
        self.closed = False
        self.used = False

    def _restore(self):
        for name, binding in self.saved.items():
            present, value = binding
            if present:
                self.ctx[name] = value
            else:
                self.ctx.pop(name, None)

    def __enter__(self):
        if self.used:
            raise RuntimeError("evidence adapter is single-use")
        self.used = True
        self.saved = {k: (k in self.ctx, self.ctx.get(k))
                      for k in self._bindings}
        try:
            capture = EnrichmentCapture(*self.args)
            capture.__enter__()
            self.capture = capture
        except Exception:
            self._restore()
            self.reason = "OBSERVER_SETUP_UNVERIFIED"
        return self

    def __exit__(self, typ, value, tb):
        try:
            if self.capture is not None:
                self.capture.__exit__(typ, value, tb)
        except Exception:
            self.reason = "OBSERVER_CLEANUP_UNVERIFIED"
        finally:
            self._restore()
            self.closed = True
        if typ is not None:
            self.reason = "ORIGINAL_ENRICHMENT_EXCEPTION"
        # Do not suppress or replay the original enrichment.
        return False

    def finish(self, source_files):
        if not self.closed:
            return _unverified("OBSERVER_NOT_CLOSED")
        if self.reason:
            return _unverified(self.reason)
        if self.capture is None:
            return _unverified("OBSERVER_UNAVAILABLE")
        try:
            return self.capture.finish(source_files)
        except Exception:
            return _unverified("OBSERVER_FINISH_UNVERIFIED")
