#!/usr/bin/env python3
"""Benchmark deterministic Oracle EPM routing and planning without network I/O."""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable


SCRIPTS_ROOT = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_ROOT.parent
sys.path.insert(0, str(SCRIPTS_ROOT))

from epm_api_core.group_router import GroupRouter  # noqa: E402
from epm_api_core.planner import make_plan  # noqa: E402
from epm_api_core.registry import Registry  # noqa: E402
from epm_api_core.router import Router  # noqa: E402


BUSINESS = "Planning"
GROUP_ID = "migration-application-snapshots"
GROUP_QUERY = "migration and application snapshots"
OPERATION_ID = "infra.backups.list"
OPERATION_QUERY = "list backups"
OPERATION_RESOLVE_QUERY = "list epm backups"
BASE_URL = "https://epm-benchmark.oraclecloud.com"

# These are regression tripwires, not service-level objectives. They are
# deliberately loose enough for shared CI hosts while still catching large
# accidental slowdowns or the loss of lazy loading.
P95_BUDGETS_MS: dict[str, dict[str, float]] = {
    "cold_process": {
        "group_route": 2_500.0,
        "operation_route_first": 2_500.0,
        "resolve": 3_000.0,
        "selected_registry_load": 2_500.0,
        "all_registries_load": 3_000.0,
        "make_plan": 3_000.0,
    },
    "warm_in_process": {
        "group_route": 20.0,
        "operation_route_first": 200.0,
        "operation_route_repeat": 25.0,
        "resolve": 30.0,
        "selected_registry_load": 200.0,
        "all_registries_load": 750.0,
        "make_plan": 30.0,
    },
}

WARM_INNER_ITERATIONS = {
    "group_route": 200,
    "operation_route_first": 1,
    "operation_route_repeat": 100,
    "resolve": 100,
    "selected_registry_load": 1,
    "all_registries_load": 1,
    "make_plan": 100,
}

WORKER_SCENARIOS = tuple(P95_BUDGETS_MS["cold_process"])


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def summarize_ms(timings: list[float], iterations_per_sample: int) -> dict[str, Any]:
    """Return stable distribution statistics using nearest-rank p95."""

    ordered = sorted(timings)
    p95_index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return {
        "samples": len(ordered),
        "iterations_per_sample": iterations_per_sample,
        "min_ms": round(ordered[0], 6),
        "median_ms": round(statistics.median(ordered), 6),
        "p95_ms": round(ordered[p95_index], 6),
        "stdev_ms": round(statistics.pstdev(ordered), 6),
    }


def measure(
    call: Callable[[], object],
    *,
    samples: int,
    iterations_per_sample: int = 1,
) -> dict[str, Any]:
    """Measure average per-call time for each sample, excluding GC pauses."""

    timings: list[float] = []
    gc_was_enabled = gc.isenabled()
    try:
        gc.disable()
        for _ in range(samples):
            started = time.perf_counter_ns()
            for _ in range(iterations_per_sample):
                call()
            elapsed_ns = time.perf_counter_ns() - started
            timings.append(elapsed_ns / 1_000_000 / iterations_per_sample)
    finally:
        if gc_was_enabled:
            gc.enable()
    return summarize_ms(timings, iterations_per_sample)


