"""App size: what an installed Android app takes on the phone, and its JS
bundle split (design: docs/superpowers/specs/2026-10-07-app-size-design.md).

A reading is taken after every recorded Android run, once per installed build:
a cheap probe (`pm path`, file sizes, versionCode, lastUpdateTime) finds a build
already measured; only a new build's APKs are pulled, measured and deleted.
Readings are deterministic per build, so there is no baseline or z-score here:
each number is shown with its change against the previous build of the same
app on the same phone, and a reviewer decides whether it matters. Size never
changes a run's verdict.

Install size is the bytes of the APK files on the phone. Each APK is broken
into parts by stored (compressed) bytes, so the parts add up to the file. The
JS split is worked out when a reading is read, from the build's composed
Hermes map in sourcemaps/, so a map archived later still applies.
"""
import functools, hashlib, json, os, re, shutil, tempfile, zipfile

LARGE_ENTRY = 64 * 1024          # zip entries at least this big are kept by name
OUTSIDE_ROW = "Header, strings, metadata and debug info"
UNMAPPED = "(unmapped bytecode)"
BUNDLE_EXT = (".bundle", ".jsbundle", ".hbc")
PART_ORDER = ("dex", "native", "resources", "js bundle", "assets", "other")


def _hbc_magic():
    from .capture_ios import HBC_MAGIC
    return HBC_MAGIC


# ------------------------------------------------------------------ measuring

def part_of(name):
    """Which part of an APK a zip entry belongs to."""
    if re.fullmatch(r"classes\d*\.dex", name):
        return "dex"
    if name.startswith("lib/") and name.count("/") >= 2:
        return "native:" + name.split("/")[1]
    if name.startswith("res/") or name == "resources.arsc":
        return "resources"
    if name.startswith("assets/"):
        return "assets"
    return "other"


def _bundle_of(z, infos):
    """The JS bundle shipped in the APK: `assets/index.android.bundle` when
    present, else the largest asset that is Hermes bytecode or named like a
    bundle. None for a debug build, which loads its JS from Metro."""
    magic = _hbc_magic()
    found = []
    for i in infos:
        if not i.filename.startswith("assets/") or i.is_dir():
            continue
        with z.open(i) as f:
            head = f.read(32)
        hermes = head[:8] == magic
        if hermes or i.filename.endswith(BUNDLE_EXT):
            found.append((i.filename == "assets/index.android.bundle", i.file_size, i, hermes, head))
    if not found:
        return None
    _, _, i, hermes, head = max(found, key=lambda t: (t[0], t[1]))
    return {"entry": i.filename, "bytes": i.file_size, "hermes": hermes,
            "hbc_source_hash": head[12:32].hex() if hermes and len(head) >= 32 else None}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def analyse_apk(path):
    """One APK file: its bytes, parts, large entries and JS bundle. Whatever
    no entry accounts for (local headers, the zip directory, padding) is
    counted in `other`, so the parts add up to the file."""
    size = os.path.getsize(path)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        bundle = _bundle_of(z, infos)
    parts, entries = {}, []
    for i in infos:
        p = "js bundle" if bundle and i.filename == bundle["entry"] else part_of(i.filename)
        parts[p] = parts.get(p, 0) + i.compress_size
        if i.compress_size >= LARGE_ENTRY:
            entries.append({"name": i.filename, "bytes": i.compress_size, "part": p})
    parts["other"] = parts.get("other", 0) + size - sum(parts.values())
    entries.sort(key=lambda e: -e["bytes"])
    return {"file": os.path.basename(path), "bytes": size, "sha256": _sha256(path),
            "parts": parts, "entries": entries, "bundle": bundle}


