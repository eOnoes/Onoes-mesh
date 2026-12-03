"""Tests for the synthetic generation-rename fixture (TEST-ONLY).

No filesystem, temp, network or process objects; Path use is lexical only.
"""
import copy
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

_HERE = Path(__file__).with_name("catalog_startup_graph_fixture.py")
_SPEC = importlib.util.spec_from_file_location(
    "catalog_startup_graph_fixture", _HERE)
context = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context)
_DATA_SPEC = importlib.util.spec_from_file_location(
    "catalog_context_test_data", Path(__file__).with_name("catalog_startup_graph_fixture_test.py"))
context_data = importlib.util.module_from_spec(_DATA_SPEC)
_DATA_SPEC.loader.exec_module(context_data)

_SPEC2 = importlib.util.spec_from_file_location(
    "catalog_generation_fixture",
    Path(__file__).with_name("catalog_generation_fixture.py"))
gen = importlib.util.module_from_spec(_SPEC2)
_SPEC2.loader.exec_module(gen)

ROLES = gen.ROLES
PREFIX = "gen2"


def h(seed):
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _profile_name(role):
    return {
        "connected": "connected-profile.json",
        "capture": "capture-profile.json",
        "capture-approval": "capture-approval.json",
        "reader-service": "managed-reader.json",
        "reader-approval": "reader-approval.json",
        "writer-approval": "writer-approval.json",
        "handoff": "handoff.json",
        "memory": "memory-recovery.json",
        "startup": "startup.json",
    }[role]


def _actor_fields(role):
    return list(gen.ACTOR_PATH_FIELDS[role])


def make_inputs():
    """Real-shaped graph inputs from the context factory, plus the six
    missing connected actor settings added BEFORE the factory runs."""
    inputs = context_data.make_inputs()
    inputs["connected"]["attemptPath"] = inputs["privateRoot"] + "/mesh-attempt.json"
    inputs["connected"]["stdoutPath"] = inputs["privateRoot"] + "/mesh-out.log"
    inputs["connected"]["stderrPath"] = inputs["privateRoot"] + "/mesh-err.log"
    return inputs


def _norm(p):
    return Path(str(p).replace("\\", "/"))


def _sibling(parent, name):
    s = str(parent).replace("\\", "/").rstrip("/")
    return Path(s + "/" + name)


def expected_new_path(parent, old, prefix=PREFIX):
    return _sibling(parent, "%s-%s" % (prefix, _norm(old).name))


