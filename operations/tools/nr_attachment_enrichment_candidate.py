"""Bind a NO_SEND enrichment's consumed official payload and extracted notice to its archive candidate.

Use only in a private, locked, single-threaded collector namespace. The original
enrichment, downloads, text converter, row and archive behavior are unchanged.
This observer is NOT an archive reuse decision or an integrity PASS. Official
attachment-count evidence and real consumer compatibility are still required.
"""
import hashlib
import os
import re
import stat
from pathlib import Path
from copy import deepcopy
from nr_attachment_capture_candidate import Capture


def _fingerprint(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("not a regular input")
    with p.open("rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
            raise ValueError("empty or special input")
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        after = os.fstat(f.fileno())
    end = p.stat()
    key = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns)
    if key(before) != key(after) or key(after) != key(end):
        raise ValueError("input changed while reading")
    return (before.st_size, h.hexdigest())


class _HTTPObserver:
    def __init__(self, owner, original):
        self.owner, self.original = owner, original

    def __getattr__(self, name):
        return getattr(self.original, name)

    def post(self, url, *args, **kwargs):
        c = self.owner
        if url == c.detail_url:
            c.detail_posts += 1
            try:
                c.detail_payload_ok = (c.detail_posts == 1 and not args
                                       and kwargs.get("data") == c.expected_payload)
            except Exception:
                c.detail_payload_ok = False
        return self.original.post(url, *args, **kwargs)


class EnrichmentCapture(Capture):
    """Observe the real enrich function, including its deliberate detail-key pop.

    Call finish(source_files) after the original converter's text file and row
    source_text_sha256 have been recorded. The original row is never reinserted
    with consumed detail arguments. Internal proof is reconstructed only on a
    private copy, and only after checking exact submitted detail payload.
    """
    def __init__(self, ctx, row, raw_row, list_complete, run):
        super().__init__(ctx, row, raw_row, list_complete, run)
        self.expected_payload = deepcopy(self.details)
        self.detail_url = ctx["DETAIL_URL"]
        self.detail_posts = 0
        self.detail_payload_ok = False
        self.chosen = None
        self.choose_calls = 0
        self.notice_calls = 0
        self.converter_calls = 0
        self.notice_destination = None
        self.notice_fingerprint = None
        self.text_sha256 = None
        self.extra_errors = []

    def __enter__(self):
        self.http = self.ctx["HTTP"]
        self.choose = self.ctx["choose_notice_link"]
        self.notice = self.ctx["download_notice"]
        self.converter = self.ctx["hwp_to_text"]
        super().__enter__()
        self.ctx["HTTP"] = _HTTPObserver(self, self.http)
        self.ctx["choose_notice_link"] = self._choose
        self.ctx["download_notice"] = self._notice
        self.ctx["hwp_to_text"] = self._converter
        return self

    def __exit__(self, typ, value, tb):
        self.ctx["HTTP"] = self.http
        self.ctx["choose_notice_link"] = self.choose
        self.ctx["download_notice"] = self.notice
        self.ctx["hwp_to_text"] = self.converter
        return super().__exit__(typ, value, tb)

    def _choose(self, html):
        value = self.choose(html)
        self.choose_calls += 1
        try:
            if (self.choose_calls != 1 or not value
                    or hashlib.sha256(html.encode("utf-8")).hexdigest() != self.detail_sha256
                    or tuple(value) not in self.links):
                raise ValueError("chosen link is unverified")
            self.chosen = tuple(value)
        except (ValueError, TypeError, AttributeError):
            self.extra_errors.append("NOTICE_SELECTION_UNVERIFIED")
        return value

    def _notice(self, link, destination, *args, **kwargs):
        self.notice_calls += 1
        result = self.notice(link, destination, *args, **kwargs)
        try:
            if self.notice_calls != 1 or tuple(link) != self.chosen:
                raise ValueError("separate download differs")
            self.notice_destination = Path(destination)
            self.notice_fingerprint = _fingerprint(destination)
        except (ValueError, TypeError, OSError):
            self.extra_errors.append("NOTICE_DOWNLOAD_UNVERIFIED")
        return result

    def _converter(self, path, *args, **kwargs):
        self.converter_calls += 1
        before = None
        try:
            if (self.converter_calls != 1 or Path(path) != self.notice_destination
                    or _fingerprint(path) != self.notice_fingerprint):
                raise ValueError("converter input differs")
            before = self.notice_fingerprint
        except (ValueError, TypeError, OSError):
            self.extra_errors.append("CONVERTER_INPUT_UNVERIFIED")
        result = self.converter(path, *args, **kwargs)
        try:
            if before is None or _fingerprint(path) != before or not isinstance(result, str) or not result.strip():
                raise ValueError("conversion evidence incomplete")
            self.text_sha256 = hashlib.sha256(result.encode("utf-8")).hexdigest()
        except (ValueError, TypeError, OSError):
            self.extra_errors.append("CONVERTER_OUTPUT_UNVERIFIED")
        return result

    def finish(self, source_files):
        # Real enrichment consumes _상세인자 via pop. Do not modify the real row.
        original = self.row
        payload_ok = (self.detail_posts == 1 and self.detail_payload_ok
                      and "_상세인자" not in original and self.expected_payload == self.raw_details
                      and self.expected_payload == self.details)
        if payload_ok:
            self.row = dict(original)
            self.row["_상세인자"] = self.expected_payload
        try:
            result = super().finish(source_files)
        finally:
            self.row = original
        reasons = list(result["reasons"]) + self.extra_errors
        if not payload_ok:
            reasons.append("DETAIL_PAYLOAD_CONSUMPTION_UNVERIFIED")
        match = []
        if self.chosen is not None:
            match = [x for x in result["mapping"] if (
                x["official_file_id"], x["official_original_name"], x["official_directory_id"]
            ) == self.chosen]
        if (self.choose_calls != 1 or self.notice_calls != 1 or self.converter_calls != 1
                or len(match) != 1 or self.notice_fingerprint is None
                or (match and self.notice_fingerprint != (match[0]["bytes"], match[0]["sha256"]))
                or original.get("공고문파일명") != (self.chosen[1] if self.chosen else None)):
            reasons.append("ARCHIVED_NOTICE_CONVERTER_BINDING_UNVERIFIED")
        try:
            root = self.run / "text"
            if (root.is_symlink() or not self.text_sha256 or not isinstance(self.bid, str)
                    or not re.fullmatch(r"\d{4}-\d{2}-\d{6}-\d{2}", self.bid)
                    or original.get("source_text_sha256") != self.text_sha256
                    or _fingerprint(root / (self.bid + ".txt"))[1] != self.text_sha256):
                raise ValueError("text evidence differs")
        except (ValueError, OSError, TypeError):
            reasons.append("RECORDED_TEXT_BINDING_UNVERIFIED")
        if reasons:
            result.update(status="UNVERIFIED", mapping=[], reasons=sorted(set(reasons)),
                          chosen_notice=None)
        else:
            result.update(status="EXPOSED_MAPPING_AND_NOTICE_CANDIDATE",
                          chosen_notice=match[0], reasons=[])
        result["source_text_sha256"] = self.text_sha256
        result["official_attachment_count_verified"] = False
        result["archive_reuse_allowed"] = False
        result["production_send_allowed"] = False
        return result