def measure(paths):
    """A reading over every APK of one install (base and splits)."""
    files = sorted((analyse_apk(p) for p in paths), key=lambda f: (f["file"] != "base.apk", f["file"]))
    parts, entries, bundle = {}, [], None
    for f in files:
        for k, v in f["parts"].items():
            parts[k] = parts.get(k, 0) + v
        prefix = "" if f["file"] == "base.apk" else f["file"] + "!"
        entries += [{**e, "name": prefix + e["name"]} for e in f["entries"]]
        bundle = bundle or f["bundle"]
    entries.sort(key=lambda e: -e["bytes"])
    content = hashlib.sha256("".join(sorted(f["sha256"] for f in files)).encode()).hexdigest()
    return {"install_bytes": sum(f["bytes"] for f in files), "content_sha": content,
            "files": [{k: f[k] for k in ("file", "bytes", "sha256", "parts")} for f in files],
            "parts": parts, "entries": entries, "bundle": bundle}


# ------------------------------------------------------------------ JS split

def package_of(source, root):
    """`react-native`, `@scope/name`, or `(app) <first folder>` for the app's
    own code. `root` is the project folder that holds node_modules."""
    if "/node_modules/" in source:
        rest = source.rsplit("/node_modules/", 1)[1].split("/")
        return "/".join(rest[:2]) if rest[0].startswith("@") and len(rest) > 1 else rest[0]
    rel = os.path.relpath(source, root) if root and source.startswith(root + "/") else source.lstrip("/")
    return "(app) " + rel.split("/")[0]


def _relative(source, root):
    return source[len(root) + 1:] if root and source.startswith(root + "/") else source


def js_split(map_path, bundle_bytes):
    """Bytes per JS package and file of a Hermes bundle, from its composed map.

    The map is one line whose columns are offsets into the bytecode stream
    (the first function is at 0 in `x_hermes_function_offsets`), so a segment
    owns the bytes up to the next segment, and the last mapped column is the
    bytecode's size. The rest of the file (header, string table, function
    info, debug info) is not in the map: it is reported as one row of its own
    and never given to a package. Giving it to the last file once credited
    FlashList with 408 KB it does not have."""
    st = os.stat(map_path)
    return _js_split(map_path, st.st_mtime_ns, st.st_size, bundle_bytes)


@functools.lru_cache(maxsize=16)
def _js_split(map_path, _mtime, _size, bundle_bytes):
    from .symbolicate import _BasicMap
    with open(map_path) as f:
        raw = json.load(f)
    bm = _BasicMap(raw)
    cols = bm._cols[0] if bm._cols else []
    ents = bm._entries[0] if bm._entries else []
    last = min(cols[-1], bundle_bytes) if cols else 0
    nm = [s for s in bm.sources if "/node_modules/" in s]
    root = nm[0].split("/node_modules/")[0] if nm else os.path.commonpath(bm.sources) if bm.sources else ""
    by_file = {}
    for i, c in enumerate(cols[:-1]):
        lo, hi = c, min(cols[i + 1], last)
        if hi > lo:
            e = ents[i]
            key = bm.sources[e[0]] if e else None
            by_file[key] = by_file.get(key, 0) + hi - lo
    files, packages = [], {}
    for src, n in by_file.items():
        pkg = package_of(src, root) if src else UNMAPPED
        packages.setdefault(pkg, {"name": pkg, "bytes": 0, "files": 0})
        packages[pkg]["bytes"] += n
        packages[pkg]["files"] += 1
        files.append({"source": _relative(src, root) if src else UNMAPPED, "package": pkg, "bytes": n})
    files.sort(key=lambda f: -f["bytes"])
    return {"packages": sorted(packages.values(), key=lambda p: -p["bytes"]), "files": files,
            "unattributed": [{"name": OUTSIDE_ROW, "bytes": max(bundle_bytes - sum(by_file.values()), 0)}],
            "attributed_bytes": sum(by_file.values())}


# ------------------------------------------------------------------ changes

