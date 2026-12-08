"""SymPy-backed variant generator for Socra (Goi 2).

Generates Tier 2 & Tier 3 math problem variants from Goi 1 templates, validates
parameter constraints via SymPy without ``eval``/``exec``, and computes
simplified canonical LaTeX answers directly from ``answer_template_sympy``.
"""

from __future__ import annotations

import ast
import random
import re
from typing import Any

import sympy as sp
from sympy.core.relational import Relational

from .safe_parser import DNE

_PLACEHOLDER_RE = re.compile(r"\[\[([A-Za-z_][A-Za-z0-9_]*)\]\]")

_ALLOWED_SYMPY_FUNCS: dict[str, Any] = {
    "Eq": sp.Eq,
    "Ne": sp.Ne,
    "Gt": sp.Gt,
    "Lt": sp.Lt,
    "Ge": sp.Ge,
    "Le": sp.Le,
    "And": sp.And,
    "Or": sp.Or,
    "Not": sp.Not,
    "Rational": sp.Rational,
    "Integer": sp.Integer,
    "Matrix": sp.Matrix,
    "exp": sp.exp,
    "log": sp.log,
    "ln": sp.log,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sqrt": sp.sqrt,
    "Abs": sp.Abs,
    "Tuple": sp.Tuple,
}

_ALLOWED_SYMPY_CONSTS: dict[str, Any] = {
    "oo": sp.oo,
    "pi": sp.pi,
    "E": sp.E,
    "I": sp.I,
    "DNE": DNE,
    "True": sp.S.true,
    "False": sp.S.false,
}


# ---------------------------------------------------------------------------
# Safe AST-based SymPy expression evaluator (zero eval/exec)
# ---------------------------------------------------------------------------

def _eval_ast_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env)

    if isinstance(node, ast.Constant):
        val = node.value
        if isinstance(val, bool):
            return sp.S.true if val else sp.S.false
        if isinstance(val, int):
            return sp.Integer(val)
        if isinstance(val, float):
            return sp.Rational(str(val))
        raise ValueError(f"Unsupported constant in SymPy template: {val!r}")

    if isinstance(node, ast.Name):
        name = node.id
        if name in env:
            return env[name]
        if name in _ALLOWED_SYMPY_CONSTS:
            return _ALLOWED_SYMPY_CONSTS[name]
        return sp.Symbol(name)

    if isinstance(node, ast.UnaryOp):
        operand = _eval_ast_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")

    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, env)
        right = _eval_ast_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left ** right
        raise ValueError(f"Unsupported binary operator: {type(node.op).__name__}")

    if isinstance(node, ast.Tuple):
        return tuple(_eval_ast_node(el, env) for el in node.elts)

    if isinstance(node, ast.List):
        return [_eval_ast_node(el, env) for el in node.elts]

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only direct SymPy function calls are allowed")
        func_name = node.func.id
        if func_name not in _ALLOWED_SYMPY_FUNCS:
            raise ValueError(f"Disallowed function in SymPy template: {func_name!r}")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in SymPy template calls")
        args = [_eval_ast_node(arg, env) for arg in node.args]
        return _ALLOWED_SYMPY_FUNCS[func_name](*args)

    raise ValueError(f"Unsupported AST construct in SymPy template: {type(node).__name__}")


def eval_sympy_template(expr_str: str, param_values: dict[str, int | float]) -> Any:
    """Safely evaluate a SymPy template string with concrete parameter values."""
    if not isinstance(expr_str, str) or not expr_str.strip():
        raise ValueError("SymPy template expression must be a non-empty string")
    env: dict[str, Any] = {}
    for k, v in param_values.items():
        if isinstance(v, int) and not isinstance(v, bool):
            env[k] = sp.Integer(v)
        elif isinstance(v, float):
            env[k] = sp.Rational(str(v))
        else:
            env[k] = v
    tree = ast.parse(expr_str.strip(), mode="eval")
    return _eval_ast_node(tree, env)


# ---------------------------------------------------------------------------
# Constraint checking & LaTeX rendering
# ---------------------------------------------------------------------------

