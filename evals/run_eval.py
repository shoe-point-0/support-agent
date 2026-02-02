"""Golden Set Evaluation Runner.

Runs the support agent graph against the golden set and outputs
a pass/fail table for assignment evidence.

Usage:
    uv run python -m evals.run_eval
    uv run python -m evals.run_eval --verbose
    uv run python -m evals.run_eval --output results.md
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


@dataclass
class EvalResult:
    """Result of a single evaluation."""

    id: int
    category: str
    input_preview: str
    triage_pass: bool
    tools_pass: bool
    artifacts_pass: bool
    overall_pass: bool
    errors: list[str] = field(default_factory=list)
    actual_triage: str = ""
    actual_tools: list[str] = field(default_factory=list)
    actual_artifacts: dict[str, Any] = field(default_factory=dict)


def load_golden_set(path: Path) -> list[dict[str, Any]]:
    """Load the golden set from JSON."""
    with open(path) as f:
        return json.load(f)


def check_triage(expected: str, actual: str) -> bool:
    """Check if triage classification matches."""
    return expected.upper() == actual.upper()


def check_tool_sequence(expected: list[str], actual: list[str]) -> bool:
    """Check if all expected tools are present in actual (subset check).
    
    We use subset matching because the implementation may call additional
    internal tools (like 'classify_request', 'verify_fix', 'analyze_issue')
    that aren't in the expected sequence but are valid.
    """
    actual_set = set(actual)
    return all(tool in actual_set for tool in expected)


def check_artifacts(expected: dict[str, str], actual: dict[str, Any]) -> bool:
    """Check if required artifacts exist and meet criteria."""
    for key, requirement in expected.items():
        if key not in actual:
            return False
        if requirement == "non_empty" and not actual[key]:
            return False
    return True


def run_single_eval(test_case: dict[str, Any], dry_run: bool = False) -> EvalResult:
    """Run a single evaluation against the graph.
    
    Args:
        test_case: The golden set test case
        dry_run: If True, use local fallbacks instead of real APIs
    """
    result = EvalResult(
        id=test_case["id"],
        category=test_case["category"],
        input_preview=test_case["input"][:50] + "..." if len(test_case["input"]) > 50 else test_case["input"],
        triage_pass=False,
        tools_pass=False,
        artifacts_pass=False,
        overall_pass=False,
    )

    try:
        import os
        from agent.graph import get_graph
        
        # Force fallback mode by clearing credentials temporarily
        saved_env = {}
        if dry_run:
            keys_to_clear = [
                "JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN",
                "BITBUCKET_USERNAME", "BITBUCKET_APP_PASSWORD",
            ]
            for key in keys_to_clear:
                saved_env[key] = os.environ.get(key)
                if key in os.environ:
                    del os.environ[key]
            
            # Clear settings cache to pick up new env
            from config import get_settings
            get_settings.cache_clear()
        
        try:
            graph = get_graph()
            state = graph.invoke({"user_input": test_case["input"]})
        finally:
            # Restore environment
            if dry_run:
                for key, value in saved_env.items():
                    if value is not None:
                        os.environ[key] = value
                from config import get_settings
                get_settings.cache_clear()

        # Extract results from state
        result.actual_triage = state.get("triage_type", "")
        result.actual_tools = state.get("tools_called", [])
        result.actual_artifacts = {
            k: state.get(k) for k in test_case.get("expected_artifacts", {}).keys()
        }

        # Check triage
        result.triage_pass = check_triage(
            test_case["expected_triage"],
            result.actual_triage
        )
        if not result.triage_pass:
            result.errors.append(
                f"Triage: expected {test_case['expected_triage']}, got {result.actual_triage}"
            )

        # Check tool sequence
        result.tools_pass = check_tool_sequence(
            test_case["expected_tool_sequence"],
            result.actual_tools
        )
        if not result.tools_pass:
            result.errors.append(
                f"Tools: expected {test_case['expected_tool_sequence']}, got {result.actual_tools}"
            )

        # Check artifacts
        result.artifacts_pass = check_artifacts(
            test_case.get("expected_artifacts", {}),
            state
        )
        if not result.artifacts_pass:
            missing = [
                k for k in test_case.get("expected_artifacts", {}).keys()
                if not state.get(k)
            ]
            result.errors.append(f"Missing artifacts: {missing}")

        # Overall pass requires all checks
        result.overall_pass = all([
            result.triage_pass,
            result.tools_pass,
            result.artifacts_pass
        ])

    except Exception as e:
        result.errors.append(f"Exception: {e}")

    return result


def format_table(results: list[EvalResult]) -> str:
    """Format results as a markdown table."""
    lines = [
        "| ID | Category | Input | Triage | Tools | Artifacts | Result |",
        "|:--:|:--------:|:------|:------:|:-----:|:---------:|:------:|",
    ]

    for r in results:
        triage_icon = "✅" if r.triage_pass else "❌"
        tools_icon = "✅" if r.tools_pass else "❌"
        artifacts_icon = "✅" if r.artifacts_pass else "❌"
        result_icon = "✅ PASS" if r.overall_pass else "❌ FAIL"

        lines.append(
            f"| {r.id} | {r.category} | {r.input_preview} | {triage_icon} | {tools_icon} | {artifacts_icon} | {result_icon} |"
        )

    return "\n".join(lines)


def format_summary(results: list[EvalResult]) -> str:
    """Format summary statistics."""
    total = len(results)
    passed = sum(1 for r in results if r.overall_pass)
    failed = total - passed

    by_category: dict[str, dict[str, int]] = {}
    for r in results:
        if r.category not in by_category:
            by_category[r.category] = {"passed": 0, "failed": 0}
        if r.overall_pass:
            by_category[r.category]["passed"] += 1
        else:
            by_category[r.category]["failed"] += 1

    lines = [
        "",
        "## Summary",
        "",
        f"**Total:** {passed}/{total} passed ({100 * passed / total:.1f}%)",
        "",
        "### By Category",
        "",
        "| Category | Passed | Failed | Rate |",
        "|:---------|-------:|-------:|-----:|",
    ]

    for cat, stats in sorted(by_category.items()):
        cat_total = stats["passed"] + stats["failed"]
        rate = 100 * stats["passed"] / cat_total if cat_total > 0 else 0
        lines.append(f"| {cat} | {stats['passed']} | {stats['failed']} | {rate:.0f}% |")

    return "\n".join(lines)


def format_errors(results: list[EvalResult], verbose: bool = False) -> str:
    """Format error details for failed tests."""
    failed = [r for r in results if not r.overall_pass]
    if not failed:
        return "\n\n## Errors\n\nNo errors - all tests passed! 🎉"

    lines = ["", "## Errors", ""]
    for r in failed:
        lines.append(f"### Test {r.id}: {r.category}")
        lines.append(f"**Input:** {r.input_preview}")
        for err in r.errors:
            lines.append(f"- {err}")
        if verbose:
            lines.append(f"- Actual triage: `{r.actual_triage}`")
            lines.append(f"- Actual tools: `{r.actual_tools}`")
        lines.append("")

    return "\n".join(lines)


def run_eval(
    golden_set_path: Path,
    output_path: Path | None = None,
    verbose: bool = False,
    dry_run: bool = False,
) -> tuple[list[EvalResult], str]:
    """Run full evaluation and generate report.
    
    Args:
        golden_set_path: Path to the golden set JSON
        output_path: Optional path to write report
        verbose: Include verbose error details
        dry_run: Use local fallbacks instead of real APIs
    """
    golden_set = load_golden_set(golden_set_path)
    results = [run_single_eval(tc, dry_run=dry_run) for tc in golden_set]

    # Generate report
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_lines = [
        "# Golden Set Evaluation Report",
        "",
        f"**Generated:** {timestamp}",
        f"**Golden Set:** {golden_set_path.name}",
        "",
        "## Results",
        "",
        format_table(results),
        format_summary(results),
        format_errors(results, verbose),
    ]
    report = "\n".join(report_lines)

    # Output
    if output_path:
        output_path.write_text(report)
        print(f"Report written to: {output_path}")
    else:
        print(report)

    return results, report


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Run golden set evaluation")
    parser.add_argument(
        "--golden-set",
        type=Path,
        default=Path(__file__).parent / "golden_set.json",
        help="Path to golden set JSON file",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Output file for report (default: stdout)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Include verbose error details",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use local fallbacks instead of real Jira/Bitbucket APIs",
    )
    args = parser.parse_args()

    if args.dry_run:
        print("🔸 DRY RUN MODE: Using local fallbacks (no real API calls)\n")

    results, _ = run_eval(args.golden_set, args.output, args.verbose, args.dry_run)

    # Exit code: 0 if all pass, 1 if any fail
    all_passed = all(r.overall_pass for r in results)
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