def changes(cur, prev):
    """Rows of {name, bytes, prev, delta, pct, status}, one per name in either
    build. Status: grew, shrank, same, new, removed, or first (no previous
    build). Largest increase first, then by size."""
    rows = []
    for name in set(cur) | set(prev or {}):
        b = cur.get(name, 0)
        if prev is None:
            rows.append({"name": name, "bytes": b, "prev": None, "delta": None, "pct": None,
                         "status": "first"})
            continue
        p = prev.get(name)
        if p is None:
            status = "new"
        elif name not in cur:
            status = "removed"
        else:
            status = "grew" if b > p else "shrank" if b < p else "same"
        delta = b - (p or 0)
        rows.append({"name": name, "bytes": b, "prev": p, "delta": delta,
                     "pct": round(100 * delta / p, 1) if p else None, "status": status})
    rows.sort(key=lambda r: (-(r["delta"] or 0) if (r["delta"] or 0) > 0 else 0, -r["bytes"], r["name"]))
    return rows


# ------------------------------------------------------------------ readings

def _probe_key(pkg, device, probe):
    files = sorted((os.path.basename(f["path"]), f["bytes"]) for f in probe["files"])
    raw = json.dumps([pkg, device, probe.get("version_code"), probe.get("last_update"), files])
    return hashlib.sha1(raw.encode()).hexdigest()


def _reading(pkg, device, probe, adb, serial, db):
    """The stored reading for the installed build, measuring it only when
    it is new. Returns (row, measured_now)."""
    from . import store
    key = _probe_key(pkg, device, probe)
    row = store.size_by_probe(key, db=db)
    if row:
        return row, False
    tmp = tempfile.mkdtemp(prefix="swagperf-apk-")
    try:
        local = adb.pull_apks([f["path"] for f in probe["files"]], tmp, serial=serial)
        r = measure(local)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    row = store.size_by_content("android", pkg, device, r["content_sha"], db=db)
    if not row:
        b = r["bundle"] or {}
        sid = store.size_insert(
            platform="android", app_pkg=pkg, device=device, content_sha=r["content_sha"],
            version_name=probe.get("version_name"), version_code=probe.get("version_code"),
            install_bytes=r["install_bytes"], js_bytes=b.get("bytes"),
            js_hermes=b.get("hermes"), hbc_source_hash=b.get("hbc_source_hash"),
            detail={k: r[k] for k in ("files", "parts", "entries", "bundle")}, db=db)
        row = store.size_row(sid, db=db)
    store.size_add_probe(key, row["id"], db=db)
    return row, True


def _previous(row, db):
    from . import store
    rows = store.app_sizes(row["app_pkg"], row["device"], platform=row["platform"], db=db)
    ids = [r["id"] for r in rows]
    i = ids.index(row["id"])
    return rows[i - 1] if i > 0 else None


def _summary(row, prev):
    def d(a, b):
        return None if prev is None or a is None or b is None else a - b
    return {"id": row["id"], "install_bytes": row["install_bytes"], "js_bytes": row["js_bytes"],
            "version_name": row["version_name"], "version_code": row["version_code"],
            "previous_id": prev["id"] if prev else None,
            "delta_bytes": d(row["install_bytes"], prev and prev["install_bytes"]),
            "js_delta_bytes": d(row["js_bytes"], prev and prev["js_bytes"])}


def attach(run_id, pkg, *, device, adb=None, serial=None, log=print, db=None, maps_root=None):
    """Take (or reuse) the size reading of `pkg` as installed now, link it to
    the run, and log every detail. Never raises: a failure is recorded on the
    run as `size.error` and logged, and the run stands."""
    from . import store
    if adb is None:
        from . import capture as adb
    try:
        probe = adb.apk_probe(pkg, serial=serial)
        row, fresh = _reading(pkg, device, probe, adb, serial, db)
        prev = _previous(row, db)
        summary = {**_summary(row, prev), "measured_now": fresh}
        store.set_run_meta(run_id, "size", summary, db=db)
        for line in lines(detail(row["id"], db=db, maps_root=maps_root), fresh=fresh):
            log(line)
        return summary
    except Exception as e:
        err = {"error": f"{type(e).__name__}: {e}"[:300]}
        try:
            store.set_run_meta(run_id, "size", err, db=db)
        except Exception:
            pass
        log(f"size: not measured ({err['error']})")
        return err


