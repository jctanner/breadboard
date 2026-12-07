"""Curated evaluation recipes. Comparison machinery does not define grading."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvalProfile:
    label: str
    repository: str
    config: str
    skill: str
    run_name: str
    score_ranges: dict[str, tuple[int, int]]
    gates: tuple[str, ...]
    pins: tuple[str, ...]
    optional: tuple[str, ...] = ()


PROFILES = {
    "strat": EvalProfile(
        "Strat Creator", "fullsend-ai/strat-creator", "eval/strat-refine.yaml",
        ".claude/skills/strategy-refine/SKILL.md", "strat-creator-eval",
        dict.fromkeys(("feasibility_score", "testability_score", "scope_score", "architecture_score"), (0, 2)),
        ("files_exist", "strategy_nonempty", "frontmatter_valid",
         "recommendation_consistency", "architecture_context_used", "cost_budget"),
        ("definition", "harness", "dataset", "rubric", "context", "runner"),
    ),
    "epic": EvalProfile(
        "Epic Creator", "fullsend-ai/epic-creator", "eval/epic-decompose.yaml",
        "skills/epic-decompose/SKILL.md", "epic-decompose",
        {"decomposition_quality": (1, 5), "sme_input_fidelity": (1, 5)},
        ("budget_check", "artifact_contract", "dag_valid", "implementation_type_rules",
         "dispatcher_turn_discipline", "review_discipline", "component_vocabulary",
         "triage_expectation", "pipeline_protocol"),
        ("definition", "harness", "dataset", "runner"),
        ("triage_expectation", "sme_input_fidelity"),
    ),
}


STANDALONE = EvalProfile(
    "Standalone drafts", "", "standalone-text-v1", "", "standalone-drafts",
    {"task_completion": (0, 2)}, (), (),
)


def get_profile(key="strat"):
    if key == "standalone":
        return STANDALONE
    if not isinstance(key, str) or key not in PROFILES:
        raise ValueError("Unknown eval profile")
    return PROFILES[key]
