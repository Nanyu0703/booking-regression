"""Replay fixed scenarios through HTTP and compare with expected public state."""

import json
from dataclasses import dataclass
from itertools import combinations
from typing import Optional, Tuple
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

from .service import local_service


LOCAL_OPENER = build_opener(ProxyHandler({}))


@dataclass(frozen=True)
class Step:
    action: str
    user: str
    status: int
    result: str
    active_users: Tuple[str, ...]


@dataclass(frozen=True)
class Scenario:
    name: str
    capacity: int
    steps: Tuple[Step, ...]


SCENARIOS = (
    Scenario("cancel twice", 1, (
        Step("reserve", "alice", 201, "reserved", ("alice",)),
        Step("cancel", "alice", 200, "cancelled", ()),
        Step("cancel", "alice", 200, "already_cancelled", ()),
    )),
    Scenario("reject when full", 1, (
        Step("reserve", "alice", 201, "reserved", ("alice",)),
        Step("reserve", "bob", 409, "full", ("alice",)),
    )),
    Scenario("reserve twice", 2, (
        Step("reserve", "alice", 201, "reserved", ("alice",)),
        Step("reserve", "alice", 200, "already_reserved", ("alice",)),
    )),
    Scenario("reuse released seat", 1, (
        Step("reserve", "alice", 201, "reserved", ("alice",)),
        Step("cancel", "alice", 200, "cancelled", ()),
        Step("reserve", "bob", 201, "reserved", ("bob",)),
    )),
)


@dataclass(frozen=True)
class Observation:
    action: str
    user: str
    status: int
    result: str
    snapshot: dict


@dataclass(frozen=True)
class Failure:
    rule: str
    expected: object
    actual: object
    trace: Tuple[Observation, ...]


def request(url, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    try:
        response = LOCAL_OPENER.open(
            Request(url, data=data, headers=headers, method=method), timeout=3
        )
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def observe(base_url, action, user):
    if action == "reserve":
        status, body = request(base_url + "/bookings", "POST", {"user": user})
    else:
        status, body = request(base_url + "/bookings/" + quote(user, safe=""), "DELETE")
    snapshot_status, snapshot = request(base_url + "/state")
    if snapshot_status != 200:
        raise RuntimeError("GET /state returned HTTP {}".format(snapshot_status))
    return Observation(action, user, status, body["result"], snapshot)


def invariant_failure(snapshot, capacity):
    remaining = snapshot["remaining"]
    if snapshot["capacity"] != capacity:
        return "capacity-stable", capacity, snapshot["capacity"]
    if remaining < 0:
        return "remaining-nonnegative", ">= 0", remaining
    if remaining > capacity:
        return "remaining-within-capacity", "<= {}".format(capacity), remaining
    active = snapshot["active_users"]
    if len(active) != len(set(active)):
        return "active-users-unique", "no duplicate users", active
    expected_remaining = capacity - len(active)
    if remaining != expected_remaining:
        return "seat-conservation", expected_remaining, remaining
    return None


def run_scenario(scenario, profile) -> Optional[Failure]:
    trace = []
    with local_service(scenario.capacity, profile) as base_url:
        for step in scenario.steps:
            seen = observe(base_url, step.action, step.user)
            trace.append(seen)
            issue = invariant_failure(seen.snapshot, scenario.capacity)
            if issue is not None:
                return Failure(*issue, tuple(trace))
            if (seen.status, seen.result) != (step.status, step.result):
                return Failure(
                    "operation-result", (step.status, step.result),
                    (seen.status, seen.result), tuple(trace)
                )
            actual_users = tuple(sorted(seen.snapshot["active_users"]))
            if actual_users != step.active_users:
                return Failure("active-users", step.active_users, actual_users, tuple(trace))
    return None


def shortest_invariant_replay(failure, capacity, profile):
    """Find the shortest order-preserving subsequence with the same invariant failure."""
    for length in range(1, len(failure.trace)):
        for candidate in combinations(failure.trace, length):
            replay = []
            with local_service(capacity, profile) as base_url:
                for step in candidate:
                    seen = observe(base_url, step.action, step.user)
                    replay.append(seen)
                    issue = invariant_failure(seen.snapshot, capacity)
                    if issue is not None:
                        if issue[0] == failure.rule:
                            return Failure(*issue, tuple(replay))
                        break
    return failure
