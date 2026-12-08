"""Safe SymPy LaTeX parser & equivalence checker for Calculus 1 and Linear Algebra.

Design goals (aligned with Socra Proposal & Package 2/3):
- NEVER uses Python eval() or exec().
- Automatically integrates with Package 2 (`src.sympy_judge.safe_parser.parse_latex_safe`)
  when present in the repo, and works completely standalone otherwise.
- Supports both Calculus 1 (limits, derivatives, integrals, fractions, roots, trig, exp/ln)
  and Linear Algebra (pmatrix/bmatrix/vmatrix matrices, determinants, systems of equations,
  rank/vector tuples).
- Strictly flags malformed / unparseable LaTeX instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

# Whitelist of safe SymPy symbols/functions for parse_expr (no Python builtins allowed)
_SAFE_LOCALS: dict[str, Any] = {
    # Constants
    "pi": sp.pi,
    "E": sp.E,
    "e": sp.E,
    "oo": sp.oo,
    "inf": sp.oo,
    "I": sp.I,
    # Functions
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sec": sp.sec,
    "csc": sp.csc,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "exp": sp.exp,
    "ln": sp.log,
    "log": sp.log,
    "sqrt": sp.sqrt,
    "Abs": sp.Abs,
    "abs": sp.Abs,
    "Matrix": sp.Matrix,
    "Eq": sp.Eq,
    "Limit": sp.Limit,
    "Integral": sp.Integral,
    "Derivative": sp.Derivative,
    "factorial": sp.factorial,
    # Common math variables
    **{v: sp.Symbol(v) for v in "abcdfghijklmnopqrstuvwxyzABCDFGHIJKLMNOPQRSTUVWXYZ"},
}

_SAFE_GLOBALS: dict[str, Any] = {
    "__builtins__": {},
    "Symbol": sp.Symbol,
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Add": sp.Add,
    "Mul": sp.Mul,
    "Pow": sp.Pow,
    "Matrix": sp.Matrix,
    "Eq": sp.Eq,
}

_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)

# Disallowed dangerous tokens (defense-in-depth)
_DANGEROUS_PATTERN = re.compile(
    r"(__|import\b|lambda\b|eval\b|exec\b|open\b|os\.|sys\.|subprocess)",
    re.IGNORECASE,
)


@dataclass
class SymPyValidationResult:
    """Result of attempting to parse a LaTeX expression with SymPy."""

    parseable: bool
    sympy_obj: Any = None
    normalized_latex: str = ""
    error: str = ""


def strip_latex_wrappers(latex: str) -> str:
    """Clean outer math delimiters ($...$, \\[...\\], \\(...\\)) and display macros."""
    if not latex:
        return ""
    # Recover accidental JSON control-char escapes BEFORE .strip()
    # (otherwise Python's str.strip() deletes leading \x0c, \t, \r!)
    s = re.sub(r"\x0c(rac|orall)", r"\\f\1", latex)
    s = re.sub(r"\x08(egin|matrix|ar|eta|inom|ig)", r"\\b\1", s)
    s = re.sub(r"\t(o\b|imes\b|an\b|ext\b|heta\b|frac\b|extstyle\b)", r"\\t\1", s)
    s = re.sub(r"\r(ight\b|ho\b|ank\b)", r"\\r\1", s)
    s = s.strip()

    # Strip enclosing $$...$$, $...$, \[...\], \(...\)
    for left, right in [("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$")]:
        if s.startswith(left) and s.endswith(right) and len(s) >= len(left) + len(right):
            s = s[len(left) : -len(right)].strip()
    # Remove formatting-only commands (preserve `\\` LaTeX row breaks!)
    s = re.sub(r"\\(displaystyle|textstyle|scriptstyle|left|right)\b", "", s)
    s = re.sub(r"(?<!\\)\\[,;:! ]", " ", s)
    s = re.sub(r"\\quad\b|\\qquad\b", " ", s)
    s = s.replace("\\cdot", " * ").replace("\\times", " * ")
    s = s.replace("−", "-").replace("–", "-").replace("×", "*").replace("÷", "/")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _has_balanced_delimiters(s: str) -> bool:
    """Verify {}, (), [] are balanced."""
    stack: list[str] = []
    pairs = {"}": "{", ")": "(", "]": "["}
    for ch in s:
        if ch in "{([":
            stack.append(ch)
        elif ch in "})]":
            if not stack or stack[-1] != pairs[ch]:
                return False
            stack.pop()
    return len(stack) == 0


def _extract_brace_group(s: str, start_idx: int) -> tuple[str, int]:
    """Extract content inside `{...}` starting at `start_idx` (pointing at `{`)."""
    if start_idx >= len(s) or s[start_idx] != "{":
        raise ValueError("Expected '{' at start_idx")
    depth = 0
    i = start_idx
    while i < len(s):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[start_idx + 1 : i], i + 1
        i += 1
    raise ValueError("Unclosed '{' in LaTeX expression")


def _replace_frac(s: str) -> str:
    """Recursively replace \\frac{a}{b}, \\dfrac{a}{b}, \\tfrac{a}{b} with ((a)/(b))."""
    pattern = re.compile(r"\\[dt]?frac\s*")
    while True:
        m = pattern.search(s)
        if not m:
            break
        pos = m.end()
        if pos >= len(s) or s[pos] != "{":
            raise ValueError("Malformed \\frac missing numerator braces")
        num, pos = _extract_brace_group(s, pos)
        while pos < len(s) and s[pos].isspace():
            pos += 1
        if pos >= len(s) or s[pos] != "{":
            raise ValueError("Malformed \\frac missing denominator braces")
        den, end_pos = _extract_brace_group(s, pos)
        num_conv = _replace_frac(num)
        den_conv = _replace_frac(den)
        s = s[: m.start()] + f"(({num_conv})/({den_conv}))" + s[end_pos:]
    return s


def _replace_sqrt(s: str) -> str:
    """Replace \\sqrt{x} and \\sqrt[n]{x} with sqrt(x) and (x)**(1/(n))."""
    pattern = re.compile(r"\\sqrt\s*")
    while True:
        m = pattern.search(s)
        if not m:
            break
        pos = m.end()
        root_deg: Optional[str] = None
        if pos < len(s) and s[pos] == "[":
            close_b = s.find("]", pos)
            if close_b == -1:
                raise ValueError("Unclosed '[' in \\sqrt")
            root_deg = s[pos + 1 : close_b].strip()
            pos = close_b + 1
            while pos < len(s) and s[pos].isspace():
                pos += 1
        if pos >= len(s) or s[pos] != "{":
            raise ValueError("Malformed \\sqrt missing braces")
        inner, end_pos = _extract_brace_group(s, pos)
        inner_conv = _replace_sqrt(inner)
        if root_deg:
            rep = f"(({inner_conv})**(1/({root_deg})))"
        else:
            rep = f"sqrt({inner_conv})"
        s = s[: m.start()] + rep + s[end_pos:]
    return s


def _replace_powers(s: str) -> str:
    """Convert LaTeX `^{...}` and `^x` to Python/SymPy `**(...)`."""
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "^":
            i += 1
            while i < len(s) and s[i].isspace():
                i += 1
            if i >= len(s):
                raise ValueError("Dangling '^' operator")
            if s[i] == "{":
                exp_content, i = _extract_brace_group(s, i)
                exp_conv = _replace_powers(exp_content)
                out.append(f"**({exp_conv})")
            else:
                out.append(f"**({s[i]})")
                i += 1
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _convert_latex_scalar_to_sympy_str(latex: str) -> str:
    """Convert a scalar/algebraic LaTeX expression to a safe SymPy expression string."""
    s = strip_latex_wrappers(latex)
    if not s:
        raise ValueError("Empty expression")
    if not _has_balanced_delimiters(s):
        raise ValueError("Unbalanced delimiters in LaTeX")

    # Strip \text{...} only if it's purely a label like \text{DNE} -> rejected below
    if re.search(r"\\text\{[^}]*\}", s):
        # Allow simple trailing unit/label removal only if math remains; otherwise fail
        cleaned = re.sub(r"\\text\{[^}]*\}", "", s).strip()
        if not cleaned:
            raise ValueError("Text-only expression is not a SymPy expression")
        s = cleaned

    # Replace \operatorname{...}
    s = re.sub(r"\\operatorname\{([a-zA-Z]+)\}", r"\1", s)

    # Replace fractions and roots first
    s = _replace_frac(s)
    s = _replace_sqrt(s)

    # Convert trig/log/exp with exponents like \sin^2(x) or \sin^2 x
    s = re.sub(
        r"\\(sin|cos|tan|cot|sec|csc)\^\{([^}]+)\}\s*\(([^)]+)\)",
        r"(\1(\3))**(\2)",
        s,
    )
    s = re.sub(
        r"\\(sin|cos|tan|cot|sec|csc)\^(\d+)\s*([a-zA-Z])",
        r"(\1(\3))**(\2)",
        s,
    )

    # Known LaTeX math functions & constants (leading space separates e.g. `2x\cos(x^2)` -> `2x cos(...)`)
    replacements = [
        (r"\\infty\b", " oo "),
        (r"\\pi\b", " pi "),
        (r"\\arcsin\b", " asin"),
        (r"\\arccos\b", " acos"),
        (r"\\arctan\b", " atan"),
        (r"\\sin\b", " sin"),
        (r"\\cos\b", " cos"),
        (r"\\tan\b", " tan"),
        (r"\\cot\b", " cot"),
        (r"\\sec\b", " sec"),
        (r"\\csc\b", " csc"),
        (r"\\sinh\b", " sinh"),
        (r"\\cosh\b", " cosh"),
        (r"\\tanh\b", " tanh"),
        (r"\\exp\b", " exp"),
        (r"\\ln\b", " ln"),
        (r"\\log\b", " log"),
        (r"\\pm\b", " + "),
    ]
    for pat, rep in replacements:
        s = re.sub(pat, rep, s)

    # Convert |x| -> Abs(x) for simple absolute values
    s = re.sub(r"\|([^|]+)\|", r"Abs(\1)", s)

    # Convert powers `^`
    s = _replace_powers(s)

    # Remove remaining simple subscript notation x_1 -> x1 (for linear algebra vars)
    s = re.sub(r"([a-zA-Z])_\{?(\d+)\}?", r"\1\2", s)

    # Replace remaining grouping braces `{...}` with `(...)`
    s = s.replace("{", "(").replace("}", ")")

    # If any unknown backslash command remains, reject as unparseable
    if "\\" in s:
        raise ValueError(f"Unsupported LaTeX command remains: {s}")

    return s.strip()


def _parse_scalar_expr(latex: str) -> sp.Basic:
    """Parse a scalar LaTeX expression safely into a SymPy object."""
    if _DANGEROUS_PATTERN.search(latex):
        raise ValueError("Disallowed token in LaTeX expression")

    expr_str = _convert_latex_scalar_to_sympy_str(latex)
    if _DANGEROUS_PATTERN.search(expr_str):
        raise ValueError("Disallowed token after conversion")

    # Dynamically add indexed variable symbols like x1, x2, y1 if present
    local_dict = dict(_SAFE_LOCALS)
    for var_name in set(re.findall(r"\b([a-zA-Z]\d+)\b", expr_str)):
        local_dict[var_name] = sp.Symbol(var_name)

    parsed = parse_expr(
        expr_str,
        local_dict=local_dict,
        global_dict=_SAFE_GLOBALS,
        transformations=_TRANSFORMATIONS,
        evaluate=False,
    )
    if not isinstance(parsed, sp.Basic):
        raise ValueError("Parsed object is not a SymPy expression")
    return parsed


def _parse_matrix_latex(latex: str) -> Optional[sp.Basic]:
    """Parse \\begin{pmatrix|bmatrix|vmatrix|matrix}...\\end{...} into SymPy Matrix or det."""
    m = re.fullmatch(
        r"\\begin\{(p|b|v|B|V)?matrix\}(.*)\\end\{\1?matrix\}",
        latex.strip(),
        flags=re.DOTALL,
    )
    if not m:
        return None
    env_prefix = m.group(1) or ""
    body = m.group(2).strip()
    if not body:
        raise ValueError("Empty matrix body")

    raw_rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
    rows: list[list[sp.Basic]] = []
    expected_cols: Optional[int] = None
    for row_str in raw_rows:
        cells = [c.strip() for c in row_str.split("&")]
        if expected_cols is None:
            expected_cols = len(cells)
        elif len(cells) != expected_cols:
            raise ValueError("Inconsistent matrix row lengths")
        rows.append([_parse_scalar_expr(cell) for cell in cells])

    mat = sp.Matrix(rows)
    if env_prefix == "v":
        # \begin{vmatrix} represents determinant
        if mat.rows != mat.cols:
            raise ValueError("Determinant vmatrix must be square")
        return mat.det()
    return mat


def _parse_cases_latex(latex: str) -> Optional[list[sp.Basic]]:
    """Parse \\begin{cases} eq1 \\\\ eq2 \\end{cases} into a list of SymPy Eq/exprs."""
    m = re.fullmatch(
        r"\\begin\{cases\}(.*)\\end\{cases\}",
        latex.strip(),
        flags=re.DOTALL,
    )
    if not m:
        return None
    body = m.group(1).strip()
    if not body:
        raise ValueError("Empty cases block")
    raw_lines = [line.strip() for line in re.split(r"\\\\", body) if line.strip()]
    parsed_lines: list[sp.Basic] = []
    for line in raw_lines:
        # Remove alignment `&` used in cases
        clean_line = line.replace("&", " ").strip()
        res = validate_latex_sympy(clean_line)
        if not res.parseable:
            raise ValueError(f"Unparseable line inside cases: {clean_line}")
        parsed_lines.append(res.sympy_obj)
    return parsed_lines


def _parse_limit_latex(latex: str) -> Optional[sp.Basic]:
    """Parse \\lim_{x \\to a} expr (and optional `= val`)."""
    m = re.match(
        r"^\\lim_\{([a-zA-Z])\s*(?:\\to|\\rightarrow)\s*([^}]+)\}\s*(.+)$",
        latex.strip(),
    )
    if not m:
        return None
    var_name, target_str, body_str = m.group(1), m.group(2).strip(), m.group(3).strip()
    var = sp.Symbol(var_name)

    direction = "+-"
    if target_str.endswith("^+") or target_str.endswith("^{+}"):
        direction = "+"
        target_str = re.sub(r"\^\{\+\}|\^\+$", "", target_str).strip()
    elif target_str.endswith("^-") or target_str.endswith("^{-}"):
        direction = "-"
        target_str = re.sub(r"\^\{-\}|\^-$", "", target_str).strip()

    target = _parse_scalar_expr(target_str)
    body = _parse_scalar_expr(body_str)
    if direction in ("+", "-"):
        return sp.Limit(body, var, target, dir=direction)
    return sp.Limit(body, var, target)


def _parse_integral_latex(latex: str) -> Optional[sp.Basic]:
    """Parse \\int expr dx or \\int_{a}^{b} expr dx."""
    s = latex.strip()
    if not s.startswith("\\int"):
        return None
    # Definite integral: \int_{a}^{b} body d<var> or \int_a^b body d<var>
    m_def = re.match(
        r"^\\int_\{?([^}\^]+)\}?\^\{?([^}\s]+)\}?\s*(.+?)\s*d([a-zA-Z])$", s
    )
    if m_def:
        low = _parse_scalar_expr(m_def.group(1))
        high = _parse_scalar_expr(m_def.group(2))
        body = _parse_scalar_expr(m_def.group(3))
        var = sp.Symbol(m_def.group(4))
        return sp.Integral(body, (var, low, high))

    # Indefinite integral: \int body d<var>
    m_indef = re.match(r"^\\int\s*(.+?)\s*d([a-zA-Z])$", s)
    if m_indef:
        body = _parse_scalar_expr(m_indef.group(1))
        var = sp.Symbol(m_indef.group(2))
        return sp.Integral(body, var)
    return None


def _try_package2_parser(latex: str) -> Optional[Any]:
    """Optional integration hook with Package 2 (`src/sympy_judge/safe_parser.py`)."""
    try:
        from src.sympy_judge.safe_parser import parse_latex_safe  # type: ignore

        res = parse_latex_safe(latex)
        if isinstance(res, dict):
            if res.get("status") == "ok" and res.get("expr") is not None:
                return res["expr"]
            return None
        if isinstance(res, sp.Basic):
            return res
        return None
    except Exception:
        return None


def validate_latex_sympy(latex: str) -> SymPyValidationResult:
    """Validate whether a LaTeX string can be safely parsed into SymPy.

    Handles:
    - Single expressions (Calculus & Algebra)
    - Equations (`lhs = rhs`) and chained equalities (`a = b = c`)
    - Matrices (`pmatrix`, `bmatrix`, `vmatrix`)
    - Systems of equations (`\\begin{cases}...\\end{cases}`)
    - Limits (`\\lim_{x \\to 0} ...`) and Integrals (`\\int ... dx`)
    - Comma-separated solution assignments (`x = 1, y = 2`)
    """
    cleaned = strip_latex_wrappers(latex)
    if not cleaned:
        return SymPyValidationResult(parseable=False, error="Empty LaTeX string")

    if _DANGEROUS_PATTERN.search(cleaned):
        return SymPyValidationResult(
            parseable=False, error="Disallowed dangerous pattern in LaTeX"
        )

    # Handle systems of equations: \begin{cases}...\end{cases}
    if cleaned.startswith("\\begin{cases}") and cleaned.endswith("\\end{cases}"):
        try:
            objs = _parse_cases_latex(cleaned)
            return SymPyValidationResult(
                parseable=True,
                sympy_obj=objs,
                normalized_latex=cleaned,
            )
        except Exception as exc:
            return SymPyValidationResult(parseable=False, error=str(exc))

    # Handle comma/semicolon-separated assignments like `x = 1, y = 2` (outside matrices/parens)
    if ("," in cleaned or ";" in cleaned) and "\\begin{" not in cleaned:
        # Check if it's a list of equations like `x = 1, y = 2`
        parts = [p.strip() for p in re.split(r"[;,]", cleaned) if p.strip()]
        if len(parts) > 1 and all("=" in p for p in parts):
            sub_results = [validate_latex_sympy(p) for p in parts]
            if all(r.parseable for r in sub_results):
                return SymPyValidationResult(
                    parseable=True,
                    sympy_obj=[r.sympy_obj for r in sub_results],
                    normalized_latex=", ".join(r.normalized_latex for r in sub_results),
                )

    # Handle tuple/vector like `(1, 2, -1)`
    if (
        cleaned.startswith("(")
        and cleaned.endswith(")")
        and "," in cleaned
        and "=" not in cleaned
        and "\\begin{" not in cleaned
    ):
        inner = cleaned[1:-1].strip()
        if _has_balanced_delimiters(inner):
            items = [x.strip() for x in inner.split(",")]
            try:
                vec = sp.Matrix([_parse_scalar_expr(item) for item in items])
                return SymPyValidationResult(
                    parseable=True,
                    sympy_obj=vec,
                    normalized_latex=sp.latex(vec),
                )
            except Exception:
                pass

    # Handle equations / chained equalities (split on top-level `=`)
    if "=" in cleaned and not cleaned.startswith("\\begin{cases}"):
        eq_parts = [p.strip() for p in cleaned.split("=")]
        if any(not p for p in eq_parts):
            return SymPyValidationResult(
                parseable=False, error="Empty side in equality"
            )
        parsed_sides = [validate_latex_sympy(side) for side in eq_parts]
        if all(r.parseable for r in parsed_sides):
            if len(parsed_sides) == 2:
                lhs, rhs = parsed_sides[0].sympy_obj, parsed_sides[1].sympy_obj
                eq_obj = sp.Eq(lhs, rhs, evaluate=False) if isinstance(lhs, sp.Basic) and isinstance(rhs, sp.Basic) else (lhs, rhs)
            else:
                eq_obj = [r.sympy_obj for r in parsed_sides]
            return SymPyValidationResult(
                parseable=True,
                sympy_obj=eq_obj,
                normalized_latex=" = ".join(r.normalized_latex for r in parsed_sides),
            )
        first_err = next((r.error for r in parsed_sides if not r.parseable), "Parse error")
        return SymPyValidationResult(parseable=False, error=first_err)

    # Handle matrix expressions
    if "\\begin{" in cleaned:
        try:
            mat_obj = _parse_matrix_latex(cleaned)
            if mat_obj is not None:
                return SymPyValidationResult(
                    parseable=True,
                    sympy_obj=mat_obj,
                    normalized_latex=sp.latex(mat_obj),
                )
        except Exception as exc:
            return SymPyValidationResult(parseable=False, error=str(exc))

    # Handle \det(A) or \operatorname{rank}(A)
    rank_match = re.fullmatch(
        r"(?:\\operatorname\{rank\}|\\text\{rank\}|rank)\s*\(([a-zA-Z])\)", cleaned
    )
    if rank_match:
        sym = sp.Symbol(f"rank_{rank_match.group(1)}")
        return SymPyValidationResult(
            parseable=True, sympy_obj=sym, normalized_latex=cleaned
        )

    # Handle limits
    if cleaned.startswith("\\lim"):
        try:
            lim_obj = _parse_limit_latex(cleaned)
            if lim_obj is not None:
                return SymPyValidationResult(
                    parseable=True,
                    sympy_obj=lim_obj,
                    normalized_latex=sp.latex(lim_obj),
                )
        except Exception as exc:
            return SymPyValidationResult(parseable=False, error=str(exc))

    # Handle integrals
    if cleaned.startswith("\\int"):
        try:
            int_obj = _parse_integral_latex(cleaned)
            if int_obj is not None:
                return SymPyValidationResult(
                    parseable=True,
                    sympy_obj=int_obj,
                    normalized_latex=sp.latex(int_obj),
                )
        except Exception as exc:
            return SymPyValidationResult(parseable=False, error=str(exc))

    # Standard scalar expression via safe converter
    try:
        obj = _parse_scalar_expr(cleaned)
        return SymPyValidationResult(
            parseable=True,
            sympy_obj=obj,
            normalized_latex=sp.latex(obj),
        )
    except Exception as primary_exc:
        # Optional fallback to Package 2's safe_parser if available in repo
        pkg2_obj = _try_package2_parser(cleaned)
        if pkg2_obj is not None:
            return SymPyValidationResult(
                parseable=True,
                sympy_obj=pkg2_obj,
                normalized_latex=sp.latex(pkg2_obj),
            )
        return SymPyValidationResult(parseable=False, error=str(primary_exc))


def normalize_latex_for_string_compare(latex: str) -> str:
    """Produce a canonical whitespace-free LaTeX string for exact comparison."""
    s = strip_latex_wrappers(latex)
    s = s.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
    s = s.replace("\\bmatrix", "\\pmatrix")
    s = re.sub(r"\s+", "", s)
    return s


def _sympy_objects_equal(a: Any, b: Any) -> bool:
    """Check mathematical equivalence between two parsed SymPy objects."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_sympy_objects_equal(x, y) for x, y in zip(a, b))

    if isinstance(a, sp.MatrixBase) and isinstance(b, sp.MatrixBase):
        if a.shape != b.shape:
            return False
        diff = a - b
        return all(sp.simplify(entry) == 0 for entry in diff)

    if isinstance(a, sp.Eq) and isinstance(b, sp.Eq):
        # Either (lhs1 == lhs2 and rhs1 == rhs2) or (lhs1 - rhs1) proportional/equal
        if _sympy_objects_equal(a.lhs, b.lhs) and _sympy_objects_equal(a.rhs, b.rhs):
            return True
        if _sympy_objects_equal(a.lhs, b.rhs) and _sympy_objects_equal(a.rhs, b.lhs):
            return True
        try:
            return sp.simplify((a.lhs - a.rhs) - (b.lhs - b.rhs)) == 0
        except Exception:
            return False

    if isinstance(a, sp.Basic) and isinstance(b, sp.Basic):
        try:
            a_eval = a.doit() if hasattr(a, "doit") else a
            b_eval = b.doit() if hasattr(b, "doit") else b
            if a_eval == b_eval:
                return True
            diff = sp.simplify(a_eval - b_eval)
            return diff == 0
        except Exception:
            return str(a) == str(b)

    return a == b


def check_latex_equivalence(predicted_latex: str, expected_latex: str) -> tuple[bool, str]:
    """Compare OCR-predicted LaTeX against ground-truth LaTeX.

    Returns:
        (is_match, match_method) where match_method is one of:
        - "exact_normalized"
        - "sympy_equivalent"
        - "mismatch"
    """
    norm_pred = normalize_latex_for_string_compare(predicted_latex)
    norm_exp = normalize_latex_for_string_compare(expected_latex)
    if norm_pred and norm_pred == norm_exp:
        return True, "exact_normalized"

    res_pred = validate_latex_sympy(predicted_latex)
    res_exp = validate_latex_sympy(expected_latex)
    if res_pred.parseable and res_exp.parseable:
        if _sympy_objects_equal(res_pred.sympy_obj, res_exp.sympy_obj):
            return True, "sympy_equivalent"

    return False, "mismatch"
