"""Unit tests for the DRAFT-ONLY catalog source rebind candidate.

Pure-function tests only: no real filesystem, no SQLite, no private reads, no
network. Synthetic Windows roots and digests only; no live project
identifiers. The module is loaded by path because the integration directory is
not a package.

The contract-fixed profile shape is asserted here: ``runtime`` holds EXACTLY
python, pwsh and mindSource, and ``sourceHashes`` is a TOP-LEVEL key.
"""

import copy
import importlib.util
import unittest
from pathlib import Path

_MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "integrations"
    / "catalog_source_rebind_candidate.py"
)
_spec = importlib.util.spec_from_file_location(
    "catalog_source_rebind_candidate", _MODULE_PATH
)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
rebind_runtime_source = _module.rebind_runtime_source

OLD_ROOT = r"D:\Code\old"
NEW_ROOT = r"D:\Code\new"

_DIGEST_A = "a" * 64
_DIGEST_B = "b" * 64
_DIGEST_C = "c" * 64
_DIGEST_D = "d" * 64
_DIGEST_E = "e" * 64
_UPPER64 = "A" * 64

_PIN_ONE = OLD_ROOT + r"\onoes_mind\core\alpha.py"
_PIN_TWO = OLD_ROOT + r"\onoes_mind\modules\beta.py"
_PIN_EXTERNAL = r"C:\Tools\helper\python.exe"


def _profile():
    return {
        "runtime": {
            "python": r"C:\Python312\python.exe",
            "pwsh": r"C:\Program Files\PowerShell\7\pwsh.exe",
            "mindSource": OLD_ROOT,
        },
        "sourceHashes": {
            _PIN_ONE: _DIGEST_A,
            _PIN_TWO: _DIGEST_B,
            _PIN_EXTERNAL: _DIGEST_E,
        },
        "credentialPath": "vault:synthetic/handler/ref",
        "credentials": {
            "nested": {
                "secretRef": "synthetic-ref-1",
                "more": ["opaque-a", {"deep": "opaque-b"}],
            },
        },
        "binding": {"handle": "bind-synthetic-1", "epoch": 7},
        "ownerSid": "S-1-5-21-synthetic-9000",
        "scope": "synthetic.scope/read",
        "operationId": "op-synthetic-0001",
        "outcome": "pending-review",
        "terminal": False,
        "permissions": ["allow-draft"],
        "grants": [
            {"grantId": "g-1", "kinds": ["draft"]},
            {"grantId": "g-2", "kinds": ["review"]},
        ],
        "opaqueList": ["x", ["y", {"z": 1}]],
    }


def _before():
    return {
        "onoes_mind/core/alpha.py": _DIGEST_A,
        "onoes_mind\\modules\\beta.py": _DIGEST_B,
    }


def _after():
    return {
        "onoes_mind/core/alpha.py": _DIGEST_A,
        "onoes_mind/modules/beta.py": _DIGEST_C,
    }


def _rebind(profile=None):
    return rebind_runtime_source(
        profile if profile is not None else _profile(),
        old_root=OLD_ROOT,
        new_root=NEW_ROOT,
        before=_before(),
        after=_after(),
    )


