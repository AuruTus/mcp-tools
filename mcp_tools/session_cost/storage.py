"""Local maintenance storage. MCP readers never lock or create files."""

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from .discovery import _local_file, history_root, valid_id
from .observations import antigravity, codex, fingerprint, gap, initial

VERSION = 1


def data_root():
    return Path(
        os.environ.get("MCP_TOOLS_DATA_DIR") or Path(__file__).resolve().parents[2] / "data"
    ).expanduser()


@contextmanager
def locked(directory):
    import fcntl

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+"
    ) as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def write(path, value):
    body = encode(value)
    raw = encode(dict(version=VERSION, checksum=hashlib.sha256(body).hexdigest(), data=value))
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            os.replace(temp, path)
            fd = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temp.unlink(missing_ok=True)


def load(path, limit=None):
    with path.open("rb") as f:
        raw = f.read(limit + 1 if limit else -1)
    if limit and len(raw) > limit:
        raise ValueError("oversized data")
    doc = json.loads(raw)
    if (
        not isinstance(doc, dict)
        or doc.get("version") != VERSION
        or not isinstance(doc.get("data"), dict)
        or doc.get("checksum") != hashlib.sha256(encode(doc["data"])).hexdigest()
    ):
        raise ValueError("invalid or incompatible local data")
    return doc["data"]


def histories(provider):
    root = history_root(provider)
    if not root.is_dir():
        raise ValueError("history directory unavailable")
    pattern = (
        "**/rollout-*.jsonl"
        if provider == "codex"
        else "brain/*/.system_generated/logs/transcript.jsonl"
    )
    files = {}
    for path in root.glob(pattern):
        uid = path.stem[-36:] if provider == "codex" else path.parents[2].name
        if valid_id(uid) and _local_file(path, root):
            if uid in files:
                raise ValueError("ambiguous duplicate session files")
            files[uid] = path
    return files


def signature(stat):
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def prefix(stream, size):
    digest = hashlib.sha256()
    while size:
        block = stream.read(min(size, 1024 * 1024))
        if not block:
            raise OSError("history truncated during read")
        digest.update(block)
        size -= len(block)
    return digest


def scan(provider, uid, path, old=None, *, on_request=None):
    """Return one replacement contribution. Only newline-terminated records commit."""
    sig = signature(path.stat())
    if old and sig == old["signature"]:
        return old, "skipped"
    state = initial()
    mode = "scanned"
    parser = codex if provider == "codex" else antigravity
    with path.open("rb") as stream:
        sig = signature(os.fstat(stream.fileno()))
        digest = hashlib.sha256()
        if old and sig[:2] == old["signature"][:2] and sig[2] >= old["offset"]:
            check = prefix(stream, old["offset"])
            if check.hexdigest() == old["digest"]:
                state = deepcopy(old["state"])
                digest = check
                mode = "appended"
            else:
                stream.seek(0)
        offset = stream.tell()
        while offset < sig[2]:
            line = stream.readline(min(8 * 1024 * 1024, sig[2] - offset))
            if not line.endswith(b"\n"):
                if stream.tell() >= sig[2]:
                    break
                before = digest.copy()
                while line and not line.endswith(b"\n"):
                    digest.update(line)
                    line = stream.readline(min(1024 * 1024, sig[2] - stream.tell()))
                if not line:
                    digest = before
                    break
                digest.update(line)
                offset = stream.tell()
                gap(state, "oversized")
                continue
            digest.update(line)
            offset = stream.tell()
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                gap(state, "malformed")
                continue
            if isinstance(row, dict):
                previous = state["valid"]
                parser(state, row, uid)
                if on_request and state["valid"] > previous:
                    on_request(state)
            else:
                gap(state, "malformed")
        end = signature(path.stat())
        if sig[:2] != end[:2] or end[2] < sig[2] or (end[2] == sig[2] and end != sig):
            raise OSError("history changed during scan, retry")
    return dict(signature=sig, offset=offset, digest=digest.hexdigest(), state=state), mode


def session_key(provider, uid):
    return fingerprint(provider + ":" + uid)
