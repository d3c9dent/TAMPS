"""Strict YAML settings. Fixed invariants cannot be disabled by configuration."""
from __future__ import annotations

import math
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml

def template() -> str:
    return files("tamps").joinpath("data/tamps.yaml").read_text(encoding="utf-8")


def _merge(base: dict, supplied: dict, path: str = "") -> None:
    for key, value in supplied.items():
        name = f"{path}{key}"
        if key not in base:
            raise ValueError(f"Unknown setting {name}")
        if isinstance(base[key], dict):
            if not isinstance(value, dict):
                raise ValueError(f"Expected a mapping at {name}")
            _merge(base[key], value, name + ".")
        else:
            base[key] = value


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = yaml.safe_load(template())
    if path is not None:
        try:
            custom = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML in {path.name}: {exc}") from exc
        if not isinstance(custom, dict):
            raise ValueError("Configuration must be a YAML mapping")
        review = custom.get("verification", {})
        if isinstance(review, dict):
            count = review.get("independent_reviewers", 2)
            if type(count) is not int or not 2 <= count <= 32:
                raise ValueError("verification.independent_reviewers must be between 2 and 32")
            for index in range(3, count + 1):
                cfg["models"][f"REVIEW_{index}"] = cfg["models"]["REVIEW_2"].copy()
        _merge(cfg, custom)
    fixed = yaml.safe_load(template())
    variable = {
        "research.question", "research.context_policy", "research.allowed_reasoning",
        "verification.independent_reviewers", "tools.allowed_adapters", "project.name", "literature.policy", "verification.auto_repair", "convergence.stagnation_cycles",
        "convergence.max_cycles", "resources.max_runtime", "resources.max_tokens", "resources.max_cost",
        "runtime.codex_executable", "runtime.agent_timeout_seconds", "runtime.retries",
        "runtime.input_usd_per_million", "runtime.output_usd_per_million",
        "mathematics.symbolic_computation", "mathematics.numerical_experiments",
        "mathematics.counterexample_search",
    }
    for section, values in fixed.items():
        if section == "models":
            continue
        for key, default in values.items():
            value = cfg[section][key]
            if isinstance(default, bool) and type(value) is not bool:
                raise ValueError(f"{section}.{key} must be boolean")
            if f"{section}.{key}" not in variable and (type(value) is not type(default) or value != default):
                raise ValueError(f"{section}.{key} must equal {default!r}")
    if cfg["literature"]["policy"] not in ("auto", "always", "never"):
        raise ValueError("literature.policy must be auto, always or never")
    research = cfg["research"]
    if not isinstance(research["question"], str) or len(research["question"]) > 4000:
        raise ValueError("research.question must be text of up to 4000 characters")
    if research["context_policy"] not in ("dependency_aware", "complete"):
        raise ValueError("research.context_policy must be dependency_aware or complete")
    efforts = research["allowed_reasoning"]
    if not isinstance(efforts, list) or any(r not in ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")
                                            for r in efforts) or len(efforts) != len(set(efforts)):
        raise ValueError("Invalid research.allowed_reasoning")
    adapters = cfg["tools"]["allowed_adapters"]
    if not isinstance(adapters, list) or any(
        name not in ("python", "sympy", "sage", "mathematica", "lean") for name in adapters
    ):
        raise ValueError("Invalid tools.allowed_adapters")
    for role, settings in cfg["models"].items():
        model = settings["model"]
        if model is not None and (not isinstance(model, str) or not model.strip() or model.startswith("-")):
            raise ValueError(f"Invalid model for {role}")
        if settings["reasoning"] not in (None, "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"):
            raise ValueError(f"Invalid reasoning setting for {role}")
    for section, key in [("runtime", "codex_executable"), ("project", "name")]:
        if not isinstance(cfg[section][key], str) or not cfg[section][key].strip():
            raise ValueError(f"{section}.{key} must be a nonempty string")
    fields = [
        ("convergence", "stagnation_cycles", 2, True, False), ("runtime", "retries", 0, True, False),
        ("convergence", "max_cycles", 1, True, True), ("resources", "max_tokens", 1, True, True),
        ("resources", "max_cost", 0, False, True), ("resources", "max_runtime", 0, False, True),
        ("runtime", "input_usd_per_million", 0, False, True),
        ("runtime", "output_usd_per_million", 0, False, True),
        ("runtime", "agent_timeout_seconds", 1, False, False),
    ]
    for section, key, low, integer, nullable in fields:
        value = cfg[section][key]
        if nullable and value is None:
            continue
        types = (int,) if integer else (int, float)
        if type(value) not in types or not math.isfinite(value) or value < low:
            raise ValueError(f"Invalid {section}.{key}")
    if cfg["resources"]["max_cost"] is not None and any(
        cfg["runtime"][key] is None for key in ("input_usd_per_million", "output_usd_per_million")
    ):
        raise ValueError("A cost budget requires both per-million token rates")
    return cfg