def _split_for(row, maps_root):
    if not (row["js_hermes"] and row["hbc_source_hash"] and row["js_bytes"]):
        return None, None
    from . import sourcemaps
    path = sourcemaps.find(row["platform"], row["app_pkg"], source_hash=row["hbc_source_hash"],
                           root=maps_root)
    return (js_split(path, row["js_bytes"]), path) if path else (None, None)


def _public(row):
    keys = ("id", "first_seen", "platform", "app_pkg", "device", "version_name", "version_code",
            "install_bytes", "js_bytes", "js_hermes", "hbc_source_hash")
    out = {k: row[k] for k in keys}
    out["js_hermes"] = None if row["js_hermes"] is None else bool(row["js_hermes"])
    return out


def detail(size_id, *, db=None, maps_root=None):
    """One reading with every part, large entry and JS package, each compared
    with the previous build. None when there is no such reading."""
    from . import store
    row = store.size_row(size_id, db=db)
    if not row:
        return None
    prev = _previous(row, db)
    cur_d, prev_d = json.loads(row["detail_json"]), json.loads(prev["detail_json"]) if prev else None
    split, map_path = _split_for(row, maps_root)
    prev_split = _split_for(prev, maps_root)[0] if prev else None
    js = None
    if split:
        js = {"map": os.path.basename(map_path),
              "packages": changes({p["name"]: p["bytes"] for p in split["packages"]},
                                  {p["name"]: p["bytes"] for p in prev_split["packages"]}
                                  if prev_split else None),
              "files": split["files"][:200], "unattributed": split["unattributed"],
              "attributed_bytes": split["attributed_bytes"],
              "previous_has_map": prev_split is not None}
    return {"reading": _public(row), "previous": _public(prev) if prev else None,
            "summary": _summary(row, prev),
            "files": changes({f["file"]: f["bytes"] for f in cur_d["files"]},
                             {f["file"]: f["bytes"] for f in prev_d["files"]} if prev_d else None),
            "parts": changes(cur_d["parts"], prev_d["parts"] if prev_d else None),
            "entries": changes({e["name"]: e["bytes"] for e in cur_d["entries"]},
                               {e["name"]: e["bytes"] for e in prev_d["entries"]} if prev_d else None),
            "bundle": cur_d["bundle"], "js": js}


def history(app_pkg, device=None, *, platform="android", db=None):
    """Every reading of one app on one phone, newest first, each with its
    change against the build before it. `device` defaults to the phone with
    the newest reading."""
    from . import store
    every = store.app_sizes(app_pkg, None, platform=platform, db=db)
    devices = []
    for r in sorted(every, key=lambda r: r["first_seen"], reverse=True):
        if r["device"] not in devices:
            devices.append(r["device"])
    device = device if device in devices else (devices[0] if devices else None)
    rows = [r for r in every if r["device"] == device]
    out = [{**_public(r), **{k: v for k, v in _summary(r, rows[i - 1] if i else None).items()
                             if k in ("previous_id", "delta_bytes", "js_delta_bytes")},
            "parts": json.loads(r["detail_json"])["parts"]}
           for i, r in enumerate(rows)]
    return {"app_pkg": app_pkg, "platform": platform, "device": device, "devices": devices,
            "readings": out[::-1]}


# ------------------------------------------------------------------ logging

def fmt_bytes(n):
    """Decimal units, as Android's Settings and the Play Store show sizes."""
    if n is None:
        return "-"
    a = abs(n)
    for unit, div in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if a >= div:
            return f"{n / div:.2f} {unit}"
    return f"{n} B"


def fmt_change(r):
    if r["status"] == "first":
        return ""
    if r["status"] == "new":
        return "new"
    if r["status"] == "removed":
        return f"removed (was {fmt_bytes(r['prev'])})"
    if r["status"] == "same":
        return "no change"
    up = r["delta"] > 0
    sign = "+" if up else "-"
    pct = ""
    if r["pct"] is not None:
        # Signed by the change itself: a tiny increase never reads "-0.0%".
        size = "<0.1" if abs(r["pct"]) < 0.05 else f"{abs(r['pct']):.1f}"
        pct = f" ({sign}{size}%)"
    return f"{'▲' if up else '▼'} {sign}{fmt_bytes(abs(r['delta']))}{pct}"


