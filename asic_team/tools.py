"""
ASIC Team — Agent Tools
========================
Execution-loop tools that give agents the ability to write files,
run Python code, validate interfaces, and execute pytest.

These tools close the generate → execute → fix feedback loop that
prevents agents from producing code that "looks right" but doesn't run.
"""

import subprocess
import traceback
from pathlib import Path
from typing import Type, Optional

from crewai.tools import BaseTool
from pydantic import BaseModel, Field


# ── Shared state: set by run_demo.py before crew kicks off ────────────────────
_output_dir: Path = Path(".")
_python_bin: str = "python3"


def configure(output_dir: Path, python_bin: str):
    """Called once at startup to set the working directory and Python path."""
    global _output_dir, _python_bin
    _output_dir = output_dir
    _python_bin = python_bin


# ── Tool 1: Write a file to the output directory ─────────────────────────────

class WriteFileArgs(BaseModel):
    filename: str = Field(description="Name of the file to write (e.g. 'model.py')")
    content: str = Field(description="The full file content to write")


class WriteFileTool(BaseTool):
    name: str = "write_file"
    description: str = (
        "Write content to a file in the project output directory. "
        "Use this to save Python source files (model.py, test_suite.py). "
        "The file is written exactly as provided — do NOT wrap content in "
        "markdown code fences."
    )
    args_schema: Type[BaseModel] = WriteFileArgs

    def _run(self, filename: str, content: str) -> str:
        path = _output_dir / filename
        # Strip markdown code fences if the LLM included them despite instructions
        lines = content.strip().splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip() + "\n"
        path.write_text(cleaned, encoding="utf-8")
        return f"OK: wrote {len(cleaned)} bytes to {filename}"


# ── Tool 2: Execute a Python file and return stdout/stderr ────────────────────

class RunPythonArgs(BaseModel):
    filename: str = Field(description="Python file to execute (e.g. 'model.py')")


class RunPythonTool(BaseTool):
    name: str = "run_python"
    description: str = (
        "Execute a Python file in the output directory and return its stdout and stderr. "
        "Use this after writing model.py to run its smoke test, or after writing "
        "test_suite.py to check for import/syntax errors. "
        "Returns 'PASS' prefix if exit code is 0, 'FAIL' prefix otherwise."
    )
    args_schema: Type[BaseModel] = RunPythonArgs

    def _run(self, filename: str) -> str:
        path = _output_dir / filename
        if not path.exists():
            return f"FAIL: {filename} does not exist. Write it first with write_file."
        try:
            r = subprocess.run(
                [_python_bin, str(path)],
                capture_output=True, text=True,
                cwd=str(_output_dir),
                timeout=30,
            )
            output = ""
            if r.stdout.strip():
                output += f"STDOUT:\n{r.stdout.strip()}\n"
            if r.stderr.strip():
                output += f"STDERR:\n{r.stderr.strip()}\n"
            if r.returncode == 0:
                return f"PASS (exit 0)\n{output}"
            else:
                return f"FAIL (exit {r.returncode})\n{output}"
        except subprocess.TimeoutExpired:
            return "FAIL: execution timed out after 30 seconds"
        except Exception as e:
            return f"FAIL: {e}"


# ── Tool 3: Validate that model.py has the required interface ─────────────────

class ValidateInterfaceArgs(BaseModel):
    filename: str = Field(
        default="model.py",
        description="Python module to validate (default: model.py)"
    )


