#!/usr/bin/env python3
"""Read-only inventory of byte-identical files; never delete or rename anything."""
import argparse
import hashlib
import json
import os
import stat
from collections import defaultdict
from pathlib import Path

def fingerprint(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)

def digest(path, initial):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as f:
        opened = os.fstat(f.fileno())
        if not stat.S_ISREG(opened.st_mode) or fingerprint(opened) != fingerprint(initial):
            raise ValueError("changed_before_read")
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        if fingerprint(os.fstat(f.fileno())) != fingerprint(initial):
            raise ValueError("changed_during_read")
    if fingerprint(path.lstat()) != fingerprint(initial):
        raise ValueError("changed_after_read")
    return h.hexdigest()

def audit(root, max_hash_bytes):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("root must be an existing non-symlink directory")
    sizes, names = defaultdict(list), defaultdict(list)
    errors, skipped = [], []
    count = total = hashed = 0

    def walk_error(e):
        errors.append({"path": str(e.filename or ""), "reason": type(e).__name__})

    for parent, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        dirs.sort()
        for name in dirs[:]:
            path = Path(parent) / name
            try:
                if path.is_symlink():
                    dirs.remove(name)
                    skipped.append({"path": path.relative_to(root).as_posix(), "reason": "symlink_directory"})
            except OSError as e:
                dirs.remove(name)
                errors.append({"path": path.relative_to(root).as_posix(), "reason": type(e).__name__})
        for name in sorted(files):
            path = Path(parent) / name
            rel = path.relative_to(root).as_posix()
            try:
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode):
                    skipped.append({"path": rel, "reason": "not_regular_file"})
                    continue
            except OSError as e:
                errors.append({"path": rel, "reason": type(e).__name__})
                continue
            count += 1
            total += st.st_size
            sizes[st.st_size].append((path, st))
            names[name].append((rel, st.st_size))
    groups = []
    budget_skipped = 0
    for size, members in sorted(sizes.items()):
        if len(members) < 2:
            continue
        # Equal sizes are only candidates; hash actual bytes even for different filenames.
        matches = defaultdict(list)
        for path, initial in members:
            if hashed + size > max_hash_bytes:
                budget_skipped += 1
                continue
            hashed += size
            rel = path.relative_to(root).as_posix()
            try:
                key = digest(path, initial)
                matches[key].append((rel, initial))
            except (ValueError, OSError) as e:
                errors.append({"path": rel, "reason": str(e) if isinstance(e, ValueError) else type(e).__name__})
        for sha, copies in sorted(matches.items()):
            if len(copies) < 2:
                continue
            identities = {(s.st_dev, s.st_ino) for _, s in copies if s.st_ino}
            # Some mounted filesystems return inode zero or unstable identities.
            has_inode = all(s.st_ino for _, s in copies)
            groups.append({
                "sha256": sha, "size": size, "paths": [p for p, _ in copies],
                "distinct_reported_inodes": len(identities) if has_inode else None,
                "logical_repeated_bytes": size * (len(copies) - 1),
                "disposition": "review_notice_revision_and_evidence_references",
            })
    # Same filenames with different sizes are not byte-identical.
    name_conflicts = [{"filename": name, "paths": [p for p, _ in rows]}
                      for name, rows in sorted(names.items())
                      if len({size for _, size in rows}) > 1]
    return {
        "status": "partial" if errors or budget_skipped or skipped else "complete",
        "regular_files": count, "logical_total_bytes": total,
        "hash_read_budget_bytes": max_hash_bytes, "hash_read_requested_bytes": hashed,
        "unhashed_candidate_files": budget_skipped, "errors": errors,
        "skipped_nonregular_files": skipped,
        "identical_content_groups": groups,
        "logical_repeated_paths": sum(len(g["paths"]) - 1 for g in groups),
        "logical_repeated_bytes": sum(g["logical_repeated_bytes"] for g in groups),
        "same_filename_different_sizes": name_conflicts,
        "physical_bytes_reclaimable": None,
    }

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--max-hash-bytes", type=int, default=2 * 1024**3)
    args = p.parse_args()
    if args.max_hash_bytes < 0:
        p.error("max-hash-bytes must be nonnegative")
    try:
        result = audit(args.directory, args.max_hash_bytes)
    except (OSError, ValueError) as e:
        p.error(str(e))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "complete" else 2

if __name__ == "__main__":
    raise SystemExit(main())
