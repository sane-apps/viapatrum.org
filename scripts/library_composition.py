"""Build download ZIPs using the exact verified audio in R2. No second archive on disk.

ZipFile writes real uncompressed archive bytes to a non-seekable sink. Each
8 MiB part is described by ZIP headers and byte ranges of its source books.
The publisher and bucket independently hash every part before the multipart
upload is committed. Only the small recipe and progress receipt persist.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
import urllib.request
import zipfile

PART_SIZE = 8 * 1024 * 1024
AUDIO_KEY = re.compile(r"audio/[a-z0-9][a-z0-9._-]{0,180}\.m4b")
ZIP_KEY = re.compile(r"bundles/via-patrum-audiobooks-[1-9][0-9]*-[a-z0-9-]+\.zip")


class Sink:
    def __init__(self, limit=PART_SIZE):
        self.limit = limit
        self.digest = hashlib.sha256()
        self.parts = []
        self.pieces = []
        self.current = hashlib.sha256()
        self.size = self.fill = 0
        self.member = None
        self.offset = 0

    def write(self, block):
        view = memoryview(block)
        while view:
            data = view[:self.limit - self.fill]
            view = view[len(data):]
            self.digest.update(data)
            self.current.update(data)
            self.size += len(data)
            self.fill += len(data)
            if self.member is None:
                # The central directory alone uses at least two writes per title.
                # Coalesce neighbouring literals for collections of 90+ short works.
                if not self.pieces or "literal" not in self.pieces[-1]:
                    self.pieces.append({"literal": bytearray()})
                self.pieces[-1]["literal"].extend(data)
            else:
                if self.pieces and self.pieces[-1].get("key") == self.member:
                    self.pieces[-1]["length"] += len(data)
                else:
                    self.pieces.append({"key": self.member, "start": self.offset, "length": len(data)})
                self.offset += len(data)
            if self.fill == self.limit:
                self.finish_part()
        return len(block)

    def finish_part(self):
        if self.fill:
            for piece in self.pieces:
                if "literal" in piece:
                    piece["literal"] = base64.b64encode(piece["literal"]).decode("ascii")
            self.parts.append({"bytes": self.fill, "pieces": self.pieces, "sha256": self.current.hexdigest()})
            self.pieces, self.fill, self.current = [], 0, hashlib.sha256()

    def flush(self):
        pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def cloud_audio(api, token, row):
    """Read directly from the authenticated storage API. Never forward credentials."""
    if not AUDIO_KEY.fullmatch(row["key"]):
        raise ValueError("unexpected source outside the audiobook shelf")
    req = urllib.request.Request(api + row["key"], headers={"Authorization": "Bearer " + token})
    return urllib.request.build_opener(NoRedirect).open(req, timeout=90)


def preflight(rows, max_bytes, limit=PART_SIZE):
    """Count actual payload ranges, UTF-8 headers, descriptors and ZIP64 overhead."""
    # Match the non-seekable ZipFile writer. No source data is read here.
    names = set()
    ranges = {}
    offset = central = 0
    for row in sorted(rows, key=lambda item: (item["name"], item["key"])):
        name = member_name(row, names)
        length = row["bytes"]
        name_bytes = len(name.encode("utf-8"))
        if name_bytes > 65535 or length <= 0:
            raise ValueError("bad audio member")
        wide = length * 1.05 > zipfile.ZIP64_LIMIT
        offset += 30 + name_bytes + (20 if wide else 0)
        if offset + length > max_bytes:
            raise ValueError("split archive before upload")
        for i in range(offset // limit, (offset + length - 1) // limit + 1):
            ranges[i] = ranges.get(i, 0) + 1
            if ranges[i] > 40:
                raise ValueError("split collection before exceeding 40 books in one part")
        offset += length + (24 if wide else 16)
        central += 46 + name_bytes + (20 if length > zipfile.ZIP64_LIMIT else 0)
    size = offset + central + 22
    if len(rows) > zipfile.ZIP_FILECOUNT_LIMIT or offset > zipfile.ZIP64_LIMIT or central > zipfile.ZIP64_LIMIT:
        size += 76
    # Bound even a part that contains the entire directory and 40 UTF-8 names.
    if size > max_bytes or central + 22 > 65536:
        raise ValueError("split archive before upload")
    return size


def member_name(row, seen):
    key, name = row["key"], row["name"]
    if name in seen:
        name = f"{Path(name).stem} [{Path(key).stem}].m4b"
    if name in seen or "/" in name or "\\" in name or "\x00" in name or not name.endswith(".m4b"):
        raise ValueError("unsafe or duplicate book name")
    seen.add(name)
    return name


def plan(rows, source, max_bytes, limit=PART_SIZE):
    sink = Sink(limit)
    seen, keys = set(), set()
    if not rows or sum(r["bytes"] for r in rows) > max_bytes:
        raise ValueError("missing or oversized set of audiobooks")
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED) as archive:
        for row in sorted(rows, key=lambda item: (item["name"], item["key"])):
            key, name = row["key"], row["name"]
            if not AUDIO_KEY.fullmatch(key) or key in keys or row["bytes"] <= 0:
                raise ValueError("bad or duplicate audio member")
            name = member_name(row, seen)
            keys.add(key)
            # Fixed ZIP timestamps make an interrupted run fully reproducible.
            info = zipfile.ZipInfo(name)
            info.file_size = row["bytes"]
            digest = hashlib.sha256()
            with source(row) as stream, archive.open(info, "w") as book:
                sink.member, sink.offset = key, 0
                try:
                    while block := stream.read(1 << 20):
                        if sink.offset + len(block) > row["bytes"]:
                            raise ValueError(f"unexpected bytes in {key}")
                        digest.update(block)
                        book.write(block)
                    if sink.offset != row["bytes"] or digest.hexdigest() != row["sha256"]:
                        raise ValueError(f"unverified contents for {key}")
                finally:
                    sink.member = None
    sink.finish_part()
    if sink.size > max_bytes:
        raise ValueError("split archive before upload")
    if any(len(p["pieces"]) > 81 or len(json.dumps(p)) > 128 * 1024
           or sum("key" in part for part in p["pieces"]) > 40 for p in sink.parts):
        raise ValueError("too many input ranges in a single part")
    return {"bytes": sink.size, "parts": sink.parts, "sha256": sink.digest.hexdigest()}


def validate_recipe(recipe, rows, max_bytes, limit=PART_SIZE):
    """Reject malformed progress before requesting any write."""
    parts = recipe["parts"]
    if (not parts or not re.fullmatch(r"[a-f0-9]{64}", recipe["sha256"])
            or not 0 < recipe["bytes"] <= max_bytes or sum(p["bytes"] for p in parts) != recipe["bytes"]):
        raise ValueError("invalid ZIP receipt")
    offsets = {r["key"]: 0 for r in rows}
    for index, part in enumerate(parts):
        if not 0 < part["bytes"] <= limit or (index < len(parts) - 1 and part["bytes"] != limit):
            raise ValueError("invalid multipart length")
        if not re.fullmatch(r"[a-f0-9]{64}", part["sha256"]):
            raise ValueError("invalid part checksum")
        length = 0
        for p in part["pieces"]:
            if "literal" in p:
                length += len(base64.b64decode(p["literal"], validate=True))
                continue
            if p["key"] not in offsets or p["start"] != offsets[p["key"]] or p["length"] < 1:
                raise ValueError("missing or repeated range")
            offsets[p["key"]] += p["length"]
            length += p["length"]
        if length != part["bytes"]:
            raise ValueError("part size mismatch")
    if any(offsets[r["key"]] != r["bytes"] for r in rows):
        raise ValueError("incomplete book")


def fingerprint(recipe):
    return hashlib.sha256(json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def publish(item, rows, checkpoint, persist, request, source, max_bytes):
    """Restart exactly once when storage explicitly reports a lost multipart session."""
    def resume(state):
        try:
            return _publish(item, rows, state, persist, request, source, max_bytes)
        except ExpiredUpload as error:
            saved = error.state
            if saved.get("restarted"):
                raise ValueError("repeatedly expired upload needs review") from error
            saved.pop("upload", None)
            saved.update(accepted=[], restarted=True)
            persist(saved)
            return resume(saved)
    return resume(checkpoint)


class ExpiredUpload(RuntimeError):
    """The bucket has explicitly rejected this upload ID."""


def _publish(item, rows, checkpoint, persist, request, source, max_bytes):
    key = item["key"]
    if not ZIP_KEY.fullmatch(key) or item["count"] != len(rows):
        raise ValueError("invalid book collection")
    state = dict(checkpoint)
    if state and (state.get("members") != item["member_sha256"] or state.get("key") != key):
        # Leave any in-flight upload separate from the revised edition.
        state = {}
    if not state:
        recipe = plan(rows, source, max_bytes)
        state = {"key": key, "members": item["member_sha256"], "recipe": recipe,
                 "recipe_sha256": fingerprint(recipe), "accepted": []}
        persist(state)
    recipe = state["recipe"]
    if state.get("recipe_sha256") != fingerprint(recipe):
        raise ValueError("changed ZIP receipt")
    validate_recipe(recipe, rows, max_bytes)
    size, digest = recipe["bytes"], recipe["sha256"]
    written = dict(item, sha256=digest, bytes=size, uploaded=True)

    def send(action, **kwargs):
        try:
            return request(action, **kwargs)
        except ExpiredUpload as error:
            error.state = state
            raise

    def verified():
        head = request("head")
        return head.get("key") == key and head.get("size") == size and head.get("sha256") == digest

    # Also handles a lost response from an earlier, successful completion.
    if verified():
        return written
    if not state.get("upload"):
        state["upload"] = request("create", sha256=digest)["upload"]
        persist(state)
    accepted = state["accepted"]
    if (not state["upload"] or len(accepted) > len(recipe["parts"]) or
            any(r.get("n") != i or r.get("sha256") != recipe["parts"][i-1]["sha256"] or not r.get("etag")
                for i,r in enumerate(accepted, 1))):
        raise ValueError("invalid part acknowledgement")
    for n, part in enumerate(recipe["parts"], 1):
        if n <= len(accepted):
            continue
        receipt = send("compose", upload=state["upload"], n=n, payload=part)
        if receipt.get("n") != n or receipt.get("sha256") != part["sha256"] or not receipt.get("etag"):
            raise ValueError("part readback does not match planned bytes")
        accepted.append(receipt)
        persist(state)
        if n == 1 or n % 20 == 0:
            print(f"  {key}: {n}/{len(recipe['parts'])} archive parts verified", flush=True)
    try:
        send("complete", upload=state["upload"], payload={"parts": accepted})
    except (Exception, SystemExit):
        if verified():
            return written
        raise
    if not verified():
        raise ValueError("assembled ZIP did not pass size and checksum readback")
    return written
