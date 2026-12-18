import io
import unittest
from contextlib import redirect_stdout

from booking_regression.__main__ import main
from booking_regression.checker import run_scenario, SCENARIOS, shortest_invariant_replay


class RegressionTests(unittest.TestCase):
    def test_healthy_service_passes_every_scenario(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario.name):
                self.assertIsNone(run_scenario(scenario, "healthy"))

    def test_each_fixture_has_one_expected_failure(self):
        cases = (
            ("duplicate-cancel", "cancel twice", "remaining-within-capacity", "<= 1", 2),
            ("overbooking", "reject when full", "remaining-nonnegative", ">= 0", -1),
            ("duplicate-reserve", "reserve twice", "seat-conservation", 1, 0),
        )
        for profile, name, rule, expected, actual in cases:
            with self.subTest(profile=profile):
                failing = []
                for scenario in SCENARIOS:
                    failure = run_scenario(scenario, profile)
                    if failure is not None:
                        failing.append((scenario.name, failure.rule, failure.expected, failure.actual))
                self.assertEqual(failing, [(name, rule, expected, actual)])

    def test_duplicate_cancel_can_be_reproduced_in_one_step(self):
        scenario = next(case for case in SCENARIOS if case.name == "cancel twice")
        original = run_scenario(scenario, "duplicate-cancel")
        self.assertEqual(len(original.trace), 3)

        replay = shortest_invariant_replay(original, scenario.capacity, "duplicate-cancel")
        self.assertEqual(replay.rule, original.rule)
        self.assertEqual([(step.action, step.user) for step in replay.trace], [("cancel", "alice")])

    def test_overbooking_needs_two_distinct_users_to_reproduce(self):
        scenario = next(case for case in SCENARIOS if case.name == "reject when full")
        original = run_scenario(scenario, "overbooking")
        replay = shortest_invariant_replay(original, scenario.capacity, "overbooking")
        self.assertEqual(replay, original)
        self.assertEqual([step.user for step in replay.trace], ["alice", "bob"])

    def test_cli_reports_failure_and_returns_nonzero(self):
        output = io.StringIO()
        with redirect_stdout(output):
            exit_code = main(["--profile", "duplicate-cancel"])
        self.assertEqual(exit_code, 1)
        report = output.getvalue()
        self.assertIn("FAIL cancel twice", report)
        self.assertIn("HTTP 200 already_cancelled", report)
        self.assertIn("remaining-within-capacity: expected '<= 1', observed 2", report)
        self.assertIn("Shortest replay from this scenario:", report)
        self.assertIn("3 passed, 1 failed", report)


if __name__ == "__main__":
    unittest.main()
