#!/usr/bin/env python3
"""
ASIC Architecture Team — Demo Task Runner
==========================================
Runs a 3-agent sequential pipeline:
  System Architect → Simulation Engineer → Verification Engineer

Task: 8-bit adder + signed multiplier (configurable via DESIGN_TASK).

Outputs written to: <repo_root>/demo_output/<design_name>/
  spec_v1.0.md     — Architecture Specification
  model.py         — Python simulation model
  test_suite.py    — pytest verification suite

Usage:
  cd <repo_root>
  python asic_team/run_demo.py

LLM Backend:
  Default: ollama/gemma4:latest  (local, no API key needed)
  Override via env: ASIC_LLM_MODEL=ollama/gemma4:31b
  Cloud fallback:   ASIC_LLM_MODEL=anthropic/claude-sonnet-4-6
"""

import os
import re
import textwrap
from pathlib import Path
from dotenv import load_dotenv
from crewai import Agent, Task, Crew, Process

load_dotenv()

# ── Paths ────────────────────────────────────────────────────────────────────
PROMPTS_DIR = Path(__file__).parent / "prompts"
REPO_ROOT   = Path(__file__).parent.parent

# ── Design task ──────────────────────────────────────────────────────────────
DESIGN_NAME = "adder_multiplier_8bit"

DESIGN_TASK = """\
Design a combined 8-bit arithmetic unit with two sub-modules:

SUB-MODULE 1 — 8-bit Ripple-Carry Adder
  - Inputs : A[7:0], B[7:0] (unsigned 8-bit integers)
  - Outputs: SUM[7:0], COUT (carry-out)
  - Operation: SUM = A + B (mod 256), COUT = carry from bit 7

SUB-MODULE 2 — 8-bit Signed Multiplier (2's complement)
  - Inputs : A[7:0], B[7:0] (signed 8-bit integers, range -128 to +127)
  - Outputs: PRODUCT[15:0] (signed 16-bit result, range -16384 to +16129)
  - Operation: PRODUCT = A × B (signed)
  - Implementation: array multiplier using partial products + Baugh-Wooley
    correction for signed multiplication

TOP-LEVEL
  - Both sub-modules share A[7:0] and B[7:0] inputs
  - A MODE input selects output: MODE=0 → adder result, MODE=1 → multiplier result
  - Single combinational pipeline stage (no registers required)
"""

# LiteLLM model string
# Local:  "ollama/gemma4:latest", "ollama/gemma4:31b"
# Cloud:  "anthropic/claude-sonnet-4-6", "google/gemini-2.5-pro"
MODEL_ID = os.getenv("ASIC_LLM_MODEL", "ollama/gemma4:latest")

OUTPUT_DIR = REPO_ROOT / "demo_output" / DESIGN_NAME
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── Helpers ───────────────────────────────────────────────────────────────────
def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text()


def strip_code_fence(text: str, lang: str = "") -> str:
    """Remove leading/trailing markdown code fences if present."""
    if text is None:
        return ""
    # Remove ```lang ... ``` or ``` ... ```
    pattern = rf"^```{lang}\s*\n?(.*?)\n?```\s*$"
    match = re.match(pattern, text.strip(), re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1)
    # Also strip any leading ``` line
    lines = text.splitlines()
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines)


def get_task_output(task) -> str:
    raw = getattr(task, "output", None)
    if raw is None:
        return ""
    return getattr(raw, "raw", None) or str(raw)


