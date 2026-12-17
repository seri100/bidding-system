#!/usr/bin/env python3
"""Back up and patch only error context in existing Pi code (Python 3.7).

Does not import main_send, run collection, send messages, or restart services.
Unknown code structures cause an abort before modifying files.
"""
import argparse
import ast
from datetime import datetime
import io
import os
from pathlib import Path
import shutil
import tempfile
import tokenize

MARKER = 'API_FAILURE_CONTEXT_20261217'


def function(source, name):
    matches = [node for node in ast.parse(source).body
               if isinstance(node, ast.FunctionDef) and node.name == name]
    if len(matches) != 1:
        raise ValueError('Expected one ' + name + ' function')
    return matches[0]


def patch_adapter(source):
    node = function(source, 'install')
    if MARKER in source:
        if '_n_data_contextual_request(request)' not in source:
            raise ValueError('Adapter marker is incomplete')
        return source
    if not node.args.args or node.args.args[0].arg != 'request':
        raise ValueError('Unknown API adapter signature')
    first = node.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Str):
        if len(node.body) < 2:
            raise ValueError('Adapter has no body after docstring')
        first = node.body[1]
    lines = source.splitlines(True)
    pos = first.lineno - 1
    indent = lines[pos][:len(lines[pos]) - len(lines[pos].lstrip())]
    addition = [indent + '# ' + MARKER + '\n',
                indent + 'from g2b_error_context import contextual_request as _n_data_contextual_request\n',
                indent + 'request = _n_data_contextual_request(request)\n']
    return ''.join(lines[:pos] + addition + lines[pos:])


def patch_main(source):
    node = function(source, 'fetch_pages')
    if any(isinstance(n, ast.Name) and n.id == '_n_data_failure_detail' for n in ast.walk(node)):
        return source
    candidates = []
    for trial in ast.walk(node):
        if not isinstance(trial, ast.Try) or len(trial.handlers) != 1 or trial.orelse or trial.finalbody:
            continue
        handler = trial.handlers[0]
        if not handler.name or not isinstance(handler.type, ast.Name) or handler.type.id != 'Exception':
            continue
        if any(isinstance(n, ast.Str) and 'API collection incomplete:' in n.s for n in ast.walk(handler)):
            candidates.append(handler)
    if len(candidates) != 1:
        raise ValueError('Unknown fetch_pages exception handler')
    handler = candidates[0]
    lines = source.splitlines(True)
    first = handler.lineno - 1
    indent = lines[first][:len(lines[first]) - len(lines[first].lstrip())]
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    begun, depth, end = False, 0, None
    for token in tokens:
        if token.start[0] <= handler.lineno:
            continue
        if token.type == tokenize.INDENT:
            begun = True
            depth += 1
        elif token.type == tokenize.DEDENT and begun:
            depth -= 1
            if depth == 0:
                end = token.start[0] - 1
                break
    if end is None:
        raise ValueError('Cannot determine exception block boundary')
    inner = indent + '    '
    body = [indent + 'except Exception as ' + handler.name + ':\n',
            inner + '# ' + MARKER + '\n',
            inner + 'from g2b_error_context import collection_failure_detail as _n_data_failure_detail\n',
            inner + '_n_data_detail = _n_data_failure_detail(' + handler.name + ', url, page)\n',
            inner + 'log("[API][ERR] " + _n_data_detail)\n',
            inner + 'raise RuntimeError("API collection incomplete: " + _n_data_detail) from None\n', '\n']
    return ''.join(lines[:first] + body + lines[end:])


def atomic_write(path, data, reference=None):
    owner = (reference or path).stat()
    fd, temporary = tempfile.mkstemp(prefix='.api-context-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), owner.st_mode & 0o777)
            if hasattr(os, 'fchown') and os.geteuid() == 0:
                os.fchown(stream.fileno(), owner.st_uid, owner.st_gid)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def apply(base, module):
    base, module = Path(base), Path(module)
    paths = [base / 'g2b_error_context.py', base / 'g2b_api02.py', base / 'main_send.py']
    if any(path.is_symlink() for path in paths):
        raise ValueError('Refusing symlink targets')
    old = {path: path.read_bytes() if path.exists() else None for path in paths}
    helper = module.read_bytes()
    adapter = patch_adapter(old[paths[1]].decode('utf-8-sig')).encode('utf-8')
    main = patch_main(old[paths[2]].decode('utf-8-sig')).encode('utf-8')
    desired = dict(zip(paths, [helper, adapter, main]))
    for path, content in desired.items():
        compile(content, str(path), 'exec')
    changed = [path for path in paths if old[path] != desired[path]]
    if not changed:
        print('[OK] API failure context already installed')
        return
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backups = {}
    # Finish every backup before any replacement.
    for path in changed:
        if old[path] is not None:
            backup = Path(str(path) + '.bak_api_context_' + stamp)
            shutil.copy2(str(path), str(backup))
            backups[path] = backup
    attempted = []
    try:
        for path in changed:
            if (path.read_bytes() if path.exists() else None) != old[path]:
                raise RuntimeError('Source changed during preparation; aborting')
            attempted.append(path)
            atomic_write(path, desired[path], path if old[path] is not None else paths[2])
    except Exception:
        for path in reversed(attempted):
            if old[path] is None:
                if path.exists():
                    path.unlink()
            else:
                atomic_write(path, old[path], backups[path])
        raise
    for path, backup in backups.items():
        print('[BACKUP] ' + str(backup))
    print('[OK] API failure context installed; syntax passed; files=%d' % len(changed))
    print('[INFO] No collection, messages or service restart performed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='/home/pi/n_data')
    parser.add_argument('--module', default=str(Path(__file__).resolve().parents[1] / 'g2b_error_context.py'))
    args = parser.parse_args()
    apply(args.base, args.module)