def _version(r):
    return f"{r.get('version_name') or '?'} ({r.get('version_code') if r.get('version_code') is not None else '?'})"


def _table(rows, indent="    "):
    w = max((len(r["name"]) for r in rows), default=0)
    return [f"{indent}{r['name']:<{w}}  {fmt_bytes(r['bytes']):>10}  {fmt_change(r)}".rstrip()
            for r in rows]


def lines(d, *, fresh=True):
    """Every detail of a reading as log lines (SZ-U5): install size, files,
    parts, changed large entries, the JS bundle and each JS package, each
    with its change against the previous build."""
    r, prev, s = d["reading"], d["previous"], d["summary"]
    vs = f" vs {_version(prev)}" if prev else " (first build measured on this phone)"
    total = {"name": "install size", "bytes": r["install_bytes"], "prev": prev and prev["install_bytes"],
             "delta": s["delta_bytes"],
             "pct": round(100 * s["delta_bytes"] / prev["install_bytes"], 1) if prev and prev["install_bytes"] else None,
             "status": "first" if not prev else ("grew" if s["delta_bytes"] > 0 else
                                                 "shrank" if s["delta_bytes"] < 0 else "same")}
    out = [f"size: {r['app_pkg']} {_version(r)} on {r['device']} · "
           + ("measured now" if fresh else f"same build as reading #{r['id']}, reused"),
           "  install size  " + "  ".join(x for x in (fmt_bytes(r["install_bytes"]), fmt_change(total)) if x) + vs]
    if len(d["files"]) > 1 or prev:
        out.append("  APK files")
        out += _table(d["files"])
    out.append("  parts")
    out += _table(sorted(d["parts"], key=lambda x: -x["bytes"]))
    moved = [e for e in d["entries"] if e["status"] not in ("same", "first")]
    if prev:
        out.append(f"  large entries that changed ({len(moved)})" if moved else "  large entries: none changed")
        out += _table(moved)
    else:
        top = d["entries"][:15]
        out.append(f"  largest entries ({len(top)} of {len(d['entries'])} over {LARGE_ENTRY // 1024} KB)")
        out += _table(top)
    b = d["bundle"]
    if not b:
        out.append("  js bundle  none in the APK (a debug build loads its JS from Metro)")
        return out
    js_row = {"name": "js bundle", "bytes": r["js_bytes"], "prev": prev and prev["js_bytes"],
              "delta": s["js_delta_bytes"],
              "pct": round(100 * s["js_delta_bytes"] / prev["js_bytes"], 1)
              if prev and prev["js_bytes"] and s["js_delta_bytes"] is not None else None,
              "status": "first" if not prev else ("new" if not prev["js_bytes"] else
                                                  "grew" if s["js_delta_bytes"] > 0 else
                                                  "shrank" if s["js_delta_bytes"] < 0 else "same")}
    kind = "Hermes bytecode" if b["hermes"] else "plain JS"
    out.append(f"  js bundle  {fmt_bytes(r['js_bytes'])} {kind}, {b['entry']}  {fmt_change(js_row)}".rstrip())
    if d["js"]:
        js = d["js"]
        note = "" if not prev or js["previous_has_map"] else " (the previous build has no map, so no package changes)"
        out.append(f"  js packages (map {js['map']}){note}")
        out += _table(js["packages"] + [{**u, "status": "first"} for u in js["unattributed"]])
    elif b["hermes"]:
        out.append(f"  js split: no map archived for hbc-{b['hbc_source_hash']}; "
                   "`swagperf maps fetch --tag <tag>` or `maps add` registers it")
    else:
        out.append("  js split: needs a Hermes bundle and its map")
    return out