def make_agent(role_key: str, role_name: str, goal: str) -> Agent:
    return Agent(
        role=role_name,
        goal=goal,
        backstory=load_prompt(role_key),
        verbose=True,
        allow_delegation=False,
        llm=MODEL_ID,
        max_iter=8,
        max_retry_limit=3,
    )


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    print("=" * 70)
    print("ASIC Architecture Team — Demo Run")
    print(f"Design : {DESIGN_NAME}")
    print(f"LLM    : {MODEL_ID}")
    print(f"Output : {OUTPUT_DIR}")
    print("=" * 70)
    print()

    # ── Agents ────────────────────────────────────────────────────────────────
    architect = make_agent(
        "system_architect",
        "ASIC System Architect",
        "Produce a complete Architecture Specification from the design task.",
    )

    sim_engineer = make_agent(
        "simulation_engineer",
        "ASIC Software Simulation Engineer",
        "Implement a correct, runnable Python simulation model.",
    )

    verif_engineer = make_agent(
        "verification_engineer",
        "Software Simulation Verification Engineer",
        "Produce a complete pytest test suite that verifies the simulation model.",
    )

    # ── Tasks ─────────────────────────────────────────────────────────────────
    spec_task = Task(
        description=textwrap.dedent(f"""\
            You are operating in MODE C (Human-in-the-loop).

            Write a complete Architecture Specification for the following design.
            Follow your specification output format exactly (Sections 1–9).
            Tag every verifiable requirement with [REQ-XX: <summary>].
            Label every assumption with [ASSUMPTION: <content>].
            List any open questions in Section 8.

            Design Task:
            {DESIGN_TASK}
        """),
        expected_output=(
            "A complete Architecture Specification in Markdown, "
            "Sections 1–9 with [REQ-XX] tags on all numbered requirements."
        ),
        agent=architect,
        output_file=str(OUTPUT_DIR / "spec_v1.0.md"),
    )

    sim_task = Task(
        description=textwrap.dedent("""\
            You are operating in MODE C (Human-in-the-loop).

            The System Architect's spec is available in context.
            Implement a Python simulation model for the 8-bit adder and
            signed multiplier described in the spec.

            CRITICAL — output ONLY valid Python source code. No markdown fences,
            no prose, no explanation outside of Python comments.

            Requirements:
            1. Class ArithmeticUnit with __init__(self, config: dict)
               config keys: n_bits (default 8)

            2. All 5 mandatory methods:
               simulate(inputs: dict) -> dict
                 inputs:  {"A": int, "B": int, "MODE": int}
                 outputs: {"SUM": int, "COUT": int, "PRODUCT": int, "OUT": int}

               get_cycle_count(inputs: dict) -> int
                 return 1 (combinational)

               get_resource_utilization() -> dict
                 return {"registers": 0, "sram_bits": 0, "fifo_depth": 0,
                         "compute_units": 2, "memory_ports": 0}

               get_event_trace(inputs: dict) -> list
                 return [{"cycle": 0, "stage": "adder"|"multiplier",
                          "event": "compute", "data": {...}}]

               get_config() -> dict
                 return the config dict

            3. Signed multiplication must use Python's native integer arithmetic
               with correct 2's complement sign handling (not numpy).

            4. Every method and non-trivial line must carry a [Spec X.Y] comment.

            5. End the file with:
               if __name__ == "__main__":
                   m = ArithmeticUnit({"n_bits": 8})
                   r = m.simulate({"A": 3, "B": 4, "MODE": 1})
                   assert r["PRODUCT"] == 12, f"Expected 12, got {r['PRODUCT']}"
                   r2 = m.simulate({"A": -3, "B": 4, "MODE": 1})
                   assert r2["PRODUCT"] == -12, f"Expected -12, got {r2['PRODUCT']}"
                   print("Smoke test PASSED")
        """),
        expected_output=(
            "Pure Python source code for ArithmeticUnit class with all 5 interface "
            "methods, inline Spec comments, and a smoke-test main block. "
            "NO markdown fences or prose — only Python."
        ),
        agent=sim_engineer,
        context=[spec_task],
        output_file=str(OUTPUT_DIR / "model.py"),
    )

    verif_task = Task(
        description=textwrap.dedent("""\
            You are operating in MODE C (Human-in-the-loop).

            The spec and simulation model are in context.
            Produce a complete pytest test suite for the ArithmeticUnit model.

            CRITICAL — output ONLY valid Python source code. No markdown fences.

            Requirements:
            1. Import: from model import ArithmeticUnit

            2. Fixture: @pytest.fixture def unit(): return ArithmeticUnit({"n_bits": 8})

            3. Five test classes (one per coverage dimension):
               TestFunctional   — correct outputs for representative inputs
               TestStructural   — adder path, multiplier path, mode switch
               TestCornerCase   — overflow adder (255+1), max/min signed multiply
                                  (-128×-128, -128×127, 127×127, 0×N, N×0)
               TestPerformance  — get_cycle_count returns 1 for all inputs
               TestInterface    — get_config, get_resource_utilization,
                                  get_event_trace returns expected keys

            4. Each test function docstring: "VC-ID: VC-XX | [PLAN: UNAPPROVED]"

            5. On assertion failure, print get_event_trace() output.

            6. Parametrize signed multiply cases with @pytest.mark.parametrize.

            Tag the file header: # [PLAN: UNAPPROVED]
        """),
        expected_output=(
            "Pure Python pytest source with 5 test classes covering all dimensions. "
            "NO markdown fences — only Python."
        ),
        agent=verif_engineer,
        context=[spec_task, sim_task],
        output_file=str(OUTPUT_DIR / "test_suite.py"),
    )

    # ── Crew ──────────────────────────────────────────────────────────────────
    crew = Crew(
        agents=[architect, sim_engineer, verif_engineer],
        tasks=[spec_task, sim_task, verif_task],
        process=Process.sequential,
        verbose=True,
    )

    crew.kickoff()

    # ── Write outputs (fallback if crewAI didn't write output_file) ───────────
    file_map = {
        "spec_v1.0.md": (spec_task, None),      # markdown, no fence strip
        "model.py":     (sim_task,  "python"),   # strip python fence
        "test_suite.py":(verif_task,"python"),   # strip python fence
    }

    for filename, (task, lang) in file_map.items():
        path = OUTPUT_DIR / filename
        if not path.exists() or path.stat().st_size == 0:
            content = get_task_output(task)
            if lang:
                content = strip_code_fence(content, lang)
            if content:
                path.write_text(content.strip() + "\n", encoding="utf-8")

    # ── Summary ───────────────────────────────────────────────────────────────
    print()
    print("=" * 70)
    print(f"Demo run complete — {DESIGN_NAME}")
    print()
    files_ok = True
    for filename in file_map:
        path = OUTPUT_DIR / filename
        if path.exists() and path.stat().st_size > 0:
            print(f"  ✓ {filename:<25} {path.stat().st_size:>6} bytes")
        else:
            print(f"  ✗ {filename:<25}  MISSING or empty")
            files_ok = False

    if files_ok:
        print()
        print("All outputs written. Running smoke test...")
        print()
        _run_smoke_test()
    print("=" * 70)


