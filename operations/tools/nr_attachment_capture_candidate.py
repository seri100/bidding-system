"""Observe a single isolated NO_SEND attachment-save call without changing its result.

Requires a private, single-threaded collector function namespace and a fresh,
trusted, locked per-run directory. No scheduler, network, archive writes, reuse,
or production changes are implemented here. A candidate records only identity
of exposed download controls and successful transfers; independent official
attachment completeness and archive-consumer compatibility remain necessary.
"""
import hashlib
import re
from pathlib import Path
from html.parser import HTMLParser
from nr_attachment_identity_candidate import verify_mapping

# Strict, deliberately conservative interpretation of visible download controls.
_ARG = r"""(?:'([^'\r\n]*)'|"([^"\r\n]*)")"""
_CALL = re.compile(r"^\s*(?:javascript:\s*)?(?:return\s+)?download\s*\(\s*" +
                   r"\s*,\s*".join([_ARG] * 3) +
                   r"\s*\)\s*;?\s*(?:return\s+false\s*;?\s*)?$", re.I)
_MENTION = re.compile(r"\bdownload\s*\(", re.I)


class _Controls(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.invalid = False

    def handle_starttag(self, tag, attrs):
        if tag not in ("a", "button"):
            return
        relevant = [(k, v or "") for k, v in attrs if k in ("href", "onclick")]
        calls = [v for _, v in relevant if _MENTION.search(v)]
        if not calls:
            return
        if len(calls) != 1 or len({k for k, _ in relevant}) != len(relevant):
            self.invalid = True
            return
        match = _CALL.fullmatch(calls[0])
        if not match:
            self.invalid = True
            return
        groups = match.groups()
        self.links.append(tuple(groups[i] if groups[i] is not None else groups[i+1]
                                for i in (0, 2, 4)))


def exposed_links(html):
    if not isinstance(html, str):
        raise ValueError("detail HTML missing")
    parser = _Controls()
    parser.feed(html)
    parser.close()
    if parser.invalid or not parser.links or len(set(parser.links)) != len(parser.links):
        raise ValueError("unresolved or repeated exposed controls")
    return parser.links


class Capture:
    """Single-use context manager around enrichment using a private AST namespace.

    Example: with Capture(ctx, row, independent_raw_row, list_complete, run) as c:
                 ctx['enrich_joint_info'](row)
             observation = c.finish(row['source_files'])
    Capture does not assert official attachment counts or enable archive reuse.
    """
    def __init__(self, ctx, row, raw_row, list_complete, run):
        self.ctx, self.row = ctx, row
        self.bid = row.get("공고번호")
        self.raw_bid = raw_row.get("공고번호") if isinstance(raw_row, dict) else None
        self.details = dict(row.get("_상세인자") or {})
        self.raw_details = dict(raw_row.get("_상세인자") or {}) if isinstance(raw_row, dict) else {}
        self.list_complete = list_complete is True
        self.run = Path(run)
        self.calls = 0
        self.transfers = []
        self.links = []
        self.errors = []
        self.detail_sha256 = None
        self.closed = False
        self.entered = False
        self.done = False

    def __enter__(self):
        if self.entered:
            raise RuntimeError("capture is single-use")
        self.entered = True
        self.save = self.ctx["save_all_attachments"]
        self.download = self.ctx["download_attachment"]
        self.parse = self.ctx["parse_attachment_links"]
        if not all(callable(f) for f in (self.save, self.download, self.parse)):
            raise ValueError("missing private collector functions")
        self.ctx["save_all_attachments"] = self._save
        return self

    def __exit__(self, typ, value, tb):
        self.ctx["save_all_attachments"] = self.save
        self.closed = True
        if typ is not None:
            self.errors.append("ENRICHMENT_EXCEPTION")
        return False

    def _save(self, row, html):
        self.calls += 1
        if row is not self.row or self.calls != 1:
            self.errors.append("WRONG_OR_REPEAT_SAVE")
            return self.save(row, html)
        try:
            root = self.run / "attachments"
            directory = root / str(self.bid)
            if (not self.run.is_dir() or self.run.is_symlink() or root.is_symlink()
                    or Path(self.ctx["ATTACH_DIR"]).resolve() != root.resolve()
                    or directory.exists() or directory.is_symlink()):
                raise ValueError("nonfresh or untrusted directory")
            independent = exposed_links(html)
            actual = [tuple(x) for x in self.parse(html)]
            if actual != independent:
                raise ValueError("parser disagreement")
            self.links = independent
            self.detail_sha256 = hashlib.sha256(html.encode("utf-8")).hexdigest()
        except (ValueError, TypeError, OSError, KeyError, AttributeError):
            self.errors.append("EXPOSED_CONTROL_OR_DIRECTORY_UNVERIFIED")
        if self.ctx["download_attachment"] is not self.download:
            self.errors.append("UNEXPECTED_DOWNLOADER")
            return self.save(row, html)

        def observe(link, dest, *args, **kwargs):
            # The original downloader is invoked exactly once; errors propagate
            # into the original collector's existing failure handling.
            value = self.download(link, dest, *args, **kwargs)
            try:
                self.transfers.append((tuple(link), Path(dest)))
            except (TypeError, ValueError):
                self.errors.append("TRANSFER_OBSERVATION_INVALID")
            return value

        self.ctx["download_attachment"] = observe
        try:
            return self.save(row, html)
        finally:
            self.ctx["download_attachment"] = self.download

    def finish(self, source_files):
        if not self.closed or self.done:
            raise RuntimeError("finish once after enrichment")
        self.done = True
        reasons = list(self.errors)
        revision = self.raw_details.get("ggChasu")
        if (not self.list_complete or not self.details or self.bid != self.raw_bid
                or self.details != self.raw_details or not isinstance(revision, str)
                or not isinstance(self.bid, str) or self.bid.rsplit("-", 1)[-1] != revision):
            reasons.append("OFFICIAL_LIST_OR_REVISION_UNVERIFIED")
        if self.calls != 1 or self.detail_sha256 is None:
            reasons.append("SAVE_EVIDENCE_INCOMPLETE")
        if self.row.get("공고번호") != self.bid or self.row.get("_상세인자") != self.details:
            reasons.append("ROW_IDENTITY_CHANGED")
        mapped = []
        if not reasons:
            try:
                if (type(self.row.get("첨부파일수")) is not int
                        or type(self.row.get("첨부저장수")) is not int
                        or self.row["첨부파일수"] != len(self.links)
                        or self.row["첨부저장수"] != len(self.links)
                        or self.row.get("첨부실패내용")):
                    raise ValueError("incomplete original save")
                mapped = verify_mapping(self.bid, revision, self.links, self.transfers,
                                        self.run / "attachments" / self.bid, source_files)
            except (ValueError, TypeError, OSError, KeyError):
                reasons.append("TRANSFER_OR_MANIFEST_UNVERIFIED")
        return {
            "status": "EXPOSED_MAPPING_CANDIDATE" if not reasons else "UNVERIFIED",
            "reasons": sorted(set(reasons)),
            "detail_html_sha256": self.detail_sha256,
            "exposed_control_count": len(self.links),
            "fresh_transfer_count": len(self.transfers),
            "mapping": mapped,
            "official_attachment_count_verified": False,
            "archive_reuse_allowed": False,
            "production_send_allowed": False,
        }
