"""Safe LaTeX-to-SymPy parser for Socra (Goi 2).

Pure Python recursive-descent parser with strict input validation, zero
``eval``/``exec`` usage, and bounded execution time (< 1.5s).
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Any

import sympy as sp
from sympy.core.relational import Relational

# ---------------------------------------------------------------------------
# Public constants & structured AST / sentinel types
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT_SECONDS: float = 1.4
MAX_TIMEOUT_SECONDS: float = 1.45
MAX_INPUT_LENGTH: int = 2000
MAX_TOKENS: int = 1000
MAX_RECURSION_DEPTH: int = 40
MAX_MATRIX_DIM: int = 20
MAX_INT_EXPONENT: int = 200


class LatexParseError(ValueError):
    """Raised internally when a LaTeX string cannot be safely parsed."""


class _DNESentinel:
    """Singleton representing 'Does Not Exist' (limit does not exist)."""

    _instance: "_DNESentinel | None" = None

    def __new__(cls) -> "_DNESentinel":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "DNE"

    def __str__(self) -> str:
        return "DNE"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _DNESentinel)

    def __hash__(self) -> int:
        return hash("SOCRA_DNE_SENTINEL")


DNE = _DNESentinel()


@dataclass(frozen=True)
class MembershipCondition:
    """Represents a set-membership condition such as ``m \\in \\mathbb{R} \\setminus \\{2\\}``."""

    variable: sp.Symbol
    set_expr: sp.Set
    negated: bool = False


@dataclass(frozen=True)
class CompoundCondition:
    """Represents logical combination (AND / OR) of conditions."""

    op: str  # "and" | "or"
    operands: tuple[Any, ...]


@dataclass(frozen=True)
class VectorBasis:
    """Represents a family/set of vectors (e.g. a basis of a nullspace)."""

    vectors: tuple[sp.Matrix, ...]


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    pos: int
    had_space_before: bool = False


_ALLOWED_TEXT_VALUES = {"DNE"}
_ALLOWED_MATHRM_VALUES = {"e", "E", "d", "i", "DNE", "T"}
_ALLOWED_OPERATORS = {
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan",
    "sinh", "cosh", "tanh",
    "ln", "log", "exp",
}

_GREEK_LETTERS = {
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon",
    "zeta", "eta", "theta", "vartheta", "iota", "kappa",
    "lambda", "mu", "nu", "xi", "rho", "sigma", "tau",
    "upsilon", "phi", "varphi", "chi", "psi", "omega",
    "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi",
    "Sigma", "Phi", "Psi", "Omega",
}

_SPACE_COMMANDS = {
    ",", ";", ":", "!", " ", "quad", "qquad", "enspace", "thinspace",
    "medspace", "thickspace", "displaystyle", "textstyle", "scriptstyle",
    "limits", "nolimits",
}

_SIZE_COMMANDS = {
    "big", "Big", "bigg", "Bigg",
    "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr",
    "bigm", "Bigm", "biggm", "Biggm",
}

_MATRIX_ENVS = {"pmatrix", "bmatrix", "matrix", "smallmatrix", "Bmatrix"}

_UNICODE_REPLACEMENTS = {
    "\u2212": "-",          # minus sign −
    "\u00d7": r" \times ",  # ×
    "\u00b7": r" \cdot ",   # ·
    "\u00f7": r" \div ",    # ÷
    "\u2260": r" \neq ",    # ≠
    "\u2264": r" \leq ",    # ≤
    "\u2265": r" \geq ",    # ≥
    "\u221e": r" \infty ",  # ∞
    "\u03c0": r" \pi ",     # π
    "\u2208": r" \in ",     # ∈
    "\u2209": r" \notin ",  # ∉
    "\u2216": r" \setminus ",  # ∖
    "\u211d": r" \mathbb{R} ",  # ℝ
    "\u222a": r" \cup ",    # ∪
    "\u2229": r" \cap ",    # ∩
    "\u2205": r" \emptyset ",  # ∅
}


def _has_unescaped_percent(s: str) -> bool:
    """Return True if ``s`` contains any unescaped LaTeX comment character ``%``."""
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "%":
            # Count immediately preceding backslashes
            bs = 0
            j = i - 1
            while j >= 0 and s[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                return True
        i += 1
    return False


def _strip_outer_math_delimiters(s: str) -> str:
    """Strip a single matching outer pair of $...$, $$...$$, \\(...\\), or \\[...\\]."""
    s = s.strip()
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4:
        return s[2:-2].strip()
    if s.startswith("$") and s.endswith("$") and len(s) >= 2:
        inner = s[1:-1]
        if "$" not in inner:
            return inner.strip()
    if s.startswith(r"\(") and s.endswith(r"\)") and len(s) >= 4:
        return s[2:-2].strip()
    if s.startswith(r"\[") and s.endswith(r"\]") and len(s) >= 4:
        return s[2:-2].strip()
    return s


def _read_braced_group(s: str, start: int) -> tuple[str, int]:
    """Read a balanced ``{...}`` group starting at ``start`` (after skipping whitespace)."""
    n = len(s)
    i = start
    while i < n and s[i].isspace():
        i += 1
    if i >= n or s[i] != "{":
        raise LatexParseError(f"Expected '{{' at position {i}")
    depth = 1
    i += 1
    content_start = i
    while i < n and depth > 0:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[content_start:i], i + 1
        i += 1
    raise LatexParseError("Unclosed '{' group")


def _tokenize(raw: str, deadline: float) -> list[Token]:
    if not isinstance(raw, str):
        raise LatexParseError("Input must be a string")
    if len(raw) > MAX_INPUT_LENGTH:
        raise LatexParseError(f"Input exceeds maximum length ({MAX_INPUT_LENGTH})")

    # CRITICAL SECURITY CHECK (EDGE_38): Reject LaTeX comment '%' BEFORE any stripping/parsing.
    if _has_unescaped_percent(raw):
        raise LatexParseError("LaTeX comments ('%') are not allowed")

    s = _strip_outer_math_delimiters(raw)
    if not s:
        raise LatexParseError("Empty LaTeX input")

    # Normalize allowed Unicode math characters; reject all other non-ASCII characters.
    normalized_chars: list[str] = []
    for ch in s:
        if ord(ch) < 128:
            normalized_chars.append(ch)
        elif ch in _UNICODE_REPLACEMENTS:
            normalized_chars.append(_UNICODE_REPLACEMENTS[ch])
        else:
            raise LatexParseError(f"Disallowed non-ASCII character: {ch!r}")
    s = "".join(normalized_chars)

    tokens: list[Token] = []
    n = len(s)
    i = 0
    had_space = False

    while i < n:
        if time.perf_counter() > deadline:
            raise LatexParseError("Parsing timed out during tokenization")
        if len(tokens) > MAX_TOKENS:
            raise LatexParseError("Input expression has too many tokens")

        ch = s[i]

        # Whitespace or LaTeX non-breaking space '~'
        if ch.isspace() or ch == "~":
            had_space = True
            i += 1
            continue

        # Backslash commands
        if ch == "\\":
            if i + 1 >= n:
                raise LatexParseError(f"Trailing backslash at position {i}")
            nxt = s[i + 1]

            # Matrix row break \\
            if nxt == "\\":
                tokens.append(Token("ROWSEP", r"\\", i, had_space))
                had_space = False
                i += 2
                continue

            # Escaped braces \{ and \}
            if nxt == "{":
                tokens.append(Token("LSET", r"\{", i, had_space))
                had_space = False
                i += 2
                continue
            if nxt == "}":
                tokens.append(Token("RSET", r"\}", i, had_space))
                had_space = False
                i += 2
                continue

            # Single-character spacing commands: \, \; \: \! \
            if nxt in {",", ";", ":", "!", " "}:
                had_space = True
                i += 2
                continue

            # Escaped pipe \|
            if nxt == "|":
                raise LatexParseError("Unsupported command '\\|'")

            # Alphabetic command name
            if nxt.isalpha():
                j = i + 1
                while j < n and s[j].isalpha():
                    j += 1
                cmd = s[i + 1 : j]

                # Spacing / display commands
                if cmd in _SPACE_COMMANDS:
                    had_space = True
                    i = j
                    continue

                # Size modifiers (\big, \Big, ...)
                if cmd in _SIZE_COMMANDS:
                    i = j
                    continue

                # \left / \right
                if cmd == "left":
                    tokens.append(Token("LEFT", r"\left", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "right":
                    tokens.append(Token("RIGHT", r"\right", i, had_space))
                    had_space = False
                    i = j
                    continue

                # \text{...} - strict whitelist ONLY ("DNE")
                if cmd == "text":
                    content, next_idx = _read_braced_group(s, j)
                    cleaned = content.strip()
                    if cleaned.upper() in _ALLOWED_TEXT_VALUES:
                        tokens.append(Token("DNE", "DNE", i, had_space))
                        had_space = False
                        i = next_idx
                        continue
                    raise LatexParseError(
                        f"Disallowed text inside \\text{{...}}: {cleaned!r}"
                    )

                # \mathrm{...} - strict whitelist
                if cmd == "mathrm":
                    content, next_idx = _read_braced_group(s, j)
                    cleaned = content.strip()
                    if cleaned not in _ALLOWED_MATHRM_VALUES:
                        raise LatexParseError(
                            f"Disallowed content inside \\mathrm{{...}}: {cleaned!r}"
                        )
                    if cleaned == "DNE":
                        tokens.append(Token("DNE", "DNE", i, had_space))
                    elif cleaned == "e":
                        tokens.append(Token("CONST_E", "e", i, had_space))
                    else:
                        tokens.append(Token("IDENT", cleaned, i, had_space))
                    had_space = False
                    i = next_idx
                    continue

                # \operatorname{...} - strict whitelist
                if cmd == "operatorname":
                    content, next_idx = _read_braced_group(s, j)
                    cleaned = content.strip()
                    if cleaned not in _ALLOWED_OPERATORS:
                        raise LatexParseError(
                            f"Disallowed operator inside \\operatorname{{...}}: {cleaned!r}"
                        )
                    tokens.append(Token("FUNC", cleaned, i, had_space))
                    had_space = False
                    i = next_idx
                    continue

                # \mathbb{R} or \mathbb R
                if cmd == "mathbb":
                    k = j
                    while k < n and s[k].isspace():
                        k += 1
                    if k < n and s[k] == "{":
                        content, next_idx = _read_braced_group(s, k)
                        bb = content.strip()
                    elif k < n and s[k].isalpha():
                        bb = s[k]
                        next_idx = k + 1
                    else:
                        raise LatexParseError("Expected argument after \\mathbb")
                    if bb == "R":
                        tokens.append(Token("REALS", "R", i, had_space))
                        had_space = False
                        i = next_idx
                        continue
                    raise LatexParseError(f"Unsupported \\mathbb set: {bb!r}")

                # \begin{env} / \end{env}
                if cmd in {"begin", "end"}:
                    env, next_idx = _read_braced_group(s, j)
                    env = env.strip()
                    if env not in _MATRIX_ENVS:
                        raise LatexParseError(f"Unsupported LaTeX environment: {env!r}")
                    tok_kind = "BEGIN_ENV" if cmd == "begin" else "END_ENV"
                    tokens.append(Token(tok_kind, env, i, had_space))
                    had_space = False
                    i = next_idx
                    continue

                # Fractions
                if cmd in {"frac", "dfrac", "tfrac"}:
                    tokens.append(Token("FRAC", cmd, i, had_space))
                    had_space = False
                    i = j
                    continue

                # Square root
                if cmd == "sqrt":
                    tokens.append(Token("SQRT", "sqrt", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Standard math functions
                if cmd in _ALLOWED_OPERATORS:
                    tokens.append(Token("FUNC", cmd, i, had_space))
                    had_space = False
                    i = j
                    continue

                # Constants
                if cmd == "infty":
                    tokens.append(Token("INF", "oo", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "pi":
                    tokens.append(Token("CONST_PI", "pi", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd in {"emptyset", "varnothing"}:
                    tokens.append(Token("EMPTYSET", "emptyset", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Arithmetic operators
                if cmd in {"cdot", "times", "ast"}:
                    tokens.append(Token("MUL", cmd, i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "div":
                    tokens.append(Token("DIV", cmd, i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "top":
                    tokens.append(Token("IDENT", "T", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Relations
                if cmd in {"neq", "ne"}:
                    tokens.append(Token("REL", "!=", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd in {"leq", "le"}:
                    tokens.append(Token("REL", "<=", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd in {"geq", "ge"}:
                    tokens.append(Token("REL", ">=", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "in":
                    tokens.append(Token("IN", "in", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "notin":
                    tokens.append(Token("NOTIN", "notin", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Set & logical operators
                if cmd in {"setminus", "smallsetminus"}:
                    tokens.append(Token("SETMINUS", "setminus", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "cup":
                    tokens.append(Token("UNION", "cup", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd == "cap":
                    tokens.append(Token("INTERSECT", "cap", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd in {"lor", "vee"}:
                    tokens.append(Token("OR", "or", i, had_space))
                    had_space = False
                    i = j
                    continue
                if cmd in {"land", "wedge"}:
                    tokens.append(Token("AND", "and", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Matrix row separator alias
                if cmd == "cr":
                    tokens.append(Token("ROWSEP", r"\cr", i, had_space))
                    had_space = False
                    i = j
                    continue

                # Greek letters
                if cmd in _GREEK_LETTERS:
                    tokens.append(Token("IDENT", cmd, i, had_space))
                    had_space = False
                    i = j
                    continue

                # Any other LaTeX command is explicitly rejected
                raise LatexParseError(f"Unsupported LaTeX command: \\{cmd}")

            raise LatexParseError(f"Invalid escape sequence: \\{nxt}")

        # Numbers (integers and exact decimals)
        if ch.isdigit() or (ch == "." and i + 1 < n and s[i + 1].isdigit()):
            j = i
            dot_count = 0
            while j < n and (s[j].isdigit() or s[j] == "."):
                if s[j] == ".":
                    dot_count += 1
                    if dot_count > 1:
                        raise LatexParseError(f"Malformed number at position {i}")
                j += 1
            num_str = s[i:j]
            if num_str == ".":
                raise LatexParseError(f"Unexpected '.' at position {i}")
            tokens.append(Token("NUMBER", num_str, i, had_space))
            had_space = False
            i = j
            continue

        # Alphabetic runs
        if ch.isalpha():
            j = i
            while j < n and s[j].isalpha():
                j += 1
            word = s[i:j]
            if word == "DNE":
                tokens.append(Token("DNE", "DNE", i, had_space))
            elif word in _ALLOWED_OPERATORS and (
                j < n and (s[j] in "([{" or s[j].isspace())
            ):
                tokens.append(Token("FUNC", word, i, had_space))
            elif len(word) <= 2:
                # Split 1-2 letter variable products (e.g. 'ax', 'xy', 'xe')
                first = True
                for idx_offset, letter in enumerate(word):
                    sp_flag = had_space if first else False
                    first = False
                    if letter == "e":
                        tokens.append(Token("CONST_E", "e", i + idx_offset, sp_flag))
                    else:
                        tokens.append(Token("IDENT", letter, i + idx_offset, sp_flag))
            else:
                raise LatexParseError(f"Unrecognized identifier or text: {word!r}")
            had_space = False
            i = j
            continue

        # Two-character relational operators
        if s[i : i + 2] in {"!=", "<=", ">="}:
            tokens.append(Token("REL", s[i : i + 2], i, had_space))
            had_space = False
            i += 2
            continue

        # Single-character operators and delimiters
        single_map = {
            "+": "PLUS",
            "-": "MINUS",
            "*": "MUL",
            "/": "DIV",
            "^": "CARET",
            "_": "UNDERSCORE",
            "(": "LPAREN",
            ")": "RPAREN",
            "[": "LBRACK",
            "]": "RBRACK",
            "{": "LBRACE",
            "}": "RBRACE",
            "|": "PIPE",
            ",": "COMMA",
            "&": "AMP",
            "=": "REL",
            "<": "REL",
            ">": "REL",
        }
        if ch in single_map:
            tokens.append(Token(single_map[ch], ch, i, had_space))
            had_space = False
            i += 1
            continue

        raise LatexParseError(f"Unexpected character {ch!r} at position {i}")

    tokens.append(Token("EOF", "", n, False))
    return tokens


# ---------------------------------------------------------------------------
# Recursive-Descent Parser
# ---------------------------------------------------------------------------

def _safe_pow(base: Any, exp: Any) -> Any:
    """Compute ``base ** exp`` safely with magnitude guards against DoS."""
    if isinstance(base, sp.MatrixBase):
        if isinstance(exp, sp.Symbol) and exp.name == "T":
            return base.T
        if isinstance(exp, sp.Integer):
            ival = int(exp)
            if abs(ival) > 50:
                raise LatexParseError("Matrix exponent too large")
            return base ** ival
        raise LatexParseError("Unsupported matrix exponent")

    if isinstance(exp, sp.Integer):
        ival = int(exp)
        if abs(ival) > MAX_INT_EXPONENT:
            raise LatexParseError("Integer exponent exceeds safety limit")
        if isinstance(base, sp.Integer) and abs(int(base)) > 10**6 and abs(ival) > 10:
            raise LatexParseError("Power magnitude exceeds safety limit")
    elif isinstance(exp, sp.Rational):
        if abs(int(exp.p)) > MAX_INT_EXPONENT or abs(int(exp.q)) > MAX_INT_EXPONENT:
            raise LatexParseError("Rational exponent exceeds safety limit")

    if base is sp.E:
        return sp.exp(exp)
    return base ** exp


def _apply_func(name: str, arg: Any) -> sp.Expr:
    if isinstance(arg, (sp.MatrixBase, sp.Tuple, sp.Set, VectorBasis, MembershipCondition)):
        raise LatexParseError(f"Cannot apply function {name} to non-scalar argument")
    if arg is DNE:
        raise LatexParseError(f"Cannot apply function {name} to DNE")
    func_map = {
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "cot": sp.cot,
        "sec": sp.sec,
        "csc": sp.csc,
        "arcsin": sp.asin,
        "arccos": sp.acos,
        "arctan": sp.atan,
        "sinh": sp.sinh,
        "cosh": sp.cosh,
        "tanh": sp.tanh,
        "ln": sp.log,
        "log": sp.log,
        "exp": sp.exp,
    }
    return func_map[name](arg)


class _LatexParser:
    def __init__(self, tokens: list[Token], deadline: float) -> None:
        self.tokens = tokens
        self.pos = 0
        self.deadline = deadline
        self.depth = 0
        self.node_count = 0

    def _check_budget(self) -> None:
        if time.perf_counter() > self.deadline:
            raise LatexParseError("Parsing timed out")
        self.node_count += 1
        if self.node_count > MAX_TOKENS * 4:
            raise LatexParseError("Expression complexity limit exceeded")

    def _enter(self) -> None:
        self._check_budget()
        self.depth += 1
        if self.depth > MAX_RECURSION_DEPTH:
            raise LatexParseError("Maximum nesting depth exceeded")

    def _exit(self) -> None:
        self.depth -= 1

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if tok.kind != "EOF":
            self.pos += 1
        return tok

    def expect(self, kind: str, value: str | None = None) -> Token:
        tok = self.peek()
        if tok.kind != kind or (value is not None and tok.value != value):
            raise LatexParseError(
                f"Expected {kind}"
                + (f" ({value})" if value else "")
                + f", got {tok.kind} ({tok.value!r}) at pos {tok.pos}"
            )
        return self.advance()

    # -- Entry point ---------------------------------------------------------

    def parse(self) -> Any:
        result = self._parse_logical_or()
        # Allow top-level comma-separated vectors (e.g. "(-2, 1, 0, 0), (-2, 0, -1, 1)")
        if self.peek().kind == "COMMA" and isinstance(result, sp.Tuple):
            vectors = [result]
            while self.peek().kind == "COMMA":
                self.advance()
                nxt = self._parse_logical_or()
                if not isinstance(nxt, sp.Tuple):
                    raise LatexParseError("Unexpected top-level comma")
                vectors.append(nxt)
            result = self._tuples_to_basis(vectors)

        if self.peek().kind != "EOF":
            tok = self.peek()
            raise LatexParseError(
                f"Unexpected trailing token {tok.value!r} at position {tok.pos}"
            )
        return result

    # -- Logical & relational expressions -----------------------------------

    def _parse_logical_or(self) -> Any:
        self._enter()
        try:
            left = self._parse_logical_and()
            if self.peek().kind == "OR":
                ops = [left]
                while self.peek().kind == "OR":
                    self.advance()
                    ops.append(self._parse_logical_and())
                return CompoundCondition("or", tuple(ops))
            return left
        finally:
            self._exit()

    def _parse_logical_and(self) -> Any:
        self._enter()
        try:
            left = self._parse_relation()
            if self.peek().kind == "AND":
                ops = [left]
                while self.peek().kind == "AND":
                    self.advance()
                    ops.append(self._parse_relation())
                return CompoundCondition("and", tuple(ops))
            return left
        finally:
            self._exit()

    def _parse_relation(self) -> Any:
        self._enter()
        try:
            # Check if starting directly with a set expression like \mathbb{R} \setminus \{2\}
            if self._looks_like_set_start():
                return self._parse_set_expr()

            left = self._parse_additive()
            tok = self.peek()

            # Set membership: m \in S or m \notin S
            if tok.kind in {"IN", "NOTIN"}:
                if not isinstance(left, sp.Symbol):
                    raise LatexParseError("Left-hand side of \\in must be a variable symbol")
                negated = tok.kind == "NOTIN"
                self.advance()
                rhs_set = self._parse_set_expr()
                return MembershipCondition(left, rhs_set, negated=negated)

            # Relational comparison: =, \neq, <, >, \le, \ge (supports chained a < x < b)
            if tok.kind == "REL":
                rels: list[Any] = []
                cur_left = left
                while self.peek().kind == "REL":
                    op_val = self.advance().value
                    cur_right = self._parse_additive()
                    rels.append(self._build_relation(op_val, cur_left, cur_right))
                    cur_left = cur_right
                if len(rels) == 1:
                    return rels[0]
                return CompoundCondition("and", tuple(rels))

            # Set operations on a set parsed as additive (e.g. \{1, 2\} \cup \{3\})
            if tok.kind in {"SETMINUS", "UNION", "INTERSECT"}:
                return self._continue_set_expr(left)

            return left
        finally:
            self._exit()

    def _build_relation(self, op: str, lhs: Any, rhs: Any) -> Any:
        for side in (lhs, rhs):
            if isinstance(side, (sp.MatrixBase, sp.Tuple, sp.Set, VectorBasis, MembershipCondition)):
                raise LatexParseError("Relational comparison requires scalar expressions")
            if side is DNE:
                raise LatexParseError("Cannot compare DNE with relational operator")
        if op == "=":
            return sp.Eq(lhs, rhs, evaluate=False)
        if op == "!=":
            return sp.Ne(lhs, rhs, evaluate=False)
        if op == "<":
            return sp.StrictLessThan(lhs, rhs, evaluate=False)
        if op == ">":
            return sp.StrictGreaterThan(lhs, rhs, evaluate=False)
        if op == "<=":
            return sp.LessThan(lhs, rhs, evaluate=False)
        if op == ">=":
            return sp.GreaterThan(lhs, rhs, evaluate=False)
        raise LatexParseError(f"Unknown relational operator: {op!r}")

    # -- Set expressions ----------------------------------------------------

    def _looks_like_set_start(self) -> bool:
        tok = self.peek()
        return tok.kind in {"REALS", "EMPTYSET"}

    def _parse_set_expr(self) -> sp.Set:
        self._enter()
        try:
            left = self._parse_set_term()
            return self._continue_set_expr(left)
        finally:
            self._exit()

    def _continue_set_expr(self, left: Any) -> sp.Set:
        if isinstance(left, sp.Tuple) and len(left) == 2:
            left = sp.Interval.open(left[0], left[1])
        if not isinstance(left, sp.Set):
            raise LatexParseError("Expected a set expression")
        cur: sp.Set = left
        while self.peek().kind in {"SETMINUS", "UNION", "INTERSECT", "MINUS"}:
            op = self.advance().kind
            right = self._parse_set_term()
            if op in {"SETMINUS", "MINUS"}:
                cur = sp.Complement(cur, right)
            elif op == "UNION":
                cur = sp.Union(cur, right)
            elif op == "INTERSECT":
                cur = sp.Intersection(cur, right)
        return cur

    def _parse_set_term(self) -> sp.Set:
        self._enter()
        try:
            tok = self.peek()
            if tok.kind == "REALS":
                self.advance()
                return sp.S.Reals
            if tok.kind == "EMPTYSET":
                self.advance()
                return sp.S.EmptySet
            if tok.kind == "IDENT" and tok.value == "R":
                self.advance()
                return sp.S.Reals

            # Handle optional \left before delimiter
            has_left = False
            if tok.kind == "LEFT":
                has_left = True
                self.advance()
                tok = self.peek()

            # Finite set \{ ... \}
            if tok.kind == "LSET":
                self.advance()
                elems: list[Any] = []
                if not self._is_set_close(has_left):
                    elems.append(self._parse_additive())
                    while self.peek().kind == "COMMA":
                        self.advance()
                        elems.append(self._parse_additive())
                self._consume_set_close(has_left)
                return sp.FiniteSet(*elems)

            # Interval: (a, b), [a, b], (a, b], [a, b)
            if tok.kind in {"LPAREN", "LBRACK"}:
                left_open = tok.kind == "LPAREN"
                self.advance()
                a = self._parse_additive()
                if self.peek().kind != "COMMA":
                    raise LatexParseError("Expected ',' in interval expression")
                self.advance()
                b = self._parse_additive()
                if has_left:
                    self.expect("RIGHT")
                close_tok = self.peek()
                if close_tok.kind not in {"RPAREN", "RBRACK"}:
                    raise LatexParseError("Expected ')' or ']' closing interval")
                right_open = close_tok.kind == "RPAREN"
                self.advance()
                return sp.Interval(a, b, left_open=left_open, right_open=right_open)

            raise LatexParseError(f"Expected set expression, got {tok.value!r}")
        finally:
            self._exit()

    def _is_set_close(self, has_left: bool) -> bool:
        if has_left:
            return self.peek().kind == "RIGHT" and self.peek(1).kind == "RSET"
        return self.peek().kind == "RSET"

    def _consume_set_close(self, has_left: bool) -> None:
        if has_left:
            self.expect("RIGHT")
        self.expect("RSET")

    # -- Arithmetic expressions ---------------------------------------------

    def _parse_additive(self) -> Any:
        self._enter()
        try:
            left = self._parse_multiplicative()
            while self.peek().kind in {"PLUS", "MINUS"}:
                op = self.advance().kind
                right = self._parse_multiplicative()
                if isinstance(left, sp.Set) or isinstance(right, sp.Set):
                    if op == "MINUS" and isinstance(left, sp.Set) and isinstance(right, sp.Set):
                        left = sp.Complement(left, right)
                        continue
                    raise LatexParseError("Cannot add/subtract non-compatible set expressions")
                if left is DNE or right is DNE:
                    raise LatexParseError("Cannot perform arithmetic on DNE")
                if op == "PLUS":
                    left = left + right
                else:
                    left = left - right
            return left
        finally:
            self._exit()

    def _can_start_implicit_factor(self) -> bool:
        tok = self.peek()
        return tok.kind in {
            "NUMBER", "IDENT", "CONST_E", "CONST_PI", "INF",
            "FRAC", "SQRT", "FUNC",
            "LPAREN", "LBRACK", "LBRACE", "LEFT", "BEGIN_ENV",
        }

    def _parse_multiplicative(self) -> Any:
        self._enter()
        try:
            left = self._parse_unary()
            while True:
                tok = self.peek()
                if tok.kind == "MUL":
                    self.advance()
                    right = self._parse_unary()
                    left = self._safe_mul(left, right)
                elif tok.kind == "DIV":
                    self.advance()
                    right = self._parse_unary()
                    left = self._safe_div(left, right)
                elif self._can_start_implicit_factor():
                    # Disallow implicit multiplication directly on sets/basis/tuples/DNE
                    if isinstance(left, (sp.Tuple, sp.Set, VectorBasis)) or left is DNE:
                        break
                    right = self._parse_power()
                    left = self._safe_mul(left, right)
                else:
                    break
            return left
        finally:
            self._exit()

    def _safe_mul(self, left: Any, right: Any) -> Any:
        if left is DNE or right is DNE:
            raise LatexParseError("Cannot multiply DNE")
        if isinstance(left, (sp.Tuple, sp.Set, VectorBasis)) or isinstance(
            right, (sp.Tuple, sp.Set, VectorBasis)
        ):
            raise LatexParseError("Cannot multiply non-scalar container")
        return left * right

    def _safe_div(self, left: Any, right: Any) -> Any:
        if left is DNE or right is DNE:
            raise LatexParseError("Cannot divide with DNE")
        if isinstance(right, (sp.MatrixBase, sp.Tuple, sp.Set, VectorBasis)):
            raise LatexParseError("Cannot divide by non-scalar")
        if isinstance(left, (sp.Tuple, sp.Set, VectorBasis)):
            raise LatexParseError("Cannot divide non-scalar container")
        if right == 0:
            raise LatexParseError("Division by zero")
        return left / right

    def _parse_unary(self) -> Any:
        self._enter()
        try:
            tok = self.peek()
            if tok.kind == "PLUS":
                self.advance()
                val = self._parse_unary()
                if val is DNE or isinstance(val, (sp.Tuple, sp.Set, VectorBasis)):
                    raise LatexParseError("Invalid unary '+' target")
                return val
            if tok.kind == "MINUS":
                self.advance()
                val = self._parse_unary()
                if val is DNE or isinstance(val, (sp.Tuple, sp.Set, VectorBasis)):
                    raise LatexParseError("Invalid unary '-' target")
                return -val
            return self._parse_power()
        finally:
            self._exit()

    def _parse_power(self) -> Any:
        self._enter()
        try:
            base = self._parse_primary()
            # Handle optional subscript on symbol (e.g. x_1, x_{1})
            if isinstance(base, sp.Symbol) and self.peek().kind == "UNDERSCORE":
                sub = self._parse_subscript_text()
                base = sp.Symbol(f"{base.name}_{sub}")

            if self.peek().kind == "CARET":
                self.advance()
                exp = self._parse_exponent()
                return _safe_pow(base, exp)
            return base
        finally:
            self._exit()

    def _parse_subscript_text(self) -> str:
        self.expect("UNDERSCORE")
        tok = self.peek()
        if tok.kind == "LBRACE":
            self.advance()
            parts: list[str] = []
            while self.peek().kind not in {"RBRACE", "EOF"}:
                t = self.advance()
                if t.kind not in {"NUMBER", "IDENT"}:
                    raise LatexParseError(f"Invalid subscript token: {t.value!r}")
                parts.append(t.value)
            self.expect("RBRACE")
            if not parts:
                raise LatexParseError("Empty subscript")
            return "".join(parts)
        if tok.kind in {"NUMBER", "IDENT"}:
            self.advance()
            return tok.value
        raise LatexParseError(f"Invalid subscript token: {tok.value!r}")

    def _parse_exponent(self) -> Any:
        """Parse exponent after '^': braced group or single unary/primary atom."""
        tok = self.peek()
        if tok.kind == "LBRACE":
            self.advance()
            val = self._parse_additive()
            self.expect("RBRACE")
            return val
        if tok.kind == "MINUS":
            self.advance()
            return -self._parse_exponent()
        if tok.kind == "PLUS":
            self.advance()
            return self._parse_exponent()
        return self._parse_primary()

    def _parse_primary(self) -> Any:
        self._enter()
        try:
            tok = self.peek()

            if tok.kind == "NUMBER":
                self.advance()
                if "." in tok.value:
                    return sp.Rational(tok.value)
                return sp.Integer(tok.value)

            if tok.kind == "CONST_E":
                self.advance()
                return sp.E

            if tok.kind == "CONST_PI":
                self.advance()
                return sp.pi

            if tok.kind == "INF":
                self.advance()
                return sp.oo

            if tok.kind == "DNE":
                self.advance()
                return DNE

            if tok.kind == "IDENT":
                self.advance()
                return sp.Symbol(tok.value)

            if tok.kind == "FRAC":
                return self._parse_frac()

            if tok.kind == "SQRT":
                return self._parse_sqrt()

            if tok.kind == "FUNC":
                return self._parse_func()

            if tok.kind == "BEGIN_ENV":
                return self._parse_matrix()

            if tok.kind == "LEFT":
                return self._parse_left_right()

            if tok.kind == "LPAREN":
                return self._parse_paren_or_tuple(has_left=False)

            if tok.kind == "LBRACK":
                return self._parse_bracket_group(has_left=False)

            if tok.kind == "LBRACE":
                self.advance()
                val = self._parse_additive()
                self.expect("RBRACE")
                return val

            if tok.kind == "LSET":
                return self._parse_braced_set_or_basis(has_left=False)

            if tok.kind == "PIPE":
                self.advance()
                inner = self._parse_additive()
                self.expect("PIPE")
                return sp.Abs(inner)

            raise LatexParseError(
                f"Unexpected token {tok.value!r} ({tok.kind}) at position {tok.pos}"
            )
        finally:
            self._exit()

    def _parse_frac(self) -> Any:
        self.expect("FRAC")
        num = self._parse_braced_or_single_atom()
        den = self._parse_braced_or_single_atom()
        return self._safe_div(num, den)

    def _parse_braced_or_single_atom(self) -> Any:
        if self.peek().kind == "LBRACE":
            self.advance()
            val = self._parse_additive()
            self.expect("RBRACE")
            return val
        return self._parse_primary()

    def _parse_sqrt(self) -> sp.Expr:
        self.expect("SQRT")
        root_n: Any = None
        if self.peek().kind == "LBRACK":
            self.advance()
            root_n = self._parse_additive()
            self.expect("RBRACK")
        arg = self._parse_braced_or_single_atom()
        if root_n is None:
            return sp.sqrt(arg)
        return _safe_pow(arg, sp.Integer(1) / root_n)

    def _parse_func(self) -> sp.Expr:
        func_tok = self.expect("FUNC")
        name = func_tok.value

        # Optional subscript base for \log_{base}
        log_base: Any = None
        if name == "log" and self.peek().kind == "UNDERSCORE":
            self.advance()
            log_base = self._parse_braced_or_single_atom()

        # Optional power on function, e.g. \sin^{2} x or \cos^2(x)
        func_power: Any = None
        if self.peek().kind == "CARET":
            self.advance()
            func_power = self._parse_exponent()

        arg = self._parse_func_arg()

        if name == "log" and log_base is not None:
            res = sp.log(arg, log_base)
        else:
            res = _apply_func(name, arg)

        if func_power is not None:
            res = _safe_pow(res, func_power)
        return res

    def _parse_func_arg(self) -> Any:
        tok = self.peek()
        # Parenthesized, bracketed, or braced argument: \sin(2x), \ln{\left(...\right)}
        if tok.kind == "LEFT":
            return self._parse_left_right()
        if tok.kind == "LPAREN":
            self.advance()
            val = self._parse_additive()
            self.expect("RPAREN")
            return val
        if tok.kind == "LBRACK":
            self.advance()
            val = self._parse_additive()
            self.expect("RBRACK")
            return val
        if tok.kind == "LBRACE":
            self.advance()
            val = self._parse_additive()
            self.expect("RBRACE")
            return val
        if tok.kind == "PIPE":
            self.advance()
            val = self._parse_additive()
            self.expect("PIPE")
            return sp.Abs(val)

        # Unparenthesized argument: \ln 2, \ln\sqrt{2}, \cos x, \sin 2x, \ln x^2
        sign = 1
        if tok.kind == "MINUS":
            sign = -1
            self.advance()
        elif tok.kind == "PLUS":
            self.advance()

        first = self._parse_power()
        # Allow tightly attached monomial like \sin 2x (number followed immediately by ident)
        if isinstance(first, (sp.Integer, sp.Rational)):
            nxt = self.peek()
            if not nxt.had_space_before and nxt.kind in {"IDENT", "CONST_PI"}:
                second = self._parse_power()
                first = self._safe_mul(first, second)

        return -first if sign < 0 else first

    def _parse_left_right(self) -> Any:
        self.expect("LEFT")
        tok = self.peek()
        if tok.kind == "LPAREN":
            return self._parse_paren_or_tuple(has_left=True)
        if tok.kind == "LBRACK":
            return self._parse_bracket_group(has_left=True)
        if tok.kind == "LSET":
            return self._parse_braced_set_or_basis(has_left=True)
        if tok.kind == "PIPE":
            self.advance()
            inner = self._parse_additive()
            self.expect("RIGHT")
            self.expect("PIPE")
            return sp.Abs(inner)
        raise LatexParseError(f"Unsupported delimiter after \\left: {tok.value!r}")

    def _parse_paren_or_tuple(self, has_left: bool) -> Any:
        self.expect("LPAREN")
        if self.peek().kind == "RPAREN" or (
            has_left and self.peek().kind == "RIGHT" and self.peek(1).kind == "RPAREN"
        ):
            raise LatexParseError("Empty parentheses '()' are not allowed")
        first = self._parse_additive()
        if self.peek().kind == "COMMA":
            items = [first]
            while self.peek().kind == "COMMA":
                self.advance()
                items.append(self._parse_additive())
            if has_left:
                self.expect("RIGHT")
            self.expect("RPAREN")
            return sp.Tuple(*items)
        if has_left:
            self.expect("RIGHT")
        self.expect("RPAREN")
        return first

    def _parse_bracket_group(self, has_left: bool) -> Any:
        self.expect("LBRACK")
        if self.peek().kind == "RBRACK" or (
            has_left and self.peek().kind == "RIGHT" and self.peek(1).kind == "RBRACK"
        ):
            raise LatexParseError("Empty brackets '[]' are not allowed")
        first = self._parse_additive()
        if self.peek().kind == "COMMA":
            items = [first]
            while self.peek().kind == "COMMA":
                self.advance()
                items.append(self._parse_additive())
            if has_left:
                self.expect("RIGHT")
            self.expect("RBRACK")
            if all(isinstance(x, sp.Tuple) for x in items):
                return self._tuples_to_basis(items)
            return sp.Tuple(*items)
        if has_left:
            self.expect("RIGHT")
        self.expect("RBRACK")
        return first

    def _parse_braced_set_or_basis(self, has_left: bool) -> Any:
        self.expect("LSET")
        if self._is_set_close(has_left):
            self._consume_set_close(has_left)
            return sp.S.EmptySet
        items = [self._parse_additive()]
        while self.peek().kind == "COMMA":
            self.advance()
            items.append(self._parse_additive())
        self._consume_set_close(has_left)

        # If all elements are vector tuples or vector matrices, return VectorBasis
        if all(isinstance(el, sp.Tuple) for el in items):
            return self._tuples_to_basis(items)
        if all(
            isinstance(el, sp.MatrixBase) and (el.rows == 1 or el.cols == 1)
            for el in items
        ):
            vecs = tuple(sp.Matrix(list(el)) for el in items)
            return VectorBasis(vectors=vecs)
        return sp.FiniteSet(*items)

    def _tuples_to_basis(self, tuples_list: list[Any]) -> VectorBasis:
        vecs: list[sp.Matrix] = []
        for item in tuples_list:
            if not isinstance(item, sp.Tuple) or len(item) == 0:
                raise LatexParseError("Basis elements must be non-empty vectors")
            for coord in item:
                if isinstance(coord, (sp.MatrixBase, sp.Tuple, sp.Set, VectorBasis)) or coord is DNE:
                    raise LatexParseError("Vector coordinates must be scalar expressions")
            vecs.append(sp.Matrix(list(item)))
        return VectorBasis(vectors=tuple(vecs))

    def _parse_matrix(self) -> sp.Matrix:
        begin_tok = self.expect("BEGIN_ENV")
        env = begin_tok.value
        rows: list[list[Any]] = []
        current_row: list[Any] = []

        while True:
            self._check_budget()
            if self.peek().kind == "END_ENV":
                break
            entry = self._parse_additive()
            if isinstance(entry, (sp.MatrixBase, sp.Tuple, sp.Set, VectorBasis)) or entry is DNE:
                raise LatexParseError("Matrix entries must be scalar expressions")
            current_row.append(entry)
            if len(current_row) > MAX_MATRIX_DIM:
                raise LatexParseError("Matrix width exceeds limit")

            if self.peek().kind == "AMP":
                self.advance()
                continue
            if self.peek().kind == "ROWSEP":
                self.advance()
                rows.append(current_row)
                current_row = []
                if len(rows) > MAX_MATRIX_DIM:
                    raise LatexParseError("Matrix height exceeds limit")
                # Allow trailing \\ before \end{...}
                if self.peek().kind == "END_ENV":
                    break
                continue
            if self.peek().kind == "END_ENV":
                break
            raise LatexParseError(
                f"Expected '&', '\\\\', or '\\end{{{env}}}', got {self.peek().value!r}"
            )

        if current_row:
            rows.append(current_row)

        end_tok = self.expect("END_ENV")
        if end_tok.value != env:
            raise LatexParseError(
                f"Mismatched environment: \\begin{{{env}}} closed by \\end{{{end_tok.value}}}"
            )
        if not rows:
            raise LatexParseError("Empty matrix is not allowed")
        ncols = len(rows[0])
        if ncols == 0 or any(len(r) != ncols for r in rows):
            raise LatexParseError("Inconsistent matrix row lengths")
        return sp.Matrix(rows)


# ---------------------------------------------------------------------------
# Kind classification & public API
# ---------------------------------------------------------------------------

def _classify_parsed(obj: Any) -> str:
    if obj is DNE:
        return "dne"
    if obj in (sp.oo, -sp.oo, sp.zoo):
        return "infinity"
    if isinstance(obj, sp.MatrixBase):
        return "matrix"
    if isinstance(obj, VectorBasis):
        return "basis"
    if isinstance(obj, sp.Tuple):
        return "tuple"
    if isinstance(obj, (Relational, MembershipCondition, CompoundCondition)):
        return "condition"
    if isinstance(obj, sp.Set):
        return "set"
    return "expr"


def parse_latex_safe(
    latex_str: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Safely parse a LaTeX math string into a SymPy object.

    Never uses ``eval`` or ``exec``. Always finishes or aborts within ``timeout``
    seconds (< 1.5s) and returns a structured dict without crashing.

    Returns:
        dict with keys:
        - ``status``: ``"ok"`` or ``"parse_error"``
        - ``expr``: parsed SymPy / structured object, or ``None`` on error
        - ``kind``: semantic kind string, or ``None`` on error
        - ``error``: ``None`` on success, or error message string on failure
        - ``parse_time_ms``: elapsed wall time in milliseconds
    """
    start = time.perf_counter()
    try:
        effective_timeout = min(max(float(timeout), 0.01), MAX_TIMEOUT_SECONDS)
    except (TypeError, ValueError):
        effective_timeout = DEFAULT_TIMEOUT_SECONDS
    deadline = start + effective_timeout

    try:
        tokens = _tokenize(latex_str, deadline)
        parser = _LatexParser(tokens, deadline)
        parsed = parser.parse()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if time.perf_counter() > deadline:
            return {
                "status": "parse_error",
                "expr": None,
                "kind": None,
                "error": f"Parse exceeded timeout ({effective_timeout:.2f}s)",
                "parse_time_ms": round(elapsed_ms, 3),
            }
        return {
            "status": "ok",
            "expr": parsed,
            "kind": _classify_parsed(parsed),
            "error": None,
            "parse_time_ms": round(elapsed_ms, 3),
        }
    except LatexParseError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "status": "parse_error",
            "expr": None,
            "kind": None,
            "error": str(exc),
            "parse_time_ms": round(elapsed_ms, 3),
        }
    except Exception as exc:  # pragma: no cover - defensive fallback
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "status": "parse_error",
            "expr": None,
            "kind": None,
            "error": f"Unexpected parse failure: {exc}",
            "parse_time_ms": round(elapsed_ms, 3),
        }