def _run_smoke_test():
    """Run model.py smoke test and pytest on test_suite.py."""
    import subprocess
    venv_python = REPO_ROOT / "venv" / "bin" / "python"
    python = str(venv_python) if venv_python.exists() else "python3"

    # 1. Smoke test
    r = subprocess.run(
        [python, str(OUTPUT_DIR / "model.py")],
        capture_output=True, text=True, cwd=str(OUTPUT_DIR)
    )
    if r.returncode == 0:
        print(f"  Smoke test : PASSED")
        if r.stdout.strip():
            print(f"    {r.stdout.strip()}")
    else:
        print(f"  Smoke test : FAILED")
        print(f"    stdout: {r.stdout.strip()}")
        print(f"    stderr: {r.stderr.strip()[:500]}")

    # 2. pytest
    r2 = subprocess.run(
        [python, "-m", "pytest", str(OUTPUT_DIR / "test_suite.py"), "-v", "--tb=short"],
        capture_output=True, text=True, cwd=str(OUTPUT_DIR)
    )
    lines = (r2.stdout + r2.stderr).splitlines()
    # Print summary lines
    for line in lines:
        if any(x in line for x in ["PASSED", "FAILED", "ERROR", "passed", "failed",
                                    "error", "warning", "short test", "===", "---"]):
            print(f"  {line}")


if __name__ == "__main__":
    main()
