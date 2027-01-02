"""Optional run-local NR attachment observation and immutable NAS-outbox export.

Use only inside the existing NO_SEND collector's per-agency lock. The original
enricher is called exactly once. Original raw/report/archive/manifest are
unchanged. New sidecars use a distinct nested directory outside report globs.
No archive reuse, send, or production authorization is possible here.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from nr_attachment_observer_adapter import OptionalEnrichmentEvidence
from nr_attachment_observation_sidecar_candidate import persist_sidecar, _read, SIDECAR


class RunObservation:
    def __init__(self, ctx, run, list_complete):
        self.ctx, self.run = ctx, Path(run)
        raw = json.loads(_read(self.run / "raw.json"))
        if raw.get("list_complete") is not list_complete or not isinstance(raw.get("rows"), list):
            raise ValueError("invalid independent raw evidence")
        self.raw = {r["공고번호"]: r for r in raw["rows"]}
        if len(self.raw) != len(raw["rows"]):
            raise ValueError("duplicate raw notice")
        self.complete = list_complete is True
        self.results = {}
        self.pending = None

    def enrich(self, row):
        self.pending = None
        try:
            observer = OptionalEnrichmentEvidence(self.ctx, row,
                self.raw.get(row["공고번호"]), self.complete, self.run)
        except Exception:
            observer = None
        if observer is None:
            return self.ctx["enrich_joint_info"](row)
        self.pending = (row, observer)
        # Never catch and replay original enrichment exceptions.
        with observer:
            return self.ctx["enrich_joint_info"](row)

    def capture(self, row):
        pending, self.pending = self.pending, None
        try:
            if pending is None or pending[0] is not row:
                return
            key = (row["validation_scope"], row["공고번호"])
            if key in self.results:
                self.results[key] = None
                return
            self.results[key] = pending[1].finish(row["source_files"])
        except Exception:
            # Missing result is an explicit UNVERIFIED row in the sidecar.
            return

    def commit(self, report, data_root):
        """Return evidence status only. Preserve source and any conflicting file."""
        try:
            if self.pending is not None:
                raise ValueError("unfinished observation")
            report, data_root = Path(report), Path(data_root)
            if data_root.is_symlink() or report.parent != data_root or not data_root.is_dir():
                raise ValueError("unsafe outbox root")
            result = persist_sidecar(self.run, report, self.results)
            payload = _read(self.run / SIDECAR)
            if hashlib.sha256(payload).hexdigest() != result["sha256"]:
                raise ValueError("local evidence changed")
        except Exception:
            return {"status": "UNVERIFIED", "local": "UNVERIFIED",
                    "outbox": "NOT_PUBLISHED"}
        try:
            target_dir = data_root / "nr-attachment-observation"
            target_dir.mkdir(mode=0o700, exist_ok=True)
            if target_dir.is_symlink() or not target_dir.is_dir():
                raise ValueError("unsafe observation directory")
            dest = target_dir / ("NR_ATTACHMENT_OBSERVATION_" + self.run.name + ".json")
            # Stage outside the synchronized outbox. Publish a complete inode
            # without overwriting any previous evidence.
            with tempfile.NamedTemporaryFile(dir=data_root.parent.parent,
                    prefix=".nr-observation-export-", delete=False) as stream:
                temp = Path(stream.name)
                try:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                    try:
                        os.link(temp, dest, follow_symlinks=False)
                        outcome = "CREATED"
                    except FileExistsError:
                        if _read(dest) != payload:
                            raise ValueError("conflicting observation retained")
                        outcome = "ALREADY_PRESENT"
                    if _read(dest) != payload:
                        raise ValueError("outbox readback mismatch")
                    fd = os.open(target_dir, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                finally:
                    temp.unlink(missing_ok=True)
            return {"status": "UNVERIFIED", "local": result["outcome"],
                    "outbox": outcome, "sha256": result["sha256"]}
        except Exception:
            return {"status": "UNVERIFIED", "local": result["outcome"],
                    "outbox": "UNVERIFIED", "sha256": result["sha256"]}


def integrate_source(source):
    """Surgical candidate patch for a verified NO_SEND source; no filesystem writes."""
    replacements = [
        ("records=[]\n",
         "records=[]\n"
         "nr_observer=None\n"
         "try:\n"
         " from nr_attachment_run_candidate import RunObservation\n"
         " nr_observer=RunObservation(ctx,RUN,scope_complete)\n"
         "except Exception:\n"
         " print('[NR_OBSERVATION] SETUP_UNVERIFIED',flush=True)\n"),
        (" ctx['enrich_joint_info'](row)\n",
         " if nr_observer is None:ctx['enrich_joint_info'](row)\n"
         " else:nr_observer.enrich(row)\n"),
        (" if not attachment_evidence_complete(row):\n",
         " if nr_observer is not None:nr_observer.capture(row)\n"
         " if not attachment_evidence_complete(row):\n"),
        ("print(json.dumps({k:v for k,v in report.items() if k not in ('records','historical_fixture_records')},ensure_ascii=False,indent=2))\n",
         "if nr_observer is not None:\n"
         " print('[NR_OBSERVATION]',json.dumps(nr_observer.commit(OUT/'data'/name,OUT/'data'),ensure_ascii=True),flush=True)\n"
         "print(json.dumps({k:v for k,v in report.items() if k not in ('records','historical_fixture_records')},ensure_ascii=False,indent=2))\n"),
    ]
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError("unverified source anchor")
        source = source.replace(old, new)
    compile(source, "<NO_SEND_candidate>", "exec")
    return source