class CatalogSourceRebindTest(unittest.TestCase):
    def test_allowed_field_delta_and_original_unchanged(self):
        profile = _profile()
        snapshot = copy.deepcopy(profile)
        result = _rebind(profile)

        # Original input object graph is never modified.
        self.assertEqual(profile, snapshot)
        self.assertIsNot(result, profile)

        # Exact allowed delta: runtime.mindSource and top-level sourceHashes.
        self.assertEqual(set(result["runtime"]), {"python", "pwsh", "mindSource"})
        self.assertEqual(result["runtime"]["mindSource"], NEW_ROOT)
        self.assertEqual(
            result["sourceHashes"],
            {
                NEW_ROOT + r"\onoes_mind\core\alpha.py": _DIGEST_A,
                NEW_ROOT + r"\onoes_mind\modules\beta.py": _DIGEST_C,
                _PIN_EXTERNAL: _DIGEST_E,
            },
        )
        self.assertNotIn("sourceHashes", result["runtime"])
        self.assertNotIn("sourceHashes", profile["runtime"])

        for key in profile:
            if key not in ("runtime", "sourceHashes"):
                self.assertEqual(result[key], snapshot[key])
                if isinstance(snapshot[key], (dict, list)):
                    self.assertIsNot(result[key], snapshot[key])
        for key in ("python", "pwsh"):
            self.assertEqual(result["runtime"][key], snapshot["runtime"][key])

        # Deep copy: nested mutable structures are independent copies.
        self.assertIsNot(result["grants"], profile["grants"])
        self.assertIsNot(result["grants"][0], profile["grants"][0])
        self.assertIsNot(
            result["credentials"]["nested"]["more"],
            profile["credentials"]["nested"]["more"],
        )

    def test_manifest_and_input_validation(self):
        bad_cases = [
            # digest format
            dict(before={"onoes_mind/core/alpha.py": "xyz"}, after=_after()),
            dict(before=_before(), after={"onoes_mind/core/alpha.py": _UPPER64}),
            dict(before={"onoes_mind/core/alpha.py": _DIGEST_A + "0"}, after=_after()),
            # empty manifest
            dict(before={}, after=_after()),
            # wrong package prefix
            dict(
                before={"other_mind/core/alpha.py": _DIGEST_A},
                after={"other_mind/core/alpha.py": _DIGEST_A},
            ),
            # manifest traversal / absolute / drive-anchored
            dict(
                before={"onoes_mind/../escape.py": _DIGEST_A},
                after={"onoes_mind/../escape.py": _DIGEST_A},
            ),
            dict(
                before={"onoes_mind/./core/alpha.py": _DIGEST_A,
                        "onoes_mind/modules/beta.py": _DIGEST_B},
                after={"onoes_mind/./core/alpha.py": _DIGEST_A,
                       "onoes_mind/modules/beta.py": _DIGEST_C},
            ),
            dict(
                before={"C:/onoes_mind/core/alpha.py": _DIGEST_A},
                after={"C:/onoes_mind/core/alpha.py": _DIGEST_A},
            ),
            # case-alias duplicate keys in one manifest
            dict(
                before={
                    "onoes_mind/core/alpha.py": _DIGEST_A,
                    "ONOES_MIND/CORE/ALPHA.PY": _DIGEST_A,
                },
                after={
                    "onoes_mind/core/alpha.py": _DIGEST_A,
                    "ONOES_MIND/CORE/ALPHA.PY": _DIGEST_A,
                },
            ),
        ]
        for index, kwargs in enumerate(bad_cases):
            with self.subTest(case=index):
                merged = {"before": _before(), "after": _after()}
                merged.update(kwargs)
                with self.assertRaises(ValueError) as ctx:
                    rebind_runtime_source(
                        _profile(),
                        old_root=OLD_ROOT,
                        new_root=NEW_ROOT,
                        **merged,
                    )
                self.assertEqual(str(ctx.exception), "Invalid source rebind draft")

    def test_matched_set_must_cover_whole_manifest(self):
        # Missing package file in before/after.
        with self.assertRaises(ValueError):
            rebind_runtime_source(
                _profile(),
                old_root=OLD_ROOT,
                new_root=NEW_ROOT,
                before={"onoes_mind/core/alpha.py": _DIGEST_A},
                after={"onoes_mind/core/alpha.py": _DIGEST_C},
            )
        # Extra manifest file not present in the profile pins.
        with self.assertRaises(ValueError):
            rebind_runtime_source(
                _profile(),
                old_root=OLD_ROOT,
                new_root=NEW_ROOT,
                before={
                    "onoes_mind/core/alpha.py": _DIGEST_A,
                    "onoes_mind/modules/beta.py": _DIGEST_B,
                    "onoes_mind/core/extra.py": _DIGEST_D,
                },
                after={
                    "onoes_mind/core/alpha.py": _DIGEST_A,
                    "onoes_mind/modules/beta.py": _DIGEST_C,
                    "onoes_mind/core/extra.py": _DIGEST_D,
                },
            )
        # before/after relative sets differ.
        with self.assertRaises(ValueError):
            rebind_runtime_source(
                _profile(),
                old_root=OLD_ROOT,
                new_root=NEW_ROOT,
                before=_before(),
                after={"onoes_mind/core/alpha.py": _DIGEST_C},
            )
        # Current digest must equal the before entry.
        with self.assertRaises(ValueError):
            rebind_runtime_source(
                _profile(),
                old_root=OLD_ROOT,
                new_root=NEW_ROOT,
                before={
                    "onoes_mind/core/alpha.py": _DIGEST_D,
                    "onoes_mind/modules/beta.py": _DIGEST_B,
                },
                after=_after(),
            )

    def test_root_validation(self):
        bad_roots = [
            r"relative\path",
            r"\\server\share\root",
            "http://example.invalid/root",
            "D:\\Code\\new\x00hidden",
            "D:\\Code\\.\\old",
            "D:\\Code\\..\\old",
            "D:\\Code",
            "D:",
            "D:\\Code\\old|bad",
            "D:\\Code\\old<2>",
        ]
        for bad in bad_roots:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as ctx:
                    rebind_runtime_source(
                        _profile(),
                        old_root=bad if bad != "D:\\Code" else OLD_ROOT,
                        new_root=bad,
                        before=_before(),
                        after=_after(),
                    )
                self.assertEqual(str(ctx.exception), "Invalid source rebind draft")

        # Root isolation: ancestor/descendant overlaps are refused.
        overlaps = [
            (OLD_ROOT, OLD_ROOT + r"\deeper"),
            (OLD_ROOT, r"D:\Code\old\onoes_mind"),
            (r"D:\Code\old\deeper", OLD_ROOT),
            (OLD_ROOT, OLD_ROOT),
            (OLD_ROOT, r"d:\code\OLD"),
        ]
        for old, new in overlaps:
            with self.subTest(old=old, new=new):
                with self.assertRaises(ValueError):
                    rebind_runtime_source(
                        _profile(),
                        old_root=old,
                        new_root=new,
                        before=_before(),
                        after=_after(),
                    )

    def test_runtime_and_top_level_shape_validation(self):
        # runtime must have EXACTLY python, pwsh, mindSource.
        for extra in ("sourceHashes", "pythonExe"):
            profile = _profile()
            profile["runtime"][extra] = r"C:\somewhere\thing.exe"
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError) as ctx:
                    _rebind(profile)
                self.assertEqual(
                    str(ctx.exception), "Invalid source rebind draft"
                )

        for missing in ("python", "pwsh", "mindSource"):
            profile = _profile()
            del profile["runtime"][missing]
            with self.subTest(missing=missing):
                with self.assertRaises(ValueError):
                    _rebind(profile)

        # A non-string runtime field is refused.
        profile = _profile()
        profile["runtime"]["python"] = 3
        with self.assertRaises(ValueError):
            _rebind(profile)

        # sourceHashes must be TOP-LEVEL; nesting it in runtime is refused.
        profile = _profile()
        del profile["sourceHashes"]
        profile["runtime"]["sourceHashes"] = {
            _PIN_ONE: _DIGEST_A,
            _PIN_TWO: _DIGEST_B,
            _PIN_EXTERNAL: _DIGEST_E,
        }
        with self.assertRaises(ValueError):
            _rebind(profile)

        # Missing or non-dict top-level sourceHashes is refused.
        profile = _profile()
        del profile["sourceHashes"]
        with self.assertRaises(ValueError):
            _rebind(profile)

        # mindSource must equal old_root string exactly, not a normalized form.
        profile = _profile()
        profile["runtime"]["mindSource"] = r"D:\Code\other"
        with self.assertRaises(ValueError):
            _rebind(profile)

        profile = _profile()
        profile["runtime"]["mindSource"] = r"d:\code\old"
        with self.assertRaises(ValueError):
            _rebind(profile)

        profile = _profile()
        profile["runtime"]["mindSource"] = OLD_ROOT + "\\"
        with self.assertRaises(ValueError):
            _rebind(profile)

    def test_source_pin_validation_and_new_root_mixing(self):
        # Non-package pin under the new root: refuse.
        profile = _profile()
        profile["sourceHashes"][NEW_ROOT + r"\libs\helper.py"] = _DIGEST_E
        with self.assertRaises(ValueError):
            _rebind(profile)

        # Non-package pin exactly equal to the new root: refuse.
        profile = _profile()
        del profile["sourceHashes"][_PIN_EXTERNAL]
        profile["sourceHashes"][NEW_ROOT] = _DIGEST_E
        with self.assertRaises(ValueError):
            _rebind(profile)

        # Alias-duplicate pins (case/separator variants) are refused, not merged.
        profile = _profile()
        del profile["sourceHashes"][_PIN_ONE]
        profile["sourceHashes"][
            OLD_ROOT + r"\ONOES_MIND\Core\Alpha.py"
        ] = _DIGEST_A
        profile["sourceHashes"][
            OLD_ROOT + r"\onoes_mind/core/alpha.py"
        ] = _DIGEST_A
        with self.assertRaises(ValueError):
            _rebind(profile)

        # External pins that canonicalize to the same path are refused.
        profile = _profile()
        profile["sourceHashes"][r"c:\tools\helper\PYTHON.EXE"] = _DIGEST_E
        with self.assertRaises(ValueError):
            _rebind(profile)

        # Non-package pins under the old code root remain unchanged.
        profile = _profile()
        external = OLD_ROOT + r"\vendor\thing.dll"
        profile["sourceHashes"][external] = _DIGEST_E
        self.assertEqual(_rebind(profile)["sourceHashes"][external], _DIGEST_E)

        # Invalid pin shape (relative) is refused.
        profile = _profile()
        profile["sourceHashes"]["relative/dep.dll"] = _DIGEST_E
        with self.assertRaises(ValueError):
            _rebind(profile)

        # Raw dot/dotdot segments in a pin are refused before normalization.
        for bad_pin in (
            OLD_ROOT + r"\onoes_mind\core\.\alpha2.py",
            OLD_ROOT + r"\onoes_mind\core\..\core\alpha2.py",
        ):
            with self.subTest(bad_pin=bad_pin):
                profile = _profile()
                profile["sourceHashes"][bad_pin] = _DIGEST_E
                with self.assertRaises(ValueError):
                    _rebind(profile)

        # Forbidden filename characters in a pin are refused.
        profile = _profile()
        profile["sourceHashes"][OLD_ROOT + r"\onoes_mind\core\al?pha.py"] = _DIGEST_E
        with self.assertRaises(ValueError):
            _rebind(profile)

    def test_nonpackage_pins_preserved_including_case(self):
        profile = _profile()
        external_key = r"C:\MixedCase\Tools\PyRunner.EXE"
        profile["sourceHashes"][external_key] = _DIGEST_D
        result = _rebind(profile)
        self.assertIn(external_key, result["sourceHashes"])
        self.assertEqual(result["sourceHashes"][external_key], _DIGEST_D)
        self.assertNotIn(external_key.lower(), result["sourceHashes"])
        self.assertEqual(result["runtime"]["python"], profile["runtime"]["python"])
        self.assertEqual(result["runtime"]["pwsh"], profile["runtime"]["pwsh"])

        # Pins under old_root outside the package stay untouched in spelling.
        outside_key = OLD_ROOT + r"\Vendor\Thing.DLL"
        profile = _profile()
        profile["sourceHashes"][outside_key] = _DIGEST_D
        result = _rebind(profile)
        self.assertIn(outside_key, result["sourceHashes"])
        self.assertEqual(result["sourceHashes"][outside_key], _DIGEST_D)

    def test_equivalent_relative_separators_no_alias_merge(self):
        before = {
            "onoes_mind/core/alpha.py": _DIGEST_A,
            "onoes_mind\\modules\\beta.py": _DIGEST_B,
        }
        after = {
            "ONOES_MIND/core\\alpha.py": _DIGEST_A,
            "onoes_mind/modules/beta.py": _DIGEST_C,
        }
        result = rebind_runtime_source(
            _profile(),
            old_root=OLD_ROOT,
            new_root=NEW_ROOT,
            before=before,
            after=after,
        )
        self.assertEqual(
            result["sourceHashes"],
            {
                NEW_ROOT + r"\onoes_mind\core\alpha.py": _DIGEST_A,
                NEW_ROOT + r"\onoes_mind\modules\beta.py": _DIGEST_C,
                _PIN_EXTERNAL: _DIGEST_E,
            },
        )
        # A separator-only alias duplicate inside one manifest is still refused.
        with self.assertRaises(ValueError):
            rebind_runtime_source(
                _profile(),
                old_root=OLD_ROOT,
                new_root=NEW_ROOT,
                before={
                    "onoes_mind/core/alpha.py": _DIGEST_A,
                    "onoes_mind\\core\\alpha.py": _DIGEST_A,
                    "onoes_mind/modules/beta.py": _DIGEST_B,
                },
                after=_after(),
            )


if __name__ == "__main__":
    unittest.main()
