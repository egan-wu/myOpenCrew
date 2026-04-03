#!/usr/bin/env python3
"""
ASIC Architecture Team — Demo Task Runner
==========================================
Runs a 3-agent sequential pipeline:
  System Architect → Simulation Engineer → Verification Engineer

Task: parameterizable N-bit synchronous up-counter (default N=8).

Outputs written to: <repo_root>/demo_output/
  spec_v1.0.md     — Architecture Specification
  counter_model.py — Python simulation model
  test_counter.py  — pytest verification suite

Usage:
  cd <repo_root>
  python asic_team/run_demo.py

LLM Backend:
  Default: ollama/llama3.1  (local, no API key needed)
  Override via env: ASIC_LLM_MODEL=ollama/mistral
  Cloud fallback:   ASIC_LLM_MODEL=anthropic/claude-sonnet-4-6
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from crewai import Agent, Task, Crew, Process

load_dotenv()

# ── Paths ────────────────────────────────────────────────────────────────────
PROMPTS_DIR = Path(__file__).parent / "prompts"
OUTPUT_DIR  = Path(__file__).parent.parent / "demo_output"
OUTPUT_DIR.mkdir(exist_ok=True)

# ── Design task handed to the team ───────────────────────────────────────────
DESIGN_TASK = """\
Design a parameterizable N-bit synchronous up-counter (default N=8) with:
  - Synchronous active-high reset: count → 0 on the rising clock edge when rst=1
  - Count-enable (CE): increments only when CE=1; holds value when CE=0
  - Overflow flag (OVF): asserts for exactly 1 cycle when the counter wraps
    from its maximum value back to 0
  - Single clock domain; no asynchronous paths
"""

# LiteLLM model string — override with ASIC_LLM_MODEL env var
# Local:  "ollama/llama3.1", "ollama/mistral", "ollama/llama3.2"
# Cloud:  "anthropic/claude-sonnet-4-6", "google/gemini-2.5-pro"
MODEL_ID = os.getenv("ASIC_LLM_MODEL", "ollama/llama3.1")


# ── Helpers ───────────────────────────────────────────────────────────────────
def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text()


def make_agent(role_key: str, role_name: str, goal: str) -> Agent:
    return Agent(
        role=role_name,
        goal=goal,
        backstory=load_prompt(role_key),
        verbose=True,
        allow_delegation=False,
        llm=MODEL_ID,
        max_iter=5,          # prevent infinite loops on local models
        max_retry_limit=2,
    )


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    print("=" * 70)
    print("ASIC Architecture Team — Demo Run")
    print()
    print("Design Task:")
    for line in DESIGN_TASK.strip().splitlines():
        print(f"  {line}")
    print()
    print(f"Agents : System Architect → Simulation Engineer → Verification Engineer")
    print(f"LLM    : {MODEL_ID}")
    print(f"Mode   : Sequential (MODE C equivalent — each agent sees prior output)")
    print(f"Output : {OUTPUT_DIR}")
    print("=" * 70)

    # ── Agents ────────────────────────────────────────────────────────────────
    architect = make_agent(
        "system_architect",
        "ASIC System Architect",
        "Produce a complete Architecture Specification from the design task.",
    )

    sim_engineer = make_agent(
        "simulation_engineer",
        "ASIC Software Simulation Engineer",
        "Implement a Python simulation model that faithfully represents the architecture.",
    )

    verif_engineer = make_agent(
        "verification_engineer",
        "Software Simulation Verification Engineer",
        "Produce a Verification Plan and pytest test suite for the simulation model.",
    )

    # ── Tasks ─────────────────────────────────────────────────────────────────
    spec_task = Task(
        description=f"""\
You are operating in MODE C (Human-in-the-loop).

Write a complete Architecture Specification for the following design.
Follow your specification output format exactly (Sections 1–9).
Tag every verifiable requirement with [REQ-XX: <summary>].
Label every assumption with [ASSUMPTION: <content>].
List any open questions in Section 8.

