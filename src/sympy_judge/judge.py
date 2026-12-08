"""Deterministic SymPy math verification engine for Socra (Goi 2).

Pure Python, offline, no LLM calls, no ``eval``/``exec``.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import sympy as sp
from sympy.core.relational import Relational

from .safe_parser import (
    CompoundCondition,
    DEFAULT_TIMEOUT_SECONDS,
    DNE,
    MAX_TIMEOUT_SECONDS,
    MembershipCondition,
    VectorBasis,
    parse_latex_safe,
)

VALID_SUBJECTS = {"calculus", "algebra"}

VALID_CHECK_TYPES = {
    "limit",
    "derivative",
    "definite_integral",
    "antiderivative",
    "value",
    "condition",
    "matrix",
    "vector",
    "tuple_values",
    "nullspace_basis",
}

_INTEGRATION_CONSTANT_NAMES = {"C", "c", "C_0", "C_1", "C_2", "K"}


# ---------------------------------------------------------------------------
# Scalar & structured comparison helpers
# ---------------------------------------------------------------------------

def _is_scalar_expr(obj: Any) -> bool:
    if obj is DNE:
        return False
    if isinstance(
        obj,
        (
            sp.MatrixBase,
            sp.Tuple,
            sp.Set,
            Relational,
            VectorBasis,
            MembershipCondition,
            CompoundCondition,
        ),
    ):
        return False
    return isinstance(obj, sp.Expr)


def _is_infinite(obj: Any) -> bool:
    return obj in (sp.oo, -sp.oo, sp.zoo)


def _scalar_equal(a: Any, b: Any) -> bool:
    """Return True iff scalar expressions (including DNE and +/-oo) are mathematically equal."""
    if a is DNE or b is DNE:
        return a is DNE and b is DNE

    if _is_infinite(a) or _is_infinite(b):
        return a == b

    if not (_is_scalar_expr(a) and _is_scalar_expr(b)):
        return False

    try:
        diff = a - b
    except Exception:
        return False

    if diff == 0:
        return True

    # Fast polynomial / rational expansion
    try:
        expanded = sp.expand(diff)
        if expanded == 0:
            return True
    except Exception:
        expanded = diff

    # Log / power / algebraic simplification
    try:
        log_exp = sp.expand_log(expanded, force=True)
        if log_exp == 0 or sp.simplify(log_exp) == 0:
            return True
    except Exception:
        pass

    try:
        simp = sp.simplify(expanded)
        if simp == 0:
            return True
    except Exception:
        simp = expanded

    # Trig / power simplification when relevant
    try:
        if simp.has(sp.sin, sp.cos, sp.tan, sp.cot):
            if sp.simplify(sp.trigsimp(simp)) == 0:
                return True
        if simp.has(sp.exp, sp.Pow, sp.log):
            if sp.simplify(sp.powsimp(sp.logcombine(simp, force=True), force=True)) == 0:
                return True
    except Exception:
        pass

    # Final fallback: SymPy's equals(0) (exact + multi-point numeric check)
    try:
        eq_res = simp.equals(0)
        if eq_res is True:
            return True
    except Exception:
        pass

    return False


# ---------------------------------------------------------------------------
# Check-type specific verifiers
# ---------------------------------------------------------------------------

def _verify_scalar(student: Any, expected: Any) -> tuple[bool, str]:
    if _scalar_equal(student, expected):
        return True, "Expressions are mathematically equivalent"
    return False, f"Expression mismatch: student={student!s}, expected={expected!s}"


def _verify_antiderivative(student: Any, expected: Any) -> tuple[bool, str]:
    if not (_is_scalar_expr(student) and _is_scalar_expr(expected)):
        return False, "Antiderivative requires scalar expressions"
    if _is_infinite(student) or _is_infinite(expected):
        return False, "Antiderivative cannot be infinite"

    expected_vars = {
        sym for sym in expected.free_symbols if sym.name not in _INTEGRATION_CONSTANT_NAMES
    }
    student_extra = student.free_symbols - expected_vars
    disallowed = [s for s in student_extra if s.name not in _INTEGRATION_CONSTANT_NAMES]
    if disallowed:
        names = ", ".join(sorted(s.name for s in disallowed))
        return False, f"Unexpected variable(s) in antiderivative: {names}"

    # Constant antiderivative edge case (integrand == 0)
    if not expected_vars:
        if not (student.free_symbols - {sp.Symbol(n) for n in _INTEGRATION_CONSTANT_NAMES}):
            return True, "Constant antiderivative matches up to an additive constant"
        return False, "Expected a constant antiderivative"

    for var in sorted(expected_vars, key=lambda s: s.name):
        s_deriv = sp.diff(student, var)
        e_deriv = sp.diff(expected, var)
        if not _scalar_equal(s_deriv, e_deriv):
            return (
                False,
                f"Derivative w.r.t. {var} does not match: student'={s_deriv!s}, expected'={e_deriv!s}",
            )

    return True, "Antiderivative matches up to an additive constant (+ C)"


def _verify_matrix(student: Any, expected: Any) -> tuple[bool, str]:
    if not isinstance(expected, sp.MatrixBase):
        return False, "Expected answer is not a matrix"
    if not isinstance(student, sp.MatrixBase):
        return False, "Student answer is not a matrix"
    if student.shape != expected.shape:
        return (
            False,
            f"Matrix shape mismatch: student={student.shape}, expected={expected.shape}",
        )
    rows, cols = expected.shape
    for r in range(rows):
        for c in range(cols):
            if not _scalar_equal(student[r, c], expected[r, c]):
                return (
                    False,
                    f"Matrix entry ({r + 1}, {c + 1}) mismatch: student={student[r, c]!s}, expected={expected[r, c]!s}",
                )
    return True, f"Matrices ({rows}x{cols}) match element-wise"


def _extract_ordered_tuple(obj: Any, allow_matrix_vector: bool) -> list[Any] | None:
    if isinstance(obj, sp.Tuple):
        return list(obj)
    if allow_matrix_vector and isinstance(obj, sp.MatrixBase):
        if obj.rows == 1 or obj.cols == 1:
            return list(obj)
    return None


def _verify_vector_or_tuple(
    student: Any, expected: Any, allow_matrix_vector: bool
) -> tuple[bool, str]:
    e_elems = _extract_ordered_tuple(expected, allow_matrix_vector=allow_matrix_vector)
    if e_elems is None:
        return False, "Expected answer is not a valid tuple/vector"
    s_elems = _extract_ordered_tuple(student, allow_matrix_vector=allow_matrix_vector)
    if s_elems is None:
        return False, "Student answer is not a valid tuple/vector"
    if len(s_elems) != len(e_elems):
        return (
            False,
            f"Length mismatch: student has {len(s_elems)} elements, expected {len(e_elems)}",
        )
    for idx, (s_el, e_el) in enumerate(zip(s_elems, e_elems)):
        if not _scalar_equal(s_el, e_el):
            return (
                False,
                f"Component {idx + 1} mismatch: student={s_el!s}, expected={e_el!s}",
            )
    return True, f"Ordered tuple/vector of length {len(e_elems)} matches"


def _condition_to_var_and_set(obj: Any) -> tuple[sp.Symbol | None, sp.Set] | None:
    """Convert a parsed condition or set into ``(variable_or_None, real_solution_set)``."""
    if isinstance(obj, MembershipCondition):
        base = sp.Intersection(sp.S.Reals, obj.set_expr)
        sol = sp.Complement(sp.S.Reals, base) if obj.negated else base
        return obj.variable, sol

    if isinstance(obj, sp.Set):
        return None, sp.Intersection(sp.S.Reals, obj)

    if isinstance(obj, CompoundCondition):
        var: sp.Symbol | None = None
        sets: list[sp.Set] = []
        for op_item in obj.operands:
            converted = _condition_to_var_and_set(op_item)
            if converted is None:
                return None
            op_var, op_set = converted
            if op_var is not None:
                if var is not None and var != op_var:
                    return None
                var = op_var
            sets.append(op_set)
        if not sets:
            return None
        combined = sp.Intersection(*sets) if obj.op == "and" else sp.Union(*sets)
        return var, combined

    if isinstance(obj, Relational):
        lhs, rhs = obj.lhs, obj.rhs
        if not (_is_scalar_expr(lhs) and _is_scalar_expr(rhs)):
            return None
        diff = lhs - rhs
        free = diff.free_symbols
        if len(free) != 1:
            return None
        var = next(iter(free))
        try:
            if isinstance(obj, sp.Eq):
                sol = sp.solveset(diff, var, domain=sp.S.Reals)
            elif isinstance(obj, sp.Ne):
                eq_sol = sp.solveset(diff, var, domain=sp.S.Reals)
                sol = sp.Complement(sp.S.Reals, eq_sol)
            else:
                sol = sp.solveset(obj, var, domain=sp.S.Reals)
        except Exception:
            return None
        if isinstance(sol, sp.ConditionSet):
            return None
        return var, sol

    return None


def _finite_sets_equal(s1: sp.FiniteSet, s2: sp.FiniteSet) -> bool:
    l1 = list(s1)
    l2 = list(s2)
    if len(l1) != len(l2):
        return False
    used = [False] * len(l2)
    for a in l1:
        matched = False
        for j, b in enumerate(l2):
            if not used[j] and _scalar_equal(a, b):
                used[j] = True
                matched = True
                break
        if not matched:
            return False
    return True


def _sets_equal(s1: sp.Set, s2: sp.Set) -> bool:
    if s1 == s2:
        return True
    try:
        if sp.SymmetricDifference(s1, s2) == sp.S.EmptySet:
            return True
    except Exception:
        pass
    if isinstance(s1, sp.FiniteSet) and isinstance(s2, sp.FiniteSet):
        return _finite_sets_equal(s1, s2)
    # Compare complements in Reals (handles e.g. R \ {sqrt(3)} vs R \ {3**(1/2)})
    try:
        c1 = sp.Complement(sp.S.Reals, s1)
        c2 = sp.Complement(sp.S.Reals, s2)
        if c1 == c2:
            return True
        if isinstance(c1, sp.FiniteSet) and isinstance(c2, sp.FiniteSet):
            return _finite_sets_equal(c1, c2)
    except Exception:
        pass
    return False


def _verify_condition(student: Any, expected: Any) -> tuple[bool, str]:
    e_conv = _condition_to_var_and_set(expected)
    if e_conv is None:
        return False, "Expected answer is not a valid condition"
    s_conv = _condition_to_var_and_set(student)
    if s_conv is None:
        return False, "Student answer is not a valid condition"

    s_var, s_set = s_conv
    e_var, e_set = e_conv

    if s_var is not None and e_var is not None and s_var != e_var:
        return False, f"Variable mismatch: student uses {s_var}, expected {e_var}"

    if _sets_equal(s_set, e_set):
        return True, "Conditions are logically equivalent"
    return False, f"Condition mismatch: student set={s_set!s}, expected set={e_set!s}"


def _extract_basis_vectors(obj: Any) -> list[sp.Matrix] | None:
    if isinstance(obj, VectorBasis):
        return list(obj.vectors)
    if obj is sp.S.EmptySet:
        return []
    if isinstance(obj, sp.Tuple):
        if all(_is_scalar_expr(el) for el in obj) and len(obj) > 0:
            return [sp.Matrix(list(obj))]
        return None
    if isinstance(obj, sp.MatrixBase) and (obj.rows == 1 or obj.cols == 1):
        return [sp.Matrix(list(obj))]
    return None


def _verify_nullspace_basis(student: Any, expected: Any) -> tuple[bool, str]:
    e_vecs = _extract_basis_vectors(expected)
    if e_vecs is None:
        return False, "Expected answer is not a valid vector basis"
    s_vecs = _extract_basis_vectors(student)
    if s_vecs is None:
        return False, "Student answer is not a valid vector basis"

    if len(e_vecs) == 0:
        return (len(s_vecs) == 0, "Empty basis comparison")
    if len(s_vecs) == 0:
        return False, "Student basis is empty"

    dim = e_vecs[0].rows
    if any(v.rows != dim for v in e_vecs):
        return False, "Expected basis vectors have inconsistent dimensions"
    if any(v.rows != dim for v in s_vecs):
        return False, f"Student basis vector dimension mismatch (expected R^{dim})"

    e_mat = sp.Matrix.hstack(*e_vecs).applyfunc(sp.simplify)
    expected_dim = e_mat.rank()

    if len(s_vecs) != expected_dim:
        return (
            False,
            f"Basis cardinality mismatch: student gave {len(s_vecs)} vector(s), expected {expected_dim}",
        )

    s_mat = sp.Matrix.hstack(*s_vecs).applyfunc(sp.simplify)
    student_rank = s_mat.rank()
    if student_rank != expected_dim:
        return (
            False,
            f"Student vectors are linearly dependent (rank={student_rank}, expected {expected_dim})",
        )

    combined_rank = sp.Matrix.hstack(e_mat, s_mat).rank()
    if combined_rank != expected_dim:
        return (
            False,
            "Student vectors do not span the same subspace as the expected basis",
        )

    return True, f"Valid linearly independent basis of dimension {expected_dim} spanning the same nullspace"


# ---------------------------------------------------------------------------
# Core dispatcher & public API with timeout guard
# ---------------------------------------------------------------------------

def _verify_core(
    student_latex: str,
    expected_latex: str,
    subject: str,
    check_type: str,
    parse_timeout: float,
) -> tuple[str, str]:
    if subject not in VALID_SUBJECTS:
        return "parse_error", f"Unsupported subject: {subject!r}"
    if check_type not in VALID_CHECK_TYPES:
        return "parse_error", f"Unsupported check_type: {check_type!r}"

    student_parsed = parse_latex_safe(student_latex, timeout=parse_timeout)
    if student_parsed["status"] != "ok":
        return "parse_error", f"Student LaTeX parse error: {student_parsed['error']}"

    expected_parsed = parse_latex_safe(expected_latex, timeout=parse_timeout)
    if expected_parsed["status"] != "ok":
        return "parse_error", f"Expected LaTeX parse error: {expected_parsed['error']}"

    s_expr = student_parsed["expr"]
    e_expr = expected_parsed["expr"]

    if check_type in {"limit", "value", "definite_integral", "derivative"}:
        ok, detail = _verify_scalar(s_expr, e_expr)
    elif check_type == "antiderivative":
        ok, detail = _verify_antiderivative(s_expr, e_expr)
    elif check_type == "matrix":
        ok, detail = _verify_matrix(s_expr, e_expr)
    elif check_type == "vector":
        ok, detail = _verify_vector_or_tuple(s_expr, e_expr, allow_matrix_vector=True)
    elif check_type == "tuple_values":
        ok, detail = _verify_vector_or_tuple(s_expr, e_expr, allow_matrix_vector=False)
    elif check_type == "condition":
        ok, detail = _verify_condition(s_expr, e_expr)
    elif check_type == "nullspace_basis":
        ok, detail = _verify_nullspace_basis(s_expr, e_expr)
    else:  # pragma: no cover
        return "parse_error", f"Unsupported check_type: {check_type!r}"

    return ("correct" if ok else "wrong"), detail


def verify_answer(
    student_latex: str,
    expected_latex: str,
    subject: str,
    check_type: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Verify a student's LaTeX answer against an expected LaTeX answer using SymPy.

    Args:
        student_latex: Raw LaTeX string submitted by the student.
        expected_latex: Canonical expected answer in LaTeX.
        subject: ``"calculus"`` or ``"algebra"``.
        check_type: One of ``limit``, ``derivative``, ``definite_integral``,
            ``antiderivative``, ``value``, ``condition``, ``matrix``, ``vector``,
            ``tuple_values``, ``nullspace_basis``.
        timeout: Maximum evaluation time in seconds (clamped to <= 1.45s).

    Returns:
        dict with keys:
        - ``status``: ``"correct" | "wrong" | "parse_error"``
        - ``detail``: Human-readable explanation of the verdict.
        - ``eval_time_ms``: Elapsed evaluation time in milliseconds.
    """
    start = time.perf_counter()
    try:
        effective_timeout = min(max(float(timeout), 0.05), MAX_TIMEOUT_SECONDS)
    except (TypeError, ValueError):
        effective_timeout = DEFAULT_TIMEOUT_SECONDS

    result_box: dict[str, tuple[str, str]] = {}
    error_box: dict[str, Exception] = {}

    def _worker() -> None:
        try:
            result_box["value"] = _verify_core(
                student_latex=student_latex,
                expected_latex=expected_latex,
                subject=subject,
                check_type=check_type,
                parse_timeout=effective_timeout * 0.5,
            )
        except Exception as exc:  # pragma: no cover - defensive guard
            error_box["exc"] = exc

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    worker.join(timeout=effective_timeout)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    if worker.is_alive():
        return {
            "status": "parse_error",
            "detail": f"Verification timed out after {effective_timeout:.2f}s",
            "eval_time_ms": round(elapsed_ms, 3),
        }

    if "exc" in error_box:
        return {
            "status": "parse_error",
            "detail": f"Verification error: {error_box['exc']}",
            "eval_time_ms": round(elapsed_ms, 3),
        }

    status, detail = result_box["value"]
    return {
        "status": status,
        "detail": detail,
        "eval_time_ms": round(elapsed_ms, 3),
    }
