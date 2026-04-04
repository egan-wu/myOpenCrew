#!/usr/bin/env python3
"""
ASIC Architecture Team — Demo Task Runner (v3: Harness-Driven Execution Loop)
==============================================================================
The execution loop is driven by Python harness code, NOT by LLM tool calls.
This avoids the ReAct format dependency that smaller local models can't follow.

Pipeline:
  1. Architect      → generates spec text
  2. SimEngineer    → generates model.py code
     HARNESS        → extracts Python, writes file, runs smoke test + interface check
     If FAIL        → creates fix task with error, SimEngineer retries (up to 3x)
  3. VerifEngineer  → reads REAL model.py, generates test_suite.py
     HARNESS        → writes file, runs pytest
     If FAIL        → creates fix task with errors, VerifEngineer retries (up to 3x)

Usage:
  python asic_team/run_demo.py
  ASIC_LLM_MODEL=ollama/gemma4:31b python asic_team/run_demo.py
"""

import os
import re
import subprocess
import textwrap
from pathlib import Path
from dotenv import load_dotenv
from crewai import Agent, Task, Crew, Process

load_dotenv()

# ── Paths ────────────────────────────────────────────────────────────────────
PROMPTS_DIR = Path(__file__).parent / "prompts"
REPO_ROOT   = Path(__file__).parent.parent

DESIGN_NAME = "adder_multiplier_8bit"

DESIGN_TASK = """\
Design a combined 8-bit arithmetic unit with two sub-modules:

SUB-MODULE 1 — 8-bit Ripple-Carry Adder
  - Inputs : A[7:0], B[7:0] (unsigned 8-bit integers)
  - Outputs: SUM[7:0], COUT (carry-out)
  - Operation: SUM = A + B (mod 256), COUT = carry from bit 7

SUB-MODULE 2 — 8-bit Signed Multiplier (2's complement)
  - Inputs : A[7:0], B[7:0] (signed 8-bit integers, range -128 to +127)
  - Outputs: PRODUCT[15:0] (signed 16-bit result)
  - Operation: PRODUCT = A × B (signed, 2's complement)

TOP-LEVEL
  - Both sub-modules share A[7:0] and B[7:0] inputs
  - A MODE input selects output: MODE=0 → adder result, MODE=1 → multiplier result
  - Single combinational pipeline stage (no registers required)
"""

MODEL_ID   = os.getenv("ASIC_LLM_MODEL", "ollama/gemma4:latest")
OUTPUT_DIR = REPO_ROOT / "demo_output" / DESIGN_NAME
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

VENV_PYTHON = REPO_ROOT / "venv" / "bin" / "python"
PYTHON_BIN  = str(VENV_PYTHON) if VENV_PYTHON.exists() else "python3"

MAX_FIX_ATTEMPTS = 3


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
        max_iter=5,
        max_retry_limit=2,
    )


def get_task_output(task) -> str:
    """Extract raw text output from a completed crewAI task."""
    raw = getattr(task, "output", None)
    if raw is None:
        return ""
    return getattr(raw, "raw", None) or str(raw)


