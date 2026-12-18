"""Command-line entry point for the regression checker."""

import argparse

from .checker import run_scenario, SCENARIOS, shortest_invariant_replay
from .service import PROFILES


def print_failure(failure):
    for index, step in enumerate(failure.trace, start=1):
        print("  {}. {}({}) -> HTTP {} {}".format(
            index, step.action, step.user, step.status, step.result
        ))
        print("     state: capacity={}, remaining={}, active_users={}".format(
            step.snapshot["capacity"], step.snapshot["remaining"],
            step.snapshot["active_users"]
        ))
    print("  {}: expected {!r}, observed {!r}".format(
        failure.rule, failure.expected, failure.actual
    ))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check seat reservation rules over HTTP.")
    parser.add_argument("--profile", choices=PROFILES, default="healthy")
    args = parser.parse_args(argv)

    print("Profile: {}".format(args.profile))
    failures = 0
    for scenario in SCENARIOS:
        failure = run_scenario(scenario, args.profile)
        if failure is None:
            print("PASS {}".format(scenario.name))
            continue
        failures += 1
        print("FAIL {}".format(scenario.name))
        print_failure(failure)
        if failure.rule not in ("operation-result", "active-users"):
            shortest = shortest_invariant_replay(failure, scenario.capacity, args.profile)
            if len(shortest.trace) < len(failure.trace):
                print("  Shortest replay from this scenario:")
                print_failure(shortest)
    print("{} passed, {} failed".format(len(SCENARIOS) - failures, failures))
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
