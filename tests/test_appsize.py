"""App size (swagperf/appsize.py): what an installed Android app takes on the
phone, the change against the previous build, and the JS bundle split.

APKs here are zip files built in the test; the Hermes map is hand-made with the
same shape as a composed Hermes map (one line, columns are bytecode offsets).
The last test reads the real 1.0.1-dryrun release archive when it is on disk."""
import json, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from swagperf import appsize, store
from swagperf.capture_ios import HBC_MAGIC

B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def vlq(*values):
    out = ""
    for v in values:
        v = (-v << 1) | 1 if v < 0 else v << 1
        while True:
            d, v = v & 31, v >> 5
            out += B64[d | (32 if v else 0)]
            if not v:
                break
    return out


def hermes_bundle(size, source_hash="ab" * 20):
    head = HBC_MAGIC + (98).to_bytes(4, "little") + bytes.fromhex(source_hash)
    return head + b"\0" * (size - len(head))


def make_apk(path, entries):
    """entries: name -> bytes. Stored, so stored bytes equal file bytes."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return path


def hermes_map(segments, sources, function_offsets):
    """segments: [(column, source index or None)] in column order."""
    parts, prev_col, prev_src = [], 0, 0
    for col, src in segments:
        if src is None:
            parts.append(vlq(col - prev_col))
        else:
            parts.append(vlq(col - prev_col, src - prev_src, 0, 0))
            prev_src = src
        prev_col = col
    return {"version": 3, "sources": sources, "names": [], "mappings": ",".join(parts),
            "x_hermes_function_offsets": {"0": function_offsets}}


ROOT = "/build/apps/mobile/react-native"


class Breakdown(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_parts_add_up_to_the_file_and_name_each_kind(self):
        apk = make_apk(os.path.join(self.tmp, "base.apk"), {
            "AndroidManifest.xml": b"m" * 100,
            "classes.dex": b"d" * 5000, "classes2.dex": b"d" * 3000,
            "lib/arm64-v8a/libhermes.so": b"h" * 4000,
            "lib/x86_64/libhermes.so": b"x" * 4500,
            "res/drawable/a.png": b"p" * 700, "resources.arsc": b"r" * 900,
            "assets/index.android.bundle": hermes_bundle(2500),
            "assets/fonts/Poppins.ttf": b"f" * 1200,
            "META-INF/CERT.RSA": b"s" * 50,
        })
        r = appsize.analyse_apk(apk)
        self.assertEqual(r["bytes"], os.path.getsize(apk))
        self.assertEqual(sum(r["parts"].values()), r["bytes"])
        self.assertEqual(r["parts"]["dex"], 8000)
        self.assertEqual(r["parts"]["native:arm64-v8a"], 4000)
        self.assertEqual(r["parts"]["native:x86_64"], 4500)
        self.assertEqual(r["parts"]["resources"], 1600)
        self.assertEqual(r["parts"]["js bundle"], 2500)
        self.assertEqual(r["parts"]["assets"], 1200)
        self.assertEqual(r["bundle"], {"entry": "assets/index.android.bundle", "bytes": 2500,
                                       "hermes": True, "hbc_source_hash": "ab" * 20})

    def test_a_plain_js_bundle_is_found_but_has_no_hermes_hash(self):
        apk = make_apk(os.path.join(self.tmp, "base.apk"),
                       {"assets/index.android.bundle": b"var a=1;" * 100})
        b = appsize.analyse_apk(apk)["bundle"]
        self.assertEqual((b["bytes"], b["hermes"], b["hbc_source_hash"]), (800, False, None))

    def test_a_debug_build_has_no_bundle(self):
        apk = make_apk(os.path.join(self.tmp, "base.apk"), {"classes.dex": b"d" * 10})
        self.assertIsNone(appsize.analyse_apk(apk)["bundle"])

    def test_large_entries_are_kept_by_name(self):
        apk = make_apk(os.path.join(self.tmp, "base.apk"), {
            "assets/big.png": b"p" * (appsize.LARGE_ENTRY + 1), "assets/small.png": b"p" * 10})
        names = [e["name"] for e in appsize.analyse_apk(apk)["entries"]]
        self.assertEqual(names, ["assets/big.png"])

    def test_a_reading_sums_split_apks_and_hashes_their_content(self):
        base = make_apk(os.path.join(self.tmp, "base.apk"), {"classes.dex": b"d" * 100})
        split = make_apk(os.path.join(self.tmp, "split_config.arm64_v8a.apk"),
                         {"lib/arm64-v8a/liba.so": b"a" * 300})
        r = appsize.measure([base, split])
        self.assertEqual(r["install_bytes"], os.path.getsize(base) + os.path.getsize(split))
        self.assertEqual([f["file"] for f in r["files"]], ["base.apk", "split_config.arm64_v8a.apk"])
        self.assertEqual(r["parts"]["native:arm64-v8a"], 300)
        self.assertEqual(len(r["content_sha"]), 64)
        again = appsize.measure([split, base])
        self.assertEqual(again["content_sha"], r["content_sha"], "order of pm path must not matter")


class JsSplit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        sources = [f"{ROOT}/node_modules/react-native/Libraries/A.js",
                   f"{ROOT}/node_modules/@shopify/flash-list/dist/B.js",
                   f"{ROOT}/src/screens/Home.tsx",
                   f"{ROOT}/index.js"]
        # bytecode [0,1000) by segment; the file's other 500 bytes are not in the map
        segs = [(0, 0), (100, 0), (400, 1), (450, None), (500, 2), (900, 3), (1000, 1)]
        self.map = os.path.join(self.tmp, "b.map")
        with open(self.map, "w") as f:
            json.dump(hermes_map(segs, sources, [100, 400, 500]), f)

    def test_only_bytecode_is_given_to_packages(self):
        s = appsize.js_split(self.map, 1500)
        pk = {p["name"]: p["bytes"] for p in s["packages"]}
        self.assertEqual(pk, {"react-native": 400, "@shopify/flash-list": 50,
                              "(unmapped bytecode)": 50, "(app) src": 400, "(app) index.js": 100})
        self.assertEqual(s["unattributed"], [{"name": appsize.OUTSIDE_ROW, "bytes": 500}],
                         "the last file is not credited with the rest of the file")
        self.assertEqual(s["attributed_bytes"] + sum(u["bytes"] for u in s["unattributed"]), 1500)
        self.assertEqual([p["name"] for p in s["packages"]][:2], ["react-native", "(app) src"])

    def test_files_carry_their_package_and_project_relative_path(self):
        s = appsize.js_split(self.map, 1500)
        f = {x["source"]: x for x in s["files"]}
        self.assertEqual(f["src/screens/Home.tsx"]["package"], "(app) src")
        self.assertEqual(f["node_modules/@shopify/flash-list/dist/B.js"]["bytes"], 50)



class Changes(unittest.TestCase):
    def test_rows_are_marked_new_removed_grew_shrank(self):
        rows = appsize.changes({"a": 100, "b": 50, "c": 10}, {"a": 80, "b": 60, "d": 5})
        by = {r["name"]: r for r in rows}
        self.assertEqual((by["a"]["delta"], by["a"]["status"], by["a"]["pct"]), (20, "grew", 25.0))
        self.assertEqual(by["b"]["status"], "shrank")
        self.assertEqual((by["c"]["status"], by["c"]["prev"]), ("new", None))
        self.assertEqual((by["d"]["status"], by["d"]["bytes"], by["d"]["delta"]), ("removed", 0, -5))
        self.assertEqual(rows[0]["name"], "a", "largest increase first")

    def test_a_tiny_increase_is_signed_by_the_change(self):
        r = appsize.changes({"other": 642_750}, {"other": 642_430})[0]
        self.assertEqual(appsize.fmt_change(r), "▲ +320 B (+<0.1%)")

    def test_without_a_previous_build_nothing_is_marked(self):
        rows = appsize.changes({"a": 100}, None)
        self.assertEqual((rows[0]["status"], rows[0]["delta"]), ("first", None))


class FakeAdb:
    """The device side of a reading: what capture.apk_probe and pull_apks do."""

    def __init__(self, tmp, apks, version_code=7, last_update="2026-10-07 10:00:00"):
        self.tmp, self.apks, self.pulls = tmp, apks, 0
        self.version_code, self.last_update = version_code, last_update

    def apk_probe(self, pkg, serial=None):
        files = [{"path": f"/data/app/{pkg}/{n}", "bytes": len(d)} for n, d in self.apks.items()]
        return {"files": files, "version_code": self.version_code, "version_name": "1.0",
                "last_update": self.last_update}

    def pull_apks(self, remote_paths, dest, serial=None):
        self.pulls += 1
        out = []
        for p in remote_paths:
            local = os.path.join(dest, os.path.basename(p))
            with open(local, "wb") as f:
                f.write(self.apks[os.path.basename(p)])
            out.append(local)
        return out


def apk_bytes(tmp, entries):
    p = make_apk(os.path.join(tmp, "x.apk"), entries)
    with open(p, "rb") as f:
        return f.read()


class Attach(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "h.db")
        self.maps = os.path.join(self.tmp, "maps")

    def run_for(self, pkg="com.swag.pay", device="V2514"):
        m = {"path_kind": "cold", "steps": [], "breaches": [], "ordering_violations": [],
             "startup": {"time_to_first_camera_frame_ms": 100.0},
             "frames": {"slow_pct": 0, "janky_pct": 0, "thermal_drift_pct": None}}
        return store.record(m, app_pkg=pkg, device=device, db=self.db)

    def attach(self, adb, rid, **kw):
        lines = []
        out = appsize.attach(rid, "com.swag.pay", device="V2514", adb=adb, log=lines.append,
                             db=self.db, maps_root=self.maps, **kw)
        return out, lines

    def test_same_build_is_pulled_once_and_every_run_links_to_it(self):
        adb = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {"classes.dex": b"d" * 900})})
        a, _ = self.attach(adb, self.run_for())
        b, lines = self.attach(adb, self.run_for())
        self.assertEqual(adb.pulls, 1)
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(any("install size" in l for l in lines), "a reused reading still logs it all")
        meta = json.loads(store.run_row(2, db=self.db)["meta_json"])
        self.assertEqual(meta["size"]["id"], a["id"])

    def test_a_reinstall_of_the_same_build_reuses_the_reading(self):
        apks = {"base.apk": apk_bytes(self.tmp, {"classes.dex": b"d" * 900})}
        a, _ = self.attach(FakeAdb(self.tmp, apks), self.run_for())
        b, _ = self.attach(FakeAdb(self.tmp, apks, last_update="2026-10-08 09:00:00"), self.run_for())
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(store.app_sizes("com.swag.pay", db=self.db)), 1)

    def test_a_new_build_is_compared_with_the_previous_one(self):
        old = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {
            "classes.dex": b"d" * 900, "assets/index.android.bundle": hermes_bundle(2000)})})
        self.attach(old, self.run_for())
        new = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {
            "classes.dex": b"d" * 900, "assets/index.android.bundle": hermes_bundle(2600),
            "assets/sticker.png": b"p" * 400})}, version_code=8)
        b, lines = self.attach(new, self.run_for())
        self.assertEqual(b["js_delta_bytes"], 600)
        self.assertGreater(b["delta_bytes"], 999)
        self.assertIsNotNone(b["previous_id"])
        text = "\n".join(lines)
        self.assertIn("▲", text)
        self.assertIn("js bundle", text)
        self.assertIn("assets", text)

    def test_the_js_split_is_logged_when_the_map_is_archived(self):
        sources = [f"{ROOT}/node_modules/react-native/A.js", f"{ROOT}/src/App.tsx"]
        d = os.path.join(self.maps, "android", "com.swag.pay")
        os.makedirs(d)
        with open(os.path.join(d, "hbc-" + "ab" * 20 + ".map"), "w") as f:
            json.dump(hermes_map([(0, 0), (40, 0), (500, 1), (900, 1)], sources, [40]), f)
        adb = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {
            "assets/index.android.bundle": hermes_bundle(1200)})})
        _, lines = self.attach(adb, self.run_for())
        text = "\n".join(lines)
        self.assertIn("react-native", text)
        self.assertIn("(app) src", text)

    def test_a_failure_is_recorded_on_the_run_and_never_raised(self):
        class Broken(FakeAdb):
            def apk_probe(self, pkg, serial=None):
                raise RuntimeError("pm path printed nothing")
        rid = self.run_for()
        out, lines = self.attach(Broken(self.tmp, {}), rid)
        self.assertIn("pm path printed nothing", out["error"])
        meta = json.loads(store.run_row(rid, db=self.db)["meta_json"])
        self.assertIn("error", meta["size"])
        self.assertTrue(any("not measured" in l for l in lines))

    def test_previous_build_is_per_device(self):
        a = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {"classes.dex": b"d" * 100})})
        appsize.attach(self.run_for(device="Pixel"), "com.swag.pay", device="Pixel", adb=a,
                       log=lambda _: None, db=self.db, maps_root=self.maps)
        b = FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {"classes.dex": b"d" * 200})})
        out, _ = self.attach(b, self.run_for())
        self.assertIsNone(out["previous_id"], "another phone's build is not this one's previous")

    def test_detail_compares_a_reading_with_its_previous_build(self):
        self.attach(FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {"classes.dex": b"d" * 100})}),
                    self.run_for())
        out, _ = self.attach(FakeAdb(self.tmp, {"base.apk": apk_bytes(self.tmp, {
            "classes.dex": b"d" * 300})}, version_code=8), self.run_for())
        d = appsize.detail(out["id"], db=self.db, maps_root=self.maps)
        dex = next(r for r in d["parts"] if r["name"] == "dex")
        self.assertEqual((dex["bytes"], dex["prev"], dex["status"]), (300, 100, "grew"))
        self.assertEqual(d["previous"]["version_code"], 7)
        listed = appsize.history("com.swag.pay", "V2514", db=self.db)
        self.assertEqual([r["version_code"] for r in listed["readings"]], [8, 7], "newest first")
        self.assertEqual(listed["readings"][0]["delta_bytes"], 200)
        self.assertIsNone(listed["readings"][1]["delta_bytes"])
        self.assertEqual(listed["devices"], ["V2514"])


class Api(unittest.TestCase):
    """/api/sizes and /api/size over the real handler, against a scratch history."""

    @classmethod
    def setUpClass(cls):
        import threading
        from http.server import ThreadingHTTPServer
        from swagperf import server
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "h.db")
        cls._orig_db, store.DB = store.DB, cls.db
        t = Attach()
        t.tmp, t.db, t.maps = cls.tmp, cls.db, os.path.join(cls.tmp, "maps")
        t.attach(FakeAdb(cls.tmp, {"base.apk": apk_bytes(cls.tmp, {"classes.dex": b"d" * 100})}),
                 t.run_for())
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        store.DB = cls._orig_db

    def get(self, path):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.request("GET", path)
        r = conn.getresponse()
        body = json.loads(r.read())
        conn.close()
        return r.status, body

    def test_history_and_detail(self):
        status, h = self.get("/api/sizes?app=com.swag.pay")
        self.assertEqual((status, h["device"], len(h["readings"])), (200, "V2514", 1))
        status, d = self.get(f"/api/size?id={h['readings'][0]['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(d["reading"]["install_bytes"], h["readings"][0]["install_bytes"])

    def test_bad_requests(self):
        self.assertEqual(self.get("/api/sizes")[0], 400)
        self.assertEqual(self.get("/api/size?id=x")[0], 400)
        self.assertEqual(self.get("/api/size?id=999")[0], 404)


class DeviceParsing(unittest.TestCase):
    def test_pm_path_lists_base_and_splits_and_ignores_noise(self):
        from swagperf.capture import parse_pm_path
        out = ("package:/data/app/~~Xy==/com.swag.pay-Ab==/base.apk\n"
               "package:/data/app/~~Xy==/com.swag.pay-Ab==/split_config.arm64_v8a.apk\n"
               "Error: user 10 not visible\n")
        self.assertEqual([os.path.basename(p) for p in parse_pm_path(out)],
                         ["base.apk", "split_config.arm64_v8a.apk"])

    def test_stat_sizes_by_path(self):
        from swagperf.capture import parse_stat_sizes
        self.assertEqual(parse_stat_sizes("106123 /data/app/a/base.apk\nstat: x: No such file\n"),
                         {"/data/app/a/base.apk": 106123})


ARCHIVE = os.path.expanduser("~/Documents/swag-pay-release-archive/v1.0.1-2-dryrun")


@unittest.skipUnless(os.path.isdir(ARCHIVE), "release archive not on this machine")
class RealRelease(unittest.TestCase):
    def test_the_dryrun_build_splits_cleanly(self):
        apk = appsize.analyse_apk(os.path.join(ARCHIVE, "swag-pay-1.0.1-dryrun-1.apk"))
        self.assertEqual(apk["bundle"]["bytes"], 1186192)
        self.assertEqual(sum(apk["parts"].values()), apk["bytes"])
        s = appsize.js_split(os.path.join(ARCHIVE, "android-index.android.bundle.map"), 1186192)
        pk = {p["name"]: p["bytes"] for p in s["packages"]}
        # The 408 KB after the last instruction is not FlashList's (SZ-F8).
        self.assertLess(pk["@shopify/flash-list"], 120_000)
        self.assertEqual(s["unattributed"][0]["bytes"], 1186192 - 777774)
        self.assertEqual(s["attributed_bytes"], 777774)


if __name__ == "__main__":
    unittest.main()