def check_constraints(
    constraints: list[str], param_values: dict[str, int | float]
) -> bool:
    """Return True iff every SymPy constraint in ``constraints`` evaluates to True."""
    for cond_str in constraints:
        res = eval_sympy_template(cond_str, param_values)
        if res is sp.S.true or res is True:
            continue
        if res is sp.S.false or res is False:
            return False
        simplified = sp.simplify(res)
        if simplified is not sp.S.true and simplified is not True:
            return False
    return True


def _render_scalar_latex(expr: Any) -> str:
    if expr is DNE:
        return r"\text{DNE}"
    if expr == sp.oo:
        return r"+\infty"
    if expr == -sp.oo:
        return r"-\infty"
    simplified = sp.simplify(expr)
    return sp.latex(simplified, ln_notation=True)


def render_answer_latex(expr: Any, check_type: str | None = None) -> str:
    """Render a simplified SymPy expression/matrix/tuple/relation as canonical LaTeX."""
    if expr is DNE:
        return r"\text{DNE}"
    if expr == sp.oo:
        return r"+\infty"
    if expr == -sp.oo:
        return r"-\infty"

    if isinstance(expr, sp.MatrixBase):
        simplified = expr.applyfunc(sp.simplify)
        return sp.latex(simplified, mat_delim="", mat_str="pmatrix", ln_notation=True)

    if isinstance(expr, (tuple, sp.Tuple)):
        rendered_items = [_render_scalar_latex(el) for el in expr]
        return "(" + ", ".join(rendered_items) + ")"

    if isinstance(expr, Relational):
        lhs = sp.simplify(expr.lhs)
        rhs = sp.simplify(expr.rhs)
        rel = type(expr)(lhs, rhs, evaluate=False)
        return sp.latex(rel, ln_notation=True)

    if isinstance(expr, sp.Expr):
        simplified = sp.simplify(expr)
        rendered = sp.latex(simplified, ln_notation=True)
        if check_type == "antiderivative" and sp.Symbol("C") not in simplified.free_symbols:
            rendered = f"{rendered} + C"
        return rendered

    return sp.latex(expr, ln_notation=True)


def render_prompt_latex(prompt_template: str, param_values: dict[str, Any]) -> str:
    """Substitute ``[[param]]`` placeholders in ``prompt_template``."""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in param_values:
            raise ValueError(f"Missing parameter {key!r} for prompt placeholder")
        return str(param_values[key])

    rendered = _PLACEHOLDER_RE.sub(_replace, prompt_template)
    leftover = _PLACEHOLDER_RE.findall(rendered)
    if leftover:
        raise ValueError(f"Unresolved placeholders remaining: {leftover}")
    return rendered


# ---------------------------------------------------------------------------
# Parameter sampling & template instantiation
# ---------------------------------------------------------------------------

def _sample_once(params_spec: dict[str, Any], rng: random.Random) -> dict[str, int]:
    sampled: dict[str, int] = {}
    for name, spec in params_spec.items():
        ptype = spec.get("type", "integer")
        if "values" in spec:
            sampled[name] = rng.choice(list(spec["values"]))
        elif ptype == "integer":
            lo = int(spec["min"])
            hi = int(spec["max"])
            if lo > hi:
                raise ValueError(f"Invalid range for parameter {name!r}: [{lo}, {hi}]")
            sampled[name] = rng.randint(lo, hi)
        else:
            raise ValueError(f"Unsupported parameter type {ptype!r} for {name!r}")
    return sampled


