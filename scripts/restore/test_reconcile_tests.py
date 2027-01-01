"""The reconciliation tool must label causes conservatively: anything it cannot explain stays unclassified."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reconcile_tests as rt  # noqa: E402

POSIX = {"os_name": "posix", "server_import": "ModuleNotFoundError: No module named 'psutil'",
         "artifact_creation": "ARTIFACT_CREATION_UNAVAILABLE"}


def row(status, failures=(), script=None, file="backend/tests/test_x.py", tests=1, skipped=0):
    r = {"file": file, "named_in_ci": False,
         "pytest": {"status": status, "failures": list(failures), "tests": tests, "skipped": skipped, "skips": [], "exit": 1}}
    if script:
        r["script"] = script
    return r


def fail(hint, message="AssertionError: 1 != 2"):
    return {"test": "t::x", "hint": hint, "message": message, "detail_tail": ""}


class ReconcileToolTests(unittest.TestCase):
    def test_known_causes_and_unknown_text(self):
        self.assertEqual(rt.classify("E   ModuleNotFoundError: No module named 'psutil'"), "missing_dependency")
        self.assertEqual(rt.classify("ValueError: El comando documental no admite parámetros ejecutables"), "environment_windows")
        self.assertEqual(rt.classify("AssertionError: 'failed' != 'succeeded'"), "unclassified")

    def test_one_unexplained_failure_keeps_the_file_unclassified(self):
        status, _ = rt.final_status(row("failed", [fail("missing_dependency"), fail("unclassified")]), {}, {"os_name": "nt"})
        self.assertEqual(status, "unclassified")

    def test_override_is_host_scoped_and_never_hides_a_pass(self):
        overrides = {"backend/tests/test_x.py": {"status": "environment_limit", "evidence": "read on Linux", "applies_to": "posix"}}
        self.assertEqual(rt.final_status(row("failed", [fail("unclassified")]), overrides, POSIX)[0], "environment_limit")
        self.assertEqual(rt.final_status(row("failed", [fail("unclassified")]), overrides, {"os_name": "nt"})[0], "unclassified")
        self.assertEqual(rt.final_status(row("passed"), overrides, POSIX)[0], "passing")

    def test_all_skipped_file_is_skipped_not_passing(self):
        self.assertEqual(rt.final_status(row("passed_with_skips", tests=2, skipped=2), {}, POSIX)[0], "skipped")

    def test_harness_without_arguments_is_not_a_failure(self):
        script = {"status": "failed", "exit": 2, "tail": "error: the following arguments are required: --config"}
        self.assertEqual(rt.final_status(row("not_a_pytest_module", script=script), {}, POSIX)[0], "harness_needs_arguments")


if __name__ == "__main__":
    unittest.main()
