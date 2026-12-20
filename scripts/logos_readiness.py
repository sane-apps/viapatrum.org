#!/usr/bin/env python3
"""Compare one shipped reader snapshot with local Word packages and R2 receipts.

Read-only. This checks the published link manifest, not end-user downloads
or the owner's Logos Personal Book library. Print JSON for the review record.
"""
import argparse
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

import build_ebooks as be
import library_sync as ls

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DC = "{http://purl.org/dc/elements/1.1/}"
BIBLE_LINK = re.compile(r"\[\[([^\]]+?) >> Bible:[^\]]+\]\]")


def body_of(xml):
    """Read the body runs, ignoring the builder's formatting and section numbers."""
    active = False
    for p in ET.fromstring(xml).iter(W + "p"):
        style = p.find(W + "pPr/" + W + "pStyle")
        if style is not None and style.get(W + "val", "").startswith("Heading"):
            active = False
        runs = p.findall(W + "r")
        if not runs:
            continue
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        if text.startswith("[[@Headword:") and text.endswith("]]"):
            active = True
            continue
        if not active or runs[0].find(W + "rPr/" + W + "i") is not None:
            continue
        if len(runs) > 1 and runs[0].find(W + "rPr/" + W + "b") is not None:
            text = "".join(t.text or "" for r in runs[1:] for t in r.iter(W + "t"))
        if text:
            yield text


def inspect_package(path, site, sections, cover):
    paras = [p for sec in sections for p in sec["p"]]
    linked = [ls.linked(p, be.clean, path.stem, str(sec["id"])) for sec in sections
              for p in sec["p"] if be.clean(p["t"])]
    with zipfile.ZipFile(path) as package:
        docx, = [f for f in package.namelist() if f.endswith(".docx")]
        folder = docx.rsplit("/", 1)[0]
        package.read(folder + "/README.txt")
        package.read(folder + "/description.txt")
        cover_matches = cover.is_file() and package.read(folder + "/cover.jpg") == cover.read_bytes()
        with zipfile.ZipFile(io.BytesIO(package.read(docx))) as doc:
            meta = ET.fromstring(doc.read("docProps/core.xml"))
            xml = doc.read("word/document.xml")
    title = be.clean(site["title"])
    writer = be.clean(site["author"])
    title_ok = title == meta.findtext(DC + "title")
    writer_ok = writer == meta.findtext(DC + "creator")
    author_line = writer + (f" ({site['author_dates']})" if site["author_dates"] else "")
    byline_ok = any(t.text == author_line for t in ET.fromstring(xml).iter(W + "t"))
    actual = list(body_of(xml))
    expected = [be.clean(p["t"]) for p in paras if be.clean(p["t"])]
    plain = [BIBLE_LINK.sub(r"\1", x) for x in actual]
    return {
        "title": title_ok, "author": writer_ok, "byline": byline_ok, "cover": cover_matches,
        "csv_title_from_folder": folder.partition(" - ")[2] == title,
        "docx_paragraphs": len(actual),
        "reading_text": plain == expected,
        "body_and_links": actual == linked,
        "docx_links": sum(len(BIBLE_LINK.findall(x)) for x in actual),
    }


def inspect_snapshot(dist):
    app = dist / "app/v1"
    public = ls.load(dist / "data/library-files.json")
    shelf = (dist / "downloads/index.html").read_text()
    site = ls.site_catalog(app)
    standalone = [w["slug"] for w in ls.load(app / "catalog.json")["works"] if w.get("standalone")]
    manifest = ls.load(ls.WORD_MANIFEST)
    library = ls.load(ls.CATALOG)
    ledger = ls.load(ls.LEDGER)
    listed = {w["slug"]: w["files"]["word"] for w in library["works"] if "word" in w["files"]}
    rows = {}
    for slug, s in sorted(site.items()):
        if slug in standalone:
            continue
        key = f"word/{slug}.zip"
        entry = manifest["works"].get(slug, {})
        item = listed.get(slug, {})
        blob = (app / "works" / f"{slug}.json").read_bytes()
        sections = json.loads(blob)["sections"]
        paras = [p for sec in sections for p in sec["p"]]
        href = f'href="/dl/{key}"'
        root = dist / "works" / slug
        pages = [root / "index.html", *sorted(root.glob("book-*/index.html"))]
        info = {
            "shelf": href in shelf,
            "reader": any(path.is_file() and href in path.read_text() for path in pages),
            "hash": s["hash"], "export_ok": hashlib.sha256(blob).hexdigest()[:12] == s["hash"],
            "paragraphs": sum(bool(be.clean(p["t"])) for p in paras),
            "links": sum(len(p.get("r", [])) for p in paras),
            "chapter_verse": any(re.search(r"\b\d+:\d+", p["t"]) for p in paras),
            "public": key in public, "hold": manifest.get("held", {}).get(slug, ""),
            "build_matches": entry.get("key", "").split(":")[0] == s["hash"],
            "listed_receipt": bool(item and key == item.get("key") and item.get("name") == public.get(key)
                                   and item.get("uploaded") and ledger.get(key) == item.get("sha256")),
            "local": (ls.OUT / key).is_file(),
        }
        if info["local"]:
            path = ls.OUT / key
            digest = ls.sha256(path)
            info["sha256"] = digest
            info["local_receipt"] = entry.get("sha256") == digest and entry.get("bytes") == path.stat().st_size
            info["ledger_match"] = ledger.get(key) == digest and info["listed_receipt"] and item.get("bytes") == path.stat().st_size
            try:
                info.update(inspect_package(path, s, sections, ls.OUT / "covers" / f"{slug}.jpg"))
            except (zipfile.BadZipFile, ET.ParseError, ValueError, KeyError, OSError) as exc:
                info["error"] = str(exc)
        info["verified"] = all(info.get(k) for k in (
            "export_ok", "public", "reader", "shelf", "build_matches", "ledger_match", "local_receipt",
            "title", "author", "byline", "reading_text", "body_and_links", "docx_links", "cover"
        )) and not info["hold"]
        rows[slug] = info
    counts = Counter(k for row in rows.values() for k, value in row.items() if value is True)
    bundles = [dict(b) for b in library["bundles"] if b["kind"] == "word"]
    for b in bundles:
        path = ls.OUT / b["key"]
        b["in_public_manifest"] = b["key"] in public
        b["matches_ledger"] = bool(b.get("sha256") and ledger.get(b["key"]) == b["sha256"])
        b["matches_local"] = path.is_file() and ls.sha256(path) == b.get("sha256")
        b["matches_shelf_count"] = b.get("count") == counts["shelf"]
    return {
        "snapshot": str(dist.resolve()), "catalog_sha256": ls.sha256(app / "catalog.json"),
        "links_sha256": ls.sha256(dist / "data/library-files.json"),
        "standalone": standalone, "works": len(rows), "counts": dict(counts),
        "unmatched_public_keys": sorted(k for k in public if k.startswith("word/") and Path(k).stem not in rows),
        "word_bundles": bundles,
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    print(json.dumps(inspect_snapshot(parser.parse_args().dist), ensure_ascii=False, indent=1))