def instantiate_template(
    problem_dict: dict[str, Any],
    template: dict[str, Any],
    param_values: dict[str, int],
) -> dict[str, Any]:
    """Build a concrete variant dictionary from a template and concrete parameter values."""
    constraints = template.get("constraints", [])
    if constraints and not check_constraints(constraints, param_values):
        raise ValueError(
            f"Parameters {param_values} violate constraints for {template.get('template_id')}"
        )

    prompt_latex = render_prompt_latex(template["prompt_template_latex"], param_values)
    check_type = template.get("check_type", problem_dict.get("check_type"))
    sympy_expr = eval_sympy_template(template["answer_template_sympy"], param_values)
    expected_answer_latex = render_answer_latex(sympy_expr, check_type=check_type)

    if isinstance(sympy_expr, sp.MatrixBase):
        simplified_sympy = sympy_expr.applyfunc(sp.simplify)
    elif isinstance(sympy_expr, (tuple, sp.Tuple)):
        simplified_sympy = tuple(sp.simplify(el) for el in sympy_expr)
    elif isinstance(sympy_expr, Relational):
        simplified_sympy = type(sympy_expr)(
            sp.simplify(sympy_expr.lhs), sp.simplify(sympy_expr.rhs), evaluate=False
        )
    elif isinstance(sympy_expr, sp.Expr):
        simplified_sympy = sp.simplify(sympy_expr)
    else:
        simplified_sympy = sympy_expr

    return {
        "problem_id": problem_dict.get("problem_id"),
        "template_id": template.get("template_id"),
        "subject": problem_dict.get("subject"),
        "tier": template.get("tier"),
        "change_type": template.get("change_type"),
        "prompt_latex": prompt_latex,
        "expected_answer_latex": expected_answer_latex,
        "expected_answer_sympy": str(simplified_sympy),
        "check_type": check_type,
        "params": dict(param_values),
    }


def generate_variant(
    problem_dict: dict[str, Any],
    tier: int | None = None,
    template_id: str | None = None,
    seed: int | None = None,
    max_attempts: int = 50,
) -> dict[str, Any]:
    """Generate a valid problem variant from a Goi 1 ``problem_dict``.

    Supports both Tier 2 (``tier=2``) and Tier 3 (``tier=3``) templates, as well
    as fixed templates with empty ``params: {}``.

    Args:
        problem_dict: Problem dictionary from ``problems_calculus.json`` or
            ``problems_algebra.json``.
        tier: Optional tier filter (``2`` or ``3``). If ``None``, samples from
            all available ``variant_templates``.
        template_id: Optional specific template ID (e.g. ``"CALC_05_V3"``).
        seed: Optional RNG seed for deterministic generation.
        max_attempts: Maximum random sampling attempts to satisfy ``constraints``.

    Returns:
        dict containing ``problem_id``, ``template_id``, ``subject``, ``tier``,
        ``change_type``, ``prompt_latex``, ``expected_answer_latex``,
        ``expected_answer_sympy``, ``check_type``, ``params``, and ``attempts``.
    """
    templates = problem_dict.get("variant_templates")
    if not templates:
        raise ValueError(
            f"Problem {problem_dict.get('problem_id')!r} has no variant_templates"
        )

    candidates = list(templates)
    if template_id is not None:
        candidates = [t for t in candidates if t.get("template_id") == template_id]
        if not candidates:
            raise ValueError(
                f"Template {template_id!r} not found in problem {problem_dict.get('problem_id')!r}"
            )
    elif tier is not None:
        candidates = [t for t in candidates if t.get("tier") == tier]
        if not candidates:
            raise ValueError(
                f"No variant template with tier={tier} found in problem {problem_dict.get('problem_id')!r}"
            )

    rng = random.Random(seed) if seed is not None else random.Random()
    template = rng.choice(candidates)

    params_spec = template.get("params") or {}
    constraints = template.get("constraints") or []

    # Fixed template (no parameters to sample)
    if not params_spec:
        variant = instantiate_template(problem_dict, template, {})
        variant["attempts"] = 1
        return variant

    if max_attempts < 1:
        max_attempts = 1

    for attempt in range(1, max_attempts + 1):
        sampled = _sample_once(params_spec, rng)
        if check_constraints(constraints, sampled):
            variant = instantiate_template(problem_dict, template, sampled)
            variant["attempts"] = attempt
            return variant

    raise ValueError(
        f"Failed to sample valid parameters for template {template.get('template_id')!r} "
        f"within {max_attempts} attempts"
    )