class ValidateInterfaceTool(BaseTool):
    name: str = "validate_interface"
    description: str = (
        "Check that model.py defines the ArithmeticUnit class with all 5 mandatory "
        "methods: simulate, get_cycle_count, get_resource_utilization, get_event_trace, "
        "get_config. Also verifies that simulate() returns the expected keys. "
        "Returns 'PASS' if all checks pass, or a detailed list of failures."
    )
    args_schema: Type[BaseModel] = ValidateInterfaceArgs

    def _run(self, filename: str = "model.py") -> str:
        import sys
        import importlib

        path = _output_dir / filename
        if not path.exists():
            return f"FAIL: {filename} does not exist."

        # Add output dir to sys.path temporarily
        sys_path_orig = sys.path.copy()
        module_name = filename.replace(".py", "")
        try:
            # Remove stale cached module
            if module_name in sys.modules:
                del sys.modules[module_name]
            sys.path.insert(0, str(_output_dir))
            mod = importlib.import_module(module_name)
        except Exception as e:
            sys.path = sys_path_orig
            return f"FAIL: cannot import {filename}: {e}\n{traceback.format_exc()}"

        errors = []

        # Check class exists
        cls = getattr(mod, "ArithmeticUnit", None)
        if cls is None:
            sys.path = sys_path_orig
            return "FAIL: class 'ArithmeticUnit' not found in module."

        # Check 5 mandatory methods
        required_methods = [
            "simulate", "get_cycle_count", "get_resource_utilization",
            "get_event_trace", "get_config",
        ]
        for method in required_methods:
            if not callable(getattr(cls, method, None)):
                errors.append(f"MISSING METHOD: {method}")

        if errors:
            sys.path = sys_path_orig
            return "FAIL:\n" + "\n".join(errors)

        # Instantiate and test simulate()
        try:
            instance = cls({"n_bits": 8})
        except Exception as e:
            sys.path = sys_path_orig
            return f"FAIL: cannot instantiate ArithmeticUnit({{'n_bits': 8}}): {e}"

        try:
            result = instance.simulate({"A": 3, "B": 4, "MODE": 0})
            expected_keys = {"SUM", "COUT", "PRODUCT", "OUT"}
            missing_keys = expected_keys - set(result.keys())
            if missing_keys:
                errors.append(
                    f"simulate() output missing keys: {missing_keys}. "
                    f"Got keys: {set(result.keys())}"
                )
        except Exception as e:
            errors.append(f"simulate() raised exception: {e}")

        # Test signed multiply
        try:
            result = instance.simulate({"A": -3, "B": 4, "MODE": 1})
            if result.get("PRODUCT") != -12:
                errors.append(
                    f"simulate(A=-3, B=4, MODE=1) PRODUCT expected -12, "
                    f"got {result.get('PRODUCT')}"
                )
        except Exception as e:
            errors.append(f"simulate() with signed inputs raised: {e}")

        sys.path = sys_path_orig

        if errors:
            return "FAIL:\n" + "\n".join(errors)
        return (
            "PASS: ArithmeticUnit has all 5 methods. "
            "simulate() returns correct keys and signed multiply works."
        )


# ── Tool 4: Run pytest on a test file ────────────────────────────────────────

class RunPytestArgs(BaseModel):
    filename: str = Field(
        default="test_suite.py",
        description="Test file to run with pytest (default: test_suite.py)"
    )


class RunPytestTool(BaseTool):
    name: str = "run_pytest"
    description: str = (
        "Run pytest on a test file in the output directory. "
        "Returns the full pytest output including pass/fail counts and "
        "failure tracebacks. Use this after writing test_suite.py to verify "
        "all tests pass against the real model.py."
    )
    args_schema: Type[BaseModel] = RunPytestArgs

    def _run(self, filename: str = "test_suite.py") -> str:
        path = _output_dir / filename
        if not path.exists():
            return f"FAIL: {filename} does not exist."
        try:
            r = subprocess.run(
                [_python_bin, "-m", "pytest", str(path), "-v", "--tb=short"],
                capture_output=True, text=True,
                cwd=str(_output_dir),
                timeout=60,
            )
            output = r.stdout + r.stderr
            # Truncate if very long
            if len(output) > 3000:
                output = output[:1500] + "\n...[truncated]...\n" + output[-1500:]
            prefix = "PASS" if r.returncode == 0 else "FAIL"
            return f"{prefix} (exit {r.returncode})\n{output}"
        except subprocess.TimeoutExpired:
            return "FAIL: pytest timed out after 60 seconds"
        except Exception as e:
            return f"FAIL: {e}"


# ── Tool 5: Read a file from the output directory ────────────────────────────

class ReadFileArgs(BaseModel):
    filename: str = Field(description="File to read (e.g. 'model.py')")


class ReadFileTool(BaseTool):
    name: str = "read_file"
    description: str = (
        "Read the contents of a file in the output directory. "
        "Use this to read model.py before writing tests against it, "
        "so you know the exact class name, method signatures, and return types."
    )
    args_schema: Type[BaseModel] = ReadFileArgs

    def _run(self, filename: str) -> str:
        path = _output_dir / filename
        if not path.exists():
            return f"FILE NOT FOUND: {filename}"
        content = path.read_text(encoding="utf-8")
        if len(content) > 5000:
            content = content[:2500] + "\n...[truncated]...\n" + content[-2500:]
        return content