class Fixture:
    """Paths and constructors shared by every deterministic scenario."""

    def __init__(self) -> None:
        self.group_index = SKILL_ROOT / "references" / "group-index.json"
        self.operation_index = (
            SKILL_ROOT / "references" / "operation-route-index.json"
        )
        self.integrity = json.loads(
            (SKILL_ROOT / "references" / "integrity-manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.group_index_document = json.loads(
            self.group_index.read_text(encoding="utf-8")
        )
        self.files = self.integrity["files"]
        self.manifest_root = (
            SKILL_ROOT
            / GROUP_ID
            / "references"
            / "registry"
        )

    def new_group_router(self) -> GroupRouter:
        return GroupRouter(
            self.group_index,
            self.operation_index,
            group_index_sha256=self.files["Core/references/group-index.json"],
            operation_index_sha256=self.files[
                "Core/references/operation-route-index.json"
            ],
        )

    def load_registry(self) -> Registry:
        return Registry.load(
            self.manifest_root,
            implementation_root=SCRIPTS_ROOT,
        )

    def load_all_registries(self) -> tuple[Registry, ...]:
        """Load all groups while hashing shared implementation bytes only once."""

        snapshot = Registry.snapshot_implementation(SCRIPTS_ROOT)
        registries = []
        for group in self.group_index_document["groups"]:
            registry_root = (
                SKILL_ROOT
                / group["skill_relpath"]
                / "references"
                / "registry"
            )
            registries.append(
                Registry.load(
                    registry_root,
                    implementation_root=SCRIPTS_ROOT,
                    implementation_snapshot=snapshot,
                )
            )
        return tuple(registries)


def resolve_operation(registry: Registry) -> dict[str, Any]:
    return Router(registry, SCRIPTS_ROOT / "ontology.json").resolve(
        OPERATION_RESOLVE_QUERY,
        context={"business": BUSINESS},
        team=GROUP_ID,
    )


def build_plan(registry: Registry) -> dict[str, Any]:
    return make_plan(
        registry,
        OPERATION_ID,
        BASE_URL,
        {},
        {"auth_method": "basic", "business": BUSINESS},
        route={
            "operation_id": OPERATION_ID,
            "selection": "offline-performance-benchmark",
            "team": GROUP_ID,
        },
    )


def run_worker(scenario: str) -> None:
    """Execute one scenario in a fresh interpreter for the cold benchmark."""

    fixture = Fixture()
    if scenario == "group_route":
        fixture.new_group_router().resolve(GROUP_QUERY, business=BUSINESS)
    elif scenario == "operation_route_first":
        fixture.new_group_router().resolve(OPERATION_QUERY, business=BUSINESS)
    elif scenario == "resolve":
        resolve_operation(fixture.load_registry())
    elif scenario == "selected_registry_load":
        fixture.load_registry()
    elif scenario == "all_registries_load":
        fixture.load_all_registries()
    elif scenario == "make_plan":
        build_plan(fixture.load_registry())
    else:  # pragma: no cover - argparse constrains this internal value.
        raise ValueError(f"Unknown worker scenario: {scenario}")


def cold_process(scenario: str) -> None:
    environment = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
    }
    if scenario == "group_route":
        command = [
            sys.executable,
            str(SCRIPTS_ROOT / "epm_api.py"),
            "route",
            "--business",
            BUSINESS,
            "--query",
            GROUP_QUERY,
        ]
    elif scenario == "operation_route_first":
        command = [
            sys.executable,
            str(SCRIPTS_ROOT / "epm_api.py"),
            "route",
            "--business",
            BUSINESS,
            "--query",
            OPERATION_QUERY,
        ]
    elif scenario == "resolve":
        command = [
            sys.executable,
            str(SCRIPTS_ROOT / "epm_api.py"),
            "resolve",
            "--business",
            BUSINESS,
            "--query",
            OPERATION_QUERY,
        ]
    else:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--worker",
            scenario,
        ]
    result = subprocess.run(
        command,
        cwd=SKILL_ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise RuntimeError(f"Cold {scenario} worker failed: {detail}")


def inventory(fixture: Fixture, registry: Registry) -> dict[str, Any]:
    manifest_files = sorted(
        SKILL_ROOT
        / group["skill_relpath"]
        / "references"
        / "registry"
        / group["id"]
        / "operations.json"
        for group in fixture.group_index_document["groups"]
    )
    selected_manifest = fixture.manifest_root / GROUP_ID / "operations.json"
    total_manifest_bytes = sum(path.stat().st_size for path in manifest_files)
    selected_bytes = selected_manifest.stat().st_size
    return {
        "catalog": {
            "groups": fixture.integrity["group_count"],
            "operation_records": fixture.integrity["operation_records"],
            "unique_operation_ids": fixture.integrity["unique_operation_ids"],
            "selected_group_operations": len(registry.operations),
        },
        "lazy_loading": {
            "group_index_bytes": fixture.group_index.stat().st_size,
            "operation_route_index_bytes": fixture.operation_index.stat().st_size,
            "selected_group_manifest_bytes": selected_bytes,
            "all_group_manifests_bytes": total_manifest_bytes,
            "selected_manifest_fraction": round(
                selected_bytes / total_manifest_bytes,
                6,
            ),
        },
    }


def assess_budgets(
    measurements: dict[str, dict[str, dict[str, Any]]],
    *,
    enabled: bool,
) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    if enabled:
        for mode, scenarios in P95_BUDGETS_MS.items():
            for scenario, maximum in scenarios.items():
                observed = measurements[mode][scenario]["p95_ms"]
                if observed > maximum:
                    failures.append(
                        {
                            "mode": mode,
                            "scenario": scenario,
                            "observed_p95_ms": observed,
                            "maximum_p95_ms": maximum,
                        }
                    )
    return {
        "enabled": enabled,
        "status": "FAIL" if failures else ("PASS" if enabled else "NOT_RUN"),
        "failures": failures,
        "maximum_p95_ms": P95_BUDGETS_MS,
    }


def run_benchmark(
    *,
    cold_samples: int,
    warm_samples: int,
    assert_budgets: bool,
) -> dict[str, Any]:
    fixture = Fixture()
    registry = fixture.load_registry()
    operation_router = Router(registry, SCRIPTS_ROOT / "ontology.json")
    repeat_router = fixture.new_group_router()
    repeat_router.resolve(OPERATION_QUERY, business=BUSINESS)

    warm_calls: dict[str, Callable[[], object]] = {
        "group_route": lambda: repeat_router.resolve(
            GROUP_QUERY,
            business=BUSINESS,
        ),
        "operation_route_first": lambda: fixture.new_group_router().resolve(
            OPERATION_QUERY,
            business=BUSINESS,
        ),
        "operation_route_repeat": lambda: repeat_router.resolve(
            OPERATION_QUERY,
            business=BUSINESS,
        ),
        "resolve": lambda: operation_router.resolve(
            OPERATION_RESOLVE_QUERY,
            context={"business": BUSINESS},
            team=GROUP_ID,
        ),
        "selected_registry_load": fixture.load_registry,
        "all_registries_load": fixture.load_all_registries,
        "make_plan": lambda: build_plan(registry),
    }

    measurements = {
        "cold_process": {
            scenario: measure(
                lambda selected=scenario: cold_process(selected),
                samples=cold_samples,
            )
            for scenario in WORKER_SCENARIOS
        },
        "warm_in_process": {
            scenario: measure(
                call,
                samples=warm_samples,
                iterations_per_sample=WARM_INNER_ITERATIONS[scenario],
            )
            for scenario, call in warm_calls.items()
        },
    }
    result: dict[str, Any] = {
        "schema_version": "2.0",
        "benchmark_type": "oracle-epm-offline-performance",
        "network_calls": 0,
        "configuration": {
            "cold_samples": cold_samples,
            "warm_samples": warm_samples,
            "clock": "time.perf_counter_ns",
            "p95_method": "nearest-rank",
            "warm_sample_value": "average milliseconds per call",
        },
        "scenario_semantics": {
            "cold_process": {
                "group_route": "fresh production CLI process; group index only",
                "operation_route_first": (
                    "fresh production CLI process; operation index lazy load"
                ),
                "resolve": "fresh production CLI process; route and registry resolve",
                "selected_registry_load": "fresh benchmark process; registry load",
                "all_registries_load": (
                    "fresh benchmark process; all group registries share one "
                    "implementation snapshot"
                ),
                "make_plan": "fresh benchmark process; registry load and plan build",
            },
            "warm_in_process": {
                "group_route": "preloaded group router",
                "operation_route_first": "fresh router and first operation-index use",
                "operation_route_repeat": "preloaded operation index",
                "resolve": "preloaded registry and operation router",
                "selected_registry_load": "repeat registry parse and validation",
                "all_registries_load": (
                    "all group registries; implementation bytes hashed once per sample"
                ),
                "make_plan": "preloaded registry",
            },
        },
        "fixture": {
            "business": BUSINESS,
            "group_id": GROUP_ID,
            "operation_id": OPERATION_ID,
        },
        **inventory(fixture, registry),
        "measurements_ms": measurements,
    }
    result["budget_assertions"] = assess_budgets(
        measurements,
        enabled=assert_budgets,
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Benchmark local deterministic EPM routing and planning"
    )
    parser.add_argument(
        "--cold-samples",
        type=positive_int,
        default=5,
        help="fresh-process samples per cold scenario (default: 5)",
    )
    parser.add_argument(
        "--warm-samples",
        type=positive_int,
        default=21,
        help="batched in-process samples per warm scenario (default: 21)",
    )
    parser.add_argument(
        "--assert-budgets",
        action="store_true",
        help="exit nonzero if a scenario exceeds its generous p95 regression budget",
    )
    parser.add_argument(
        "--worker",
        choices=WORKER_SCENARIOS,
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.worker:
        run_worker(args.worker)
        return 0

    result = run_benchmark(
        cold_samples=args.cold_samples,
        warm_samples=args.warm_samples,
        assert_budgets=args.assert_budgets,
    )
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if result["budget_assertions"]["status"] == "FAIL":
        sys.stderr.write("One or more performance regression budgets failed.\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