class RenameGraphTest(unittest.TestCase):
    def setUp(self):
        self.inputs = make_inputs()
        self.graph = context.build_startup_graph(self.inputs)
        self.snapshot = copy.deepcopy(self.graph)
        self.out = gen.rename_graph(self.graph, PREFIX)
        self.parent = _norm(self.inputs["privateRoot"])

    # 1 ------------------------------------------------------------------
    def test_all_seventeen_paths_prefixed_distinct_and_refs_rehashed(self):
        self.assertEqual(set(self.out["documents"]), set(ROLES))
        self.assertEqual(set(self.out["refs"]), set(ROLES))
        self.assertEqual(set(self.out), set(self.graph))

        new_paths = []
        for role in ROLES:
            old = self.graph["refs"][role]["path"]
            want = expected_new_path(self.parent, old)
            self.assertEqual(_norm(self.out["refs"][role]["path"]), want)
            new_paths.append(str(want))
            recomputed = hashlib.sha256(
                gen.encode(self.out["documents"][role])).hexdigest()
            self.assertEqual(self.out["refs"][role]["sha256"], recomputed)
            self.assertEqual(self.out["refs"][role]["sha256"],
                             context.encode(self.out["documents"][role])
                             and hashlib.sha256(
                                 context.encode(self.out["documents"][role])
                             ).hexdigest())

        for role, fields in gen.ACTOR_PATH_FIELDS.items():
            for field in fields:
                old = self.graph["documents"][role][field]
                want = expected_new_path(self.parent, old)
                self.assertEqual(_norm(self.out["documents"][role][field]), want)
                new_paths.append(str(want))

        self.assertEqual(len(new_paths), 17)
        self.assertEqual(len(set(new_paths)), 17)
        originals = {_norm(self.graph["refs"][r]["path"]) for r in ROLES}
        originals |= {_norm(self.graph["documents"][r][f])
                      for r in gen.ACTOR_PATH_FIELDS for f in _actor_fields(r)}
        for p in new_paths:
            self.assertNotIn(_norm(p), originals)

        # Unselected source maps, bindings and opaque approval fields stay.
        for role in ROLES:
            if "sourceHashes" in self.graph["documents"][role]:
                self.assertEqual(self.out["documents"][role]["sourceHashes"],
                                 self.graph["documents"][role]["sourceHashes"])
        for role in ("reader-approval", "writer-approval"):
            for key in ("schema", "authority", "identity", "actions"):
                self.assertEqual(self.out["documents"][role][key],
                                 self.graph["documents"][role][key])
        conn = self.out["documents"]["connected"]
        self.assertEqual(conn["readerProfile"],
                         self.inputs["readerRoleRef"]["path"])
        self.assertEqual(conn["readerProfileSha256"],
                         self.inputs["readerRoleRef"]["sha256"])
        self.assertEqual(conn["projectSync"]["serviceProfile"],
                         self.inputs["writerServiceRef"]["path"])
        self.assertEqual(conn["projectSync"]["serviceProfileSha256"],
                         self.inputs["writerServiceRef"]["sha256"])
        self.assertEqual(conn["projectSync"]["source"],
                         self.graph["documents"]["connected"]["projectSync"]["source"])
        self.assertEqual(conn["projectSync"]["links"],
                         self.graph["documents"]["connected"]["projectSync"]["links"])
        self.assertEqual(self.out["documents"]["capture"]["runtime"],
                         self.graph["documents"]["capture"]["runtime"])
        self.assertEqual(self.out["documents"]["capture"]["settings"],
                         self.graph["documents"]["capture"]["settings"])
        self.assertEqual(self.out["documents"]["capture"]["projectCapture"]["links"],
                         self.graph["documents"]["capture"]["projectCapture"]["links"])

    # 2 ------------------------------------------------------------------
    def test_dependent_sha_and_path_chains_recomputed(self):
        d, r = self.out["documents"], self.out["refs"]
        self.assertEqual(d["capture-approval"]["profileSha256"], r["capture"]["sha256"])
        self.assertEqual(d["handoff"]["capture"]["profilePath"], r["capture"]["path"])
        self.assertEqual(d["handoff"]["capture"]["profileSha256"], r["capture"]["sha256"])
        self.assertEqual(d["handoff"]["capture"]["approvalPath"],
                         r["capture-approval"]["path"])
        self.assertEqual(d["handoff"]["capture"]["approvalSha256"],
                         r["capture-approval"]["sha256"])
        self.assertEqual(d["handoff"]["connected"]["profilePath"], r["connected"]["path"])
        self.assertEqual(d["handoff"]["connected"]["profileSha256"],
                         r["connected"]["sha256"])
        self.assertEqual(d["handoff"]["connected"]["approvalPath"],
                         r["reader-approval"]["path"])
        self.assertEqual(d["handoff"]["connected"]["approvalSha256"],
                         r["reader-approval"]["sha256"])
        self.assertEqual(d["handoff"]["connected"]["projectApprovalPath"],
                         r["writer-approval"]["path"])
        self.assertEqual(d["handoff"]["connected"]["projectApprovalSha256"],
                         r["writer-approval"]["sha256"])
        self.assertEqual(d["memory"]["profilePath"], r["connected"]["path"])
        self.assertEqual(d["memory"]["profileSha256"], r["connected"]["sha256"])
        self.assertEqual(d["memory"]["readerServiceProfile"], r["reader-service"]["path"])
        self.assertEqual(d["memory"]["readerServiceSha256"], r["reader-service"]["sha256"])
        self.assertEqual(d["startup"]["handoffApprovalPath"], r["handoff"]["path"])
        self.assertEqual(d["startup"]["handoffApprovalSha256"], r["handoff"]["sha256"])
        self.assertEqual(d["startup"]["memoryApprovalPath"], r["memory"]["path"])
        self.assertEqual(d["startup"]["memoryApprovalSha256"], r["memory"]["sha256"])
        self.assertEqual(d["connected"]["projectSync"]["approvalPath"],
                         r["writer-approval"]["path"])

        ra = d["reader-approval"]
        want = [h("legacy-reader-profile"),
                self.inputs["readerRoleRef"]["sha256"],
                r["reader-service"]["sha256"], r["connected"]["sha256"]]
        self.assertEqual(ra["profiles"], want)
        wa = d["writer-approval"]
        want = [h("legacy-writer-profile"),
                self.inputs["writerServiceRef"]["sha256"], r["connected"]["sha256"]]
        self.assertEqual(wa["profiles"], want)

        # Old hashes never survive as exact values, and the SHAs really differ.
        old_hashes = {self.snapshot["refs"][role]["sha256"] for role in ROLES}

        def strings(v):
            if isinstance(v, dict):
                for k in v:
                    yield k
                    for s in strings(v[k]):
                        yield s
            elif isinstance(v, list):
                for x in v:
                    for s in strings(x):
                        yield s
            elif isinstance(v, str):
                yield v

        for role in ROLES:
            self.assertFalse(old_hashes & set(strings(d[role])))
            self.assertNotEqual(r[role]["sha256"],
                                self.snapshot["refs"][role]["sha256"])

    # 3 ------------------------------------------------------------------
    def test_input_untouched_and_output_mutations_isolated(self):
        expected = copy.deepcopy(gen.rename_graph(self.graph, "gen3"))
        self.assertEqual(self.graph, self.snapshot)
        d = self.out["documents"]
        d["connected"]["projectSync"]["source"]["root"] = "C:/tampered"
        d["capture"]["settings"]["retentionDays"] = 999
        d["capture"]["projectCapture"]["links"].append({"rel": "evil"})
        d["reader-approval"]["profiles"].append("injected")
        d["memory"]["sourceHashes"]["extra"] = "deadbeef"
        d["capture"]["runtime"]["mindSource"]["root"] = "C:/tampered-mind"
        d["capture"]["runtime"]["python"] = "C:/tampered/python.exe"
        d["connected"]["attemptPath"] = "C:/tampered/attempt.json"
        self.assertEqual(self.graph, self.snapshot)

        other = gen.rename_graph(self.graph, "gen3")
        self.assertEqual(other["documents"], expected["documents"])
        self.assertEqual(other["refs"], expected["refs"])
        for role in ROLES:
            self.assertIsNot(other["documents"][role],
                             self.snapshot["documents"][role])
            self.assertIsNot(other["refs"][role], self.snapshot["refs"][role])

    # 4 ------------------------------------------------------------------
    def test_windows_normalized_paths_and_prefix_rejection(self):
        d, r = self.out["documents"], self.out["refs"]
        for role in ROLES:
            self.assertEqual(_norm(r[role]["path"]).parent, self.parent)
        for role, fields in gen.ACTOR_PATH_FIELDS.items():
            for field in fields:
                self.assertEqual(_norm(d[role][field]).parent, self.parent)

        def prefixed(role, field=None):
            if field is None:
                return _norm(r[role]["path"]).name
            return _norm(d[role][field]).name

        self.assertTrue(prefixed("capture", "stdoutPath").startswith(PREFIX + "-"))
        self.assertFalse(prefixed("startup").startswith(
            str(self.parent) + "/"))
        self.assertEqual(prefixed("reader-service", "stopPath"),
                         PREFIX + "-managed-reader-stop")
        self.assertEqual(prefixed("capture"), PREFIX + "-capture-profile.json")

        for bad in ("", "Gen2", "2gen", "-gen", "gen 2", "gen/../x", "gen\\x",
                    "g" * 33, None, 5, True, ["gen2"], "gen_2", "gen2."):
            with self.assertRaises(ValueError):
                gen.rename_graph(self.graph, bad)

    # 5 ------------------------------------------------------------------
    def test_tampered_graph_refused_before_output(self):
        bad = copy.deepcopy(self.snapshot)
        bad["refs"]["memory"]["sha256"] = h("tampered")
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        bad["refs"]["memory"]["extra"] = "x"
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        del bad["refs"]["startup"]["sha256"]
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        del bad["documents"]["handoff"]
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        bad["documents"]["extra-role"] = {}
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        bad["refs"]["startup"]["sha256"] = "ZZ" + bad["refs"]["startup"]["sha256"][2:]
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

        bad = copy.deepcopy(self.snapshot)
        bad["documents"] = bad["refs"]
        with self.assertRaises(ValueError):
            gen.rename_graph(bad, PREFIX)

    # 6 ------------------------------------------------------------------
    def _rebuilt(self, mutate):
        """Mutate the INPUT connected profile, rebuild, then repair the docs'
        ref hashes so rename_graph structural guards (not hash guards) fire."""
        inputs = make_inputs()
        mutate(inputs)
        g = context.build_startup_graph(inputs)
        for role in ROLES:
            g["refs"][role]["sha256"] = hashlib.sha256(
                gen.encode(g["documents"][role])).hexdigest()
        return g

    def test_structural_path_collisions_refused(self):
        def collide_profile(inputs):
            inputs["connected"]["attemptPath"] = (
                inputs["privateRoot"] + "/capture-profile.json")

        with self.assertRaises(ValueError):
            gen.rename_graph(self._rebuilt(collide_profile), PREFIX)

        def collide_profile2(inputs):
            inputs["connected"]["stdoutPath"] = (
                inputs["privateRoot"] + "/mesh-attempt.json")

        with self.assertRaises(ValueError):
            gen.rename_graph(self._rebuilt(collide_profile2), PREFIX)

        def wrong_parent(inputs):
            inputs["connected"]["stderrPath"] = (
                "C:/synthetic/elsewhere/mesh-err.log")

        with self.assertRaises(ValueError):
            gen.rename_graph(self._rebuilt(wrong_parent), PREFIX)

        def non_absolute(inputs):
            inputs["connected"]["stderrPath"] = "mesh-err.log"

        with self.assertRaises(ValueError):
            gen.rename_graph(self._rebuilt(non_absolute), PREFIX)

        def missing(inputs):
            del inputs["connected"]["stdoutPath"]

        with self.assertRaises(ValueError):
            gen.rename_graph(self._rebuilt(missing), PREFIX)

        def dup_actor(inputs):
            inputs["connected"]["stdoutPath"] = (
                inputs["privateRoot"] + "/mesh-attempt.json")

        g = self._rebuilt(dup_actor)
        with self.assertRaises(ValueError):
            gen.rename_graph(g, PREFIX)

    # 7 ------------------------------------------------------------------
    def test_only_exact_values_replaced_never_broad_substitution(self):
        src_path = "C:/synthetic/src/capture_main.py"
        src_sha = self.inputs["sourceHashes"]["capture"][src_path]

        def opaque(inputs):
            c = inputs["connected"]
            c["opaque"] = {
                "note": "launch " + c["attemptPath"] + " today",
                "digest": "sha:" + src_sha + ":end",
                "prefixy": src_sha[:16],
            }
            prof = c["projectSync"]["source"]
            prof["root"] = "C:/synthetic/project"

        g = self._rebuilt(opaque)
        o = gen.rename_graph(g, PREFIX)
        note = o["documents"]["connected"]["opaque"]["note"]
        self.assertIn("launch " + g["documents"]["connected"]["attemptPath"], note)
        self.assertNotIn(o["refs"]["connected"]["path"], note)
        self.assertEqual(o["documents"]["connected"]["opaque"]["digest"],
                         "sha:" + src_sha + ":end")
        self.assertEqual(o["documents"]["connected"]["opaque"]["prefixy"],
                         src_sha[:16])

        for role in ROLES:
            doc = o["documents"][role]
            if "sourceHashes" in doc:
                self.assertEqual(list(doc["sourceHashes"]),
                                 list(g["documents"][role]["sourceHashes"]))
        mem = o["documents"]["memory"]
        for path, pin in self.inputs["sourceHashes"]["recovery"].items():
            self.assertEqual(mem["sourceHashes"][path], pin)
        rs_path = "C:/synthetic/src/reader_service_process_candidate.py"
        self.assertEqual(mem["sourceHashes"][rs_path],
                         g["documents"]["memory"]["sourceHashes"][rs_path])

        conn = o["documents"]["connected"]
        self.assertEqual(conn["readerProfile"],
                         self.inputs["readerRoleRef"]["path"])
        self.assertEqual(conn["readerProfileSha256"],
                         self.inputs["readerRoleRef"]["sha256"])
        self.assertEqual(conn["projectSync"]["serviceProfile"],
                         self.inputs["writerServiceRef"]["path"])
        self.assertEqual(conn["projectSync"]["serviceProfileSha256"],
                         self.inputs["writerServiceRef"]["sha256"])
        self.assertEqual(conn["projectSync"]["source"],
                         g["documents"]["connected"]["projectSync"]["source"])
        self.assertEqual(o["documents"]["reader-approval"]["authority"],
                         g["documents"]["reader-approval"]["authority"])
        self.assertEqual(o["documents"]["writer-approval"]["identity"],
                         g["documents"]["writer-approval"]["identity"])
        self.assertEqual(o["documents"]["capture"]["codexDesktopOptions"],
                         g["documents"]["capture"]["codexDesktopOptions"])

    # 8 ------------------------------------------------------------------
    def test_duplicate_original_sha_and_uniform_hash_metadata(self):
        dup = copy.deepcopy(self.snapshot)
        dup["documents"]["capture"] = copy.deepcopy(dup["documents"]["connected"])
        dup["refs"]["capture"]["sha256"] = dup["refs"]["connected"]["sha256"]
        with self.assertRaises(ValueError):
            gen.rename_graph(dup, PREFIX)

        same = h("same-hash")
        for role in ROLES:
            self.snapshot["documents"][role]["metadata"] = same
            self.snapshot["refs"][role]["sha256"] = hashlib.sha256(
                gen.encode(self.snapshot["documents"][role])).hexdigest()
        self.assertEqual(self.snapshot["documents"]["capture"]["metadata"],
                         self.snapshot["documents"]["startup"]["metadata"])
        snapshot_before = copy.deepcopy(self.snapshot)
        out = gen.rename_graph(self.snapshot, PREFIX)
        for role in ROLES:
            self.assertEqual(out["documents"][role]["metadata"], same)

        self.assertEqual(self.snapshot, snapshot_before)

    def test_duplicate_approved_profile_hashes_keep_order(self):
        legacy = h("legacy-reader-profile")

        def repeats(inputs):
            inputs["readerApproval"]["profiles"] = [legacy, legacy]

        g = self._rebuilt(repeats)
        o = gen.rename_graph(g, PREFIX)
        profs = o["documents"]["reader-approval"]["profiles"]
        self.assertEqual(profs[:2], [legacy, legacy])
        self.assertEqual(profs[2:], [self.inputs["readerRoleRef"]["sha256"],
                                     o["refs"]["reader-service"]["sha256"],
                                     o["refs"]["connected"]["sha256"]])
        self.assertEqual(len(profs), 5)
        self.assertEqual(o["documents"]["reader-approval"]["actions"],
                         g["documents"]["reader-approval"]["actions"])

    def test_repeated_namespace_call_uses_new_prefix(self):
        second = gen.rename_graph(self.out, "gen3")
        self.assertEqual(_norm(second["refs"]["capture"]["path"]),
                         expected_new_path(self.parent,
                                           self.out["refs"]["capture"]["path"],
                                           "gen3"))
        self.assertEqual(second["documents"]["capture"]["attemptPath"],
                         str(expected_new_path(
                             self.parent,
                             self.out["documents"]["capture"]["attemptPath"],
                             "gen3")))
        self.assertEqual(second["documents"]["capture-approval"]["profileSha256"],
                         second["refs"]["capture"]["sha256"])
        self.assertEqual(self.out, gen.rename_graph(self.graph, PREFIX))


if __name__ == "__main__":
    unittest.main()