Design Task:
{DESIGN_TASK}
""",
        expected_output=(
            "A complete Architecture Specification in Markdown, Sections 1–9, "
            "with [REQ-XX] tags on all numbered requirements."
        ),
        agent=architect,
        output_file=str(OUTPUT_DIR / "spec_v1.0.md"),
    )

    sim_task = Task(
        description="""\
You are operating in MODE C (Human-in-the-loop).

The System Architect has produced an Architecture Specification (see context).
Implement a Python simulation model for the N-bit up-counter described in the spec.

Your deliverables (all in one response):

1. Python source — counter_model.py
   - All 5 mandatory interface methods:
       simulate(inputs) -> outputs
       get_cycle_count(inputs) -> int
       get_resource_utilization() -> dict
       get_event_trace(inputs) -> list[dict]
       get_config() -> dict
   - Single config dict parameter (n_bits, etc.); nothing hardcoded
   - Inline [Spec X.Y] comments referencing the specification
   - numpy for any data-parallel operations

2. Divergence Log
   | Spec Section | Spec Intent | Model Behavior | Justification |
   If no divergences, state: "No divergences from spec."

3. Validation smoke test (a short standalone assert script)
""",
        expected_output=(
            "counter_model.py source with all 5 interface methods, "
            "a Divergence Log table, and a smoke test script."
        ),
        agent=sim_engineer,
        context=[spec_task],
        output_file=str(OUTPUT_DIR / "counter_model.py"),
    )

    verif_task = Task(
        description="""\
You are operating in MODE C (Human-in-the-loop).

The System Architect's spec and the Simulation Engineer's model are in context.
Produce a Verification Plan and a complete pytest test suite.

Your deliverables (all in one response):

1. Verification Plan
   - Coverage Matrix table (VC-ID, Dimension, Scenario, Priority P0/P1/P2, Status)
   - Cover all 5 dimensions: Functional, Structural, Corner Case, Performance, Interface
   - Reference Model Strategy section
   - Known Exclusions section

2. pytest test suite — test_counter.py
   - Organised by coverage dimension (one class per dimension)
   - Each test function docstring carries its VC-ID
   - Fixtures instantiate the model with default config
   - Parametrized tests where multiple inputs share the same logic
   - Descriptive assert messages
   - get_event_trace() logged on every failure

Tag all outputs [PLAN: UNAPPROVED] (no human has reviewed the plan yet).
""",
        expected_output=(
            "A Verification Plan with Coverage Matrix table, "
            "followed by test_counter.py pytest source code. "
            "All outputs tagged [PLAN: UNAPPROVED]."
        ),
        agent=verif_engineer,
        context=[spec_task, sim_task],
        output_file=str(OUTPUT_DIR / "test_counter.py"),
    )

    # ── Crew ──────────────────────────────────────────────────────────────────
    crew = Crew(
        agents=[architect, sim_engineer, verif_engineer],
        tasks=[spec_task, sim_task, verif_task],
        process=Process.sequential,
        verbose=True,
    )

    result = crew.kickoff()

    # crewAI v1.x: output_file is written by the framework, but
    # as a fallback we also capture task outputs and write them manually.
    outputs = [
        ("spec_v1.0.md",     spec_task),
        ("counter_model.py", sim_task),
        ("test_counter.py",  verif_task),
    ]
    for filename, task in outputs:
        path = OUTPUT_DIR / filename
        if not path.exists() or path.stat().st_size == 0:
            # Manually write the task output if crewAI didn't
            raw = getattr(task, "output", None)
            content = None
            if raw is not None:
                content = getattr(raw, "raw", None) or str(raw)
            if content:
                path.write_text(content, encoding="utf-8")

    print()
    print("=" * 70)
    print("Demo run complete. Output files:")
    for f in sorted(OUTPUT_DIR.iterdir()):
        size = f.stat().st_size
        print(f"  {f.name:<25} {size:>6} bytes")
    print("=" * 70)


if __name__ == "__main__":
    main()