def extract_python(text: str) -> str:
    """Extract Python code from LLM output.

    Handles three cases:
      1. Code inside ```python ... ``` fences (picks the longest block)
      2. Code inside ``` ... ``` fences
      3. Raw text that starts with typical Python tokens
    """
    # Try fenced python blocks first
    blocks = re.findall(r"```python\s*\n(.*?)```", text, re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()

    # Try generic fenced blocks
    blocks = re.findall(r"```\s*\n(.*?)```", text, re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()

    # Fallback: if it starts with Python-like content, use as-is
    stripped = text.strip()
    if any(stripped.startswith(tok) for tok in [
        "class ", "def ", "import ", "from ", "#", '"""', "'''"
    ]):
        return stripped

    # Last resort: find the first line that looks like Python and take everything after
    lines = stripped.splitlines()
    for i, line in enumerate(lines):
        if any(line.strip().startswith(tok) for tok in [
            "class ", "def ", "import ", "from ", "#"
        ]):
            return "\n".join(lines[i:]).strip()

    return stripped


def run_file(filename: str) -> tuple[bool, str]:
    """Execute a Python file in OUTPUT_DIR. Returns (success, output)."""
    path = OUTPUT_DIR / filename
    if not path.exists():
        return False, f"{filename} does not exist"
    try:
        r = subprocess.run(
            [PYTHON_BIN, str(path)],
            capture_output=True, text=True,
            cwd=str(OUTPUT_DIR), timeout=30,
        )
        output = ""
        if r.stdout.strip():
            output += r.stdout.strip() + "\n"
        if r.stderr.strip():
            output += r.stderr.strip() + "\n"
        return r.returncode == 0, output.strip()
    except subprocess.TimeoutExpired:
        return False, "Timed out after 30s"


def validate_interface() -> tuple[bool, str]:
    """Import model.py and check ArithmeticUnit has all 5 methods + correct output."""
    import sys
    import importlib

    sys_path_orig = sys.path.copy()
    try:
        if "model" in sys.modules:
            del sys.modules["model"]
        sys.path.insert(0, str(OUTPUT_DIR))
        mod = importlib.import_module("model")
    except Exception as e:
        sys.path = sys_path_orig
        return False, f"Import error: {e}"

    errors = []
    cls = getattr(mod, "ArithmeticUnit", None)
    if cls is None:
        sys.path = sys_path_orig
        return False, "Class 'ArithmeticUnit' not found."

    for method in ["simulate", "get_cycle_count", "get_resource_utilization",
                    "get_event_trace", "get_config"]:
        if not callable(getattr(cls, method, None)):
            errors.append(f"Missing method: {method}")

    if not errors:
        try:
            inst = cls({"n_bits": 8})
            r = inst.simulate({"A": 3, "B": 4, "MODE": 0})
            for key in ["SUM", "COUT", "PRODUCT", "OUT"]:
                if key not in r:
                    errors.append(f"simulate() missing key '{key}' in output. Got: {list(r.keys())}")
        except Exception as e:
            errors.append(f"simulate() raised: {e}")

        try:
            inst = cls({"n_bits": 8})
            r = inst.simulate({"A": -3, "B": 4, "MODE": 1})
            if r.get("PRODUCT") != -12:
                errors.append(f"Signed multiply: expected PRODUCT=-12, got {r.get('PRODUCT')}")
        except Exception as e:
            errors.append(f"Signed multiply raised: {e}")

    sys.path = sys_path_orig
    if errors:
        return False, "\n".join(errors)
    return True, "All 5 methods present. simulate() output keys correct. Signed multiply OK."


def run_pytest(filename: str = "test_suite.py") -> tuple[bool, str]:
    """Run pytest on a file. Returns (all_passed, output_summary)."""
    path = OUTPUT_DIR / filename
    if not path.exists():
        return False, f"{filename} does not exist"
    r = subprocess.run(
        [PYTHON_BIN, "-m", "pytest", str(path), "-v", "--tb=short"],
        capture_output=True, text=True,
        cwd=str(OUTPUT_DIR), timeout=60,
    )
    output = (r.stdout + r.stderr).strip()
    if len(output) > 3000:
        output = output[:1500] + "\n...[truncated]...\n" + output[-1500:]
    return r.returncode == 0, output


def run_single_task(agent: Agent, description: str, expected_output: str,
                    context_tasks=None) -> Task:
    """Run a single crewAI task and return it with its output populated."""
    task = Task(
        description=description,
        expected_output=expected_output,
        agent=agent,
        context=context_tasks or [],
    )
    crew = Crew(
        agents=[agent],
        tasks=[task],
        process=Process.sequential,
        verbose=True,
    )
    crew.kickoff()
    return task


# ── Main Pipeline ─────────────────────────────────────────────────────────────
def main():
    print("=" * 70)
    print("ASIC Architecture Team — Demo (v3: Harness-Driven Loop)")
    print(f"Design : {DESIGN_NAME}")
    print(f"LLM    : {MODEL_ID}")
    print(f"Output : {OUTPUT_DIR}")
    print("=" * 70)
    print()

    # ── Phase 1: Architecture Specification ───────────────────────────────────
    print("─── PHASE 1: Architecture Specification ───")
    architect = make_agent(
        "system_architect",
        "ASIC System Architect",
        "Produce a complete Architecture Specification.",
    )

    spec_task = run_single_task(
        architect,
        description=textwrap.dedent(f"""\
            You are operating in MODE C.

            Write a complete Architecture Specification for the following design.
            Follow your specification output format exactly (Sections 1–9).
            Tag every verifiable requirement with [REQ-XX: <summary>].
            Label every assumption with [ASSUMPTION: <content>].

            Design Task:
            {DESIGN_TASK}
        """),
        expected_output=(
            "A complete Architecture Specification in Markdown, "
            "Sections 1–9 with [REQ-XX] tags."
        ),
    )

    spec_text = get_task_output(spec_task)
    spec_path = OUTPUT_DIR / "spec_v1.0.md"
    spec_path.write_text(spec_text.strip() + "\n", encoding="utf-8")
    print(f"\n  ✓ spec_v1.0.md written ({spec_path.stat().st_size} bytes)")

    # ── Phase 2: Simulation Model (with harness-driven retry loop) ────────────
    print("\n─── PHASE 2: Simulation Model ───")
    sim_engineer = make_agent(
        "simulation_engineer",
        "ASIC Software Simulation Engineer",
        "Write a correct, runnable Python simulation model.",
    )

    model_prompt = textwrap.dedent(f"""\
        You are operating in MODE C.

        The Architecture Specification is provided below. Implement a Python
        simulation model for the 8-bit adder and signed multiplier.

        OUTPUT ONLY PYTHON CODE. No explanation, no markdown formatting.
        Start your response with "class ArithmeticUnit:" or "import".

        The code MUST have:

        class ArithmeticUnit:
            def __init__(self, config: dict):
                # config["n_bits"], default 8
                # Store n_bits and compute mask = (1 << n_bits) - 1

            def simulate(self, inputs: dict) -> dict:
                # inputs: {{"A": int, "B": int, "MODE": int}}
                # MODE 0 → adder, MODE 1 → multiplier
                #
                # Adder (unsigned): SUM = (A + B) & mask, COUT = 1 if (A+B) > mask
                # Multiplier (signed):
                #   Convert A,B to signed: if val >= 2^(n-1), val -= 2^n
                #   PRODUCT = signed_A * signed_B
                #
                # OUT = SUM if MODE==0, else lower n_bits of PRODUCT
                # Always return {{"SUM": int, "COUT": int, "PRODUCT": int, "OUT": int}}

            def get_cycle_count(self, inputs: dict) -> int:
                return 1  # combinational

            def get_resource_utilization(self) -> dict:
                return {{"registers": 0, "sram_bits": 0, "fifo_depth": 0,
                        "compute_units": 2, "memory_ports": 0}}

            def get_event_trace(self, inputs: dict) -> list:
                # Run simulate, return [{{"cycle": 0, "stage": "adder"/"multiplier",
                #                        "event": "compute", "data": result}}]

            def get_config(self) -> dict:
                return self.config

        if __name__ == "__main__":
            m = ArithmeticUnit({{"n_bits": 8}})
            r = m.simulate({{"A": 3, "B": 4, "MODE": 1}})
            assert r["PRODUCT"] == 12, f"got {{r['PRODUCT']}}"
            r2 = m.simulate({{"A": -3, "B": 4, "MODE": 1}})
            assert r2["PRODUCT"] == -12, f"got {{r2['PRODUCT']}}"
            r3 = m.simulate({{"A": 200, "B": 100, "MODE": 0}})
            assert r3["SUM"] == 44 and r3["COUT"] == 1, f"got {{r3}}"
            r4 = m.simulate({{"A": 255, "B": 1, "MODE": 0}})
            assert r4["SUM"] == 0 and r4["COUT"] == 1, f"got {{r4}}"
            print("Smoke test PASSED")

        ARCHITECTURE SPEC:
        {spec_text[:3000]}
    """)

    model_ok = False
    last_error = ""

    for attempt in range(1, MAX_FIX_ATTEMPTS + 1):
        print(f"\n  [Attempt {attempt}/{MAX_FIX_ATTEMPTS}]")

        if attempt == 1:
            prompt = model_prompt
        else:
            prompt = textwrap.dedent(f"""\
                Your previous model.py had errors. Fix them.

                ERROR OUTPUT:
                {last_error}

                Rewrite the COMPLETE model.py from scratch. Output ONLY Python code.
                Start with "class ArithmeticUnit:" or "import".
                Keep the exact same interface:
                  __init__(self, config: dict)
                  simulate(self, inputs: dict) -> dict returning {{"SUM","COUT","PRODUCT","OUT"}}
                  get_cycle_count(self, inputs: dict) -> int
                  get_resource_utilization(self) -> dict
                  get_event_trace(self, inputs: dict) -> list
                  get_config(self) -> dict

                Include the smoke test at the bottom.
            """)

        sim_task = run_single_task(
            sim_engineer,
            description=prompt,
            expected_output="Pure Python source code for ArithmeticUnit. No prose.",
            context_tasks=[spec_task] if attempt == 1 else [],
        )

        raw_output = get_task_output(sim_task)
        code = extract_python(raw_output)
        model_path = OUTPUT_DIR / "model.py"
        model_path.write_text(code + "\n", encoding="utf-8")
        print(f"    Wrote model.py ({model_path.stat().st_size} bytes)")

        # Run smoke test
        ok, output = run_file("model.py")
        if not ok:
            print(f"    ✗ Smoke test FAILED")
            last_error = f"Smoke test failed:\n{output}"
            print(f"      {output[:300]}")
            continue

        print(f"    ✓ Smoke test PASSED")

        # Validate interface
        ok, output = validate_interface()
        if not ok:
            print(f"    ✗ Interface validation FAILED")
            last_error = f"Interface validation failed:\n{output}"
            print(f"      {output[:300]}")
            continue

        print(f"    ✓ Interface validation PASSED")
        model_ok = True
        break

    if not model_ok:
        print(f"\n  ✗ model.py failed after {MAX_FIX_ATTEMPTS} attempts. Continuing anyway.")

    # ── Phase 3: Verification (with harness-driven retry loop) ────────────────
    print("\n─── PHASE 3: Verification Suite ───")
    verif_engineer = make_agent(
        "verification_engineer",
        "Software Simulation Verification Engineer",
        "Write a pytest suite that tests the real model.py.",
    )

    # Read the ACTUAL model.py so the verif engineer sees the real interface
    model_source = (OUTPUT_DIR / "model.py").read_text(encoding="utf-8")

    verif_prompt = textwrap.dedent(f"""\
        You are operating in MODE C.

        Below is the ACTUAL model.py source code. Write a pytest test suite for it.

        OUTPUT ONLY PYTHON CODE. No explanation, no markdown.
        Start with "import pytest" or "from model import".

        The test file must:
        1. from model import ArithmeticUnit
        2. @pytest.fixture: def unit(): return ArithmeticUnit({{"n_bits": 8}})
        3. Five test classes:

           class TestFunctional:
               def test_add_basic(self, unit):
                   r = unit.simulate({{"A": 3, "B": 4, "MODE": 0}})
                   assert r["SUM"] == 7
                   assert r["COUT"] == 0

               def test_add_with_carry(self, unit):
                   r = unit.simulate({{"A": 200, "B": 100, "MODE": 0}})
                   assert r["SUM"] == 44
                   assert r["COUT"] == 1

               def test_multiply_unsigned(self, unit):
                   r = unit.simulate({{"A": 3, "B": 4, "MODE": 1}})
                   assert r["PRODUCT"] == 12

           class TestCornerCase:
               def test_overflow_255_plus_1(self, unit):
                   r = unit.simulate({{"A": 255, "B": 1, "MODE": 0}})
                   assert r["SUM"] == 0
                   assert r["COUT"] == 1

               @pytest.mark.parametrize("a,b,expected", [
                   (-128, -128, 16384),
                   (-128, 127, -16256),
                   (127, 127, 16129),
                   (0, 100, 0),
                   (-1, -1, 1),
               ])
               def test_signed_multiply(self, unit, a, b, expected):
                   r = unit.simulate({{"A": a, "B": b, "MODE": 1}})
                   assert r["PRODUCT"] == expected

           class TestStructural:
               def test_mode0_selects_adder(self, unit):
                   r = unit.simulate({{"A": 5, "B": 3, "MODE": 0}})
                   assert r["OUT"] == r["SUM"]

               def test_mode1_selects_multiplier(self, unit):
                   r = unit.simulate({{"A": 5, "B": 3, "MODE": 1}})
                   assert r["OUT"] == r["PRODUCT"] & 0xFF  # lower 8 bits

           class TestPerformance:
               def test_cycle_count_is_one(self, unit):
                   assert unit.get_cycle_count({{"A": 1, "B": 1, "MODE": 0}}) == 1

           class TestInterface:
               def test_get_config(self, unit):
                   cfg = unit.get_config()
                   assert "n_bits" in cfg
                   assert cfg["n_bits"] == 8

               def test_get_resource_utilization(self, unit):
                   res = unit.get_resource_utilization()
                   assert "registers" in res
                   assert "compute_units" in res

               def test_get_event_trace(self, unit):
                   trace = unit.get_event_trace({{"A": 1, "B": 2, "MODE": 0}})
                   assert isinstance(trace, list)
                   assert len(trace) > 0

        HERE IS THE ACTUAL model.py SOURCE CODE:
        ```python
        {model_source}
        ```
    """)

    test_ok = False
    last_error = ""

    for attempt in range(1, MAX_FIX_ATTEMPTS + 1):
        print(f"\n  [Attempt {attempt}/{MAX_FIX_ATTEMPTS}]")

        if attempt == 1:
            prompt = verif_prompt
        else:
            prompt = textwrap.dedent(f"""\
                The test suite had failures. Fix them. Here are the errors:

                {last_error}

                And here is the model.py source for reference:
                ```python
                {model_source}
                ```

                Rewrite the COMPLETE test_suite.py. Output ONLY Python code.
                Start with "import pytest" or "from model import".
                Keep the same test structure (5 classes).
                Fix the assertions to match the actual model behavior.
            """)

        verif_task = run_single_task(
            verif_engineer,
            description=prompt,
            expected_output="Pure Python pytest source. No prose.",
        )

        raw_output = get_task_output(verif_task)
        code = extract_python(raw_output)
        test_path = OUTPUT_DIR / "test_suite.py"
        test_path.write_text(code + "\n", encoding="utf-8")
        print(f"    Wrote test_suite.py ({test_path.stat().st_size} bytes)")

        # Run pytest
        ok, output = run_pytest()
        if ok:
            print(f"    ✓ ALL TESTS PASSED")
            test_ok = True
            # Print summary lines
            for line in output.splitlines():
                if "passed" in line or "PASSED" in line or "===" in line:
                    print(f"      {line}")
            break
        else:
            print(f"    ✗ Some tests FAILED")
            last_error = output
            # Print failure summary
            for line in output.splitlines():
                if any(x in line for x in ["FAILED", "ERROR", "passed", "failed", "==="]):
                    print(f"      {line}")

    if not test_ok:
        print(f"\n  ✗ test_suite.py not fully passing after {MAX_FIX_ATTEMPTS} attempts.")

    # ── Final Report ──────────────────────────────────────────────────────────
    print()
    print("=" * 70)
    print(f"FINAL REPORT — {DESIGN_NAME}")
    print()
    for fname in ["spec_v1.0.md", "model.py", "test_suite.py"]:
        p = OUTPUT_DIR / fname
        if p.exists() and p.stat().st_size > 0:
            print(f"  ✓ {fname:<25} {p.stat().st_size:>6} bytes")
        else:
            print(f"  ✗ {fname:<25}  MISSING")

    print()
    print(f"  Model smoke test      : {'PASSED' if model_ok else 'FAILED'}")
    print(f"  Interface validation  : {'PASSED' if model_ok else 'FAILED'}")
    print(f"  Pytest suite          : {'ALL PASSED' if test_ok else 'HAS FAILURES'}")
    print("=" * 70)


if __name__ == "__main__":
    main()
