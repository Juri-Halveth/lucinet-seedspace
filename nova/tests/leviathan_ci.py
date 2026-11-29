"""Run the optional LEVIATHAN feature tests without silent module skips."""
import sys
import unittest
from pathlib import Path


def main():
    tests = Path(__file__).resolve().parent
    loader = unittest.TestLoader()
    groups = []
    for name in ("test_leviathan.py", "test_leviathan_integration.py", "test_netz_portal.py"):
        group = loader.discover(str(tests), pattern=name, top_level_dir=str(tests))
        if group.countTestCases() == 0:
            print(f"No LEVIATHAN tests discovered for {name}", file=sys.stderr)
            return 1
        groups.append(group)
    suite = unittest.TestSuite(groups)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun == 0 or result.skipped:
        print(f"LEVIATHAN tests must run without skips: {result.testsRun} run, "
              f"{len(result.skipped)} skipped", file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
