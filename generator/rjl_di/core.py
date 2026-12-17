"""Shared pieces: RJL design tokens, value formatting, claim tokens in text and the safe calculation evaluator.

Provenance (see NOTICE.md):
- _safe_eval: adapted from the arithmetic evaluator in upstream tools/spec/check.py (_eval) and
  renderer/pptx_render.py (_safe_eval): only + - * / , unary minus, numbers and claim ids.
- excel_formula: adapted from upstream renderer/xlsx_render.py (excel_formula).
- RJL tokens, formats and claim tokens: RJL-owned (colours and fonts from the RJL master deck helpers).
"""
import ast
import operator
import re

# ---------- RJL design tokens (RJL master deck, "RJL Light") ----------
RJL = {
    "navy": "0B1F33",
    "teal": "0F5B67",
    "coral": "FF9B7A",
    "light": "F5F7F8",
    "pale": "E4EBEE",
    "muted": "56616F",
    "ink": "182331",
    "lt": "B8D8DE",
    "white": "FFFFFF",
    "amber_bg": "FFF1E0",  # assumption cards: a warm tint of coral
    "amber_ink": "8A3B12",  # assumption labels: dark coral, readable on white and on the tint
    "grey_bar": "9AAAB6",
}
FONT_TITLE = "Cambria"
FONT_BODY = "Calibri"

CLAIM_TYPES = ("fact", "analysis", "assumption", "hypothesis", "recommendation", "unknown")
CLAIM_STATUSES = ("draft", "validated", "challenged", "approved", "rejected")
GATES = ("analysis_plan", "storyline", "final_release")

ID = r"[A-Z]{1,3}\d{1,3}"
TOKEN = re.compile(r"\{(" + ID + r")\}")


# ---------- formatting ----------
def fmt(value, fmt_code=None):
    """Format a claim value for a slide. Values are stored in their natural unit: fractions for percentages,
    millions for $M figures."""
    if value is None:
        return "?"
    f = fmt_code or "dec1"
    if f == "int":
        return f"{value:,.0f}"
    if f in ("pct0", "pct1"):
        return f"{value * 100:.{f[-1]}f}%"
    if f in ("usd_m0", "usd_m1", "usd_m2"):
        sign = "-" if value < 0 else ""
        return f"{sign}${abs(value):,.{f[-1]}f}M"
    if f in ("usd_k0",):
        return f"${value:,.0f}K"
    if f in ("dec0", "dec1", "dec2"):
        return f"{value:,.{f[-1]}f}"
    if f == "x1":
        return f"{value:.1f}x"
    raise ValueError(f"unknown format '{f}'")


EXCEL_FORMATS = {
    "int": "#,##0", "pct0": "0%", "pct1": "0.0%", "usd_m0": '"$"#,##0"M"', "usd_m1": '"$"#,##0.0"M"',
    "usd_m2": '"$"#,##0.00"M"', "usd_k0": '"$"#,##0"K"', "dec0": "#,##0", "dec1": "#,##0.0", "dec2": "#,##0.00", "x1": '0.0"x"',
}


def excel_format(fmt_code):
    return EXCEL_FORMATS.get(fmt_code or "dec1", "General")


def render_text(text, claims):
    """Replace {ID} tokens with the formatted value of that claim."""
    def sub(m):
        c = claims.get(m.group(1))
        if c is None:
            raise KeyError(f"unknown claim token {{{m.group(1)}}}")
        return fmt(c.get("value"), c.get("format"))
    return TOKEN.sub(sub, text or "")


def tokens_in(text):
    return TOKEN.findall(text or "")


# ---------- safe calculation ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_CALC_CHARS = re.compile(r"^[A-Z0-9_.\s+\-*/()]+$")


class CalcError(ValueError):
    pass


def calc_inputs(calc):
    return re.findall(r"(?<![\w.])(" + ID + r")(?![\w])", calc or "")


def safe_eval(calc, values):
    """Evaluate a calculation over claim ids with + - * / and parentheses only. No names, calls or attributes."""
    if not isinstance(calc, str) or not _CALC_CHARS.match(calc):
        raise CalcError("calc may hold claim ids, numbers, + - * / and parentheses only")
    env, expr = {}, calc
    for k, cid in enumerate(sorted(set(calc_inputs(calc)), key=len, reverse=True)):
        if cid not in values or values[cid] is None:
            raise CalcError(f"input {cid} has no value")
        expr = re.sub(rf"(?<![\w.]){cid}(?![\w])", f"_v{k}", expr)
        env[f"_v{k}"] = float(values[cid])

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in env:
            return env[n.id]
        raise CalcError(f"unknown term '{ast.unparse(n)}'")
    try:
        return ev(ast.parse(expr, mode="eval"))
    except SyntaxError as e:
        raise CalcError(f"not an arithmetic expression: {e.msg}") from None
    except ZeroDivisionError:
        raise CalcError("division by zero") from None


def excel_formula(calc, cell_of):
    """'F10 * A02' -> '=C5*C9'. Ids are matched whole, longest first. The calc must already pass safe_eval."""
    if not _CALC_CHARS.match(calc or ""):
        raise CalcError("refusing to write a non-arithmetic calc as a formula")
    f = calc
    for i in sorted(cell_of, key=len, reverse=True):
        f = re.sub(rf"(?<![\w.]){re.escape(i)}(?![\w])", cell_of[i], f)
    if re.search(r"[A-Za-z]{2,}\(", f):
        raise CalcError("function call in formula")
    return "=" + f.replace(" ", "")


def value_in_excerpt(value, fmt_code, text):
    """True when the claim's value appears in its excerpt as written: the raw number, or the percentage form
    for a fraction, within half a unit of the last shown digit. Adapted from upstream check.py value_in_excerpt."""
    nums = [float(m.group(1).replace(",", "")) for m in re.finditer(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)", text or "")]
    if not nums:
        return False
    cands = [value] + ([value * 100] if (fmt_code or "").startswith("pct") else [])
    for n in nums:
        s = f"{n}".rstrip("0").rstrip(".")
        dec = len(s.split(".")[1]) if "." in s else 0
        tol = 0.5 * 10 ** -dec + 1e-9
        if any(abs(n - c) <= tol for c in cands):
            return True
    return False
