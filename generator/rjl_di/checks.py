"""Checks for a deliverable spec: schema, evidence, calculations, approval status, numbers, units and separation of duties.

An importable library with typed results (upstream's checker ran at import time as a script). Rule ideas
adapted from upstream tools/spec/check.py (MIT): value in its excerpt (V-01), calc recomputes (B-08), numbers in
titles tied to data. The evidence register rules (claim types, statuses, approvals, conflicts, source hashes,
assumptions never becoming facts) are RJL-owned.
"""
import hashlib
import json
import os
import re
from dataclasses import dataclass, field

from .core import ID, TOKEN, CalcError, calc_inputs, safe_eval, tokens_in, value_in_excerpt

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema", "deliverable-spec.schema.json")

NUMBER_WORDS = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
                          r"hundred|half|halves|third|thirds|quarter|quarters|double|twice|triple|dozen)\b", re.I)
LITERAL = re.compile(r"(?<![\w.$])(\d+(?:[.,]\d+)*)(?![\w])")
YEAR = re.compile(r"^(19|20)\d\d$")
# number words that are not quantities: "one-time", "without one", calendar quarters
WORD_EXEMPT = re.compile(r"\bone[- ]time\b|\b(with|without|no|any) one\b|\b(first|second|third|fourth) quarter\b", re.I)
CHARTS = ("column", "bar", "waterfall")


def unit_family(fmt_code=None, unit=None):
    """'usd_m' for millions of dollars, 'pct' for percentages, None when neither (counts, scores, ratios)."""
    if fmt_code is not None:
        return "usd_m" if fmt_code.startswith("usd_m") else "pct" if fmt_code.startswith("pct") else None
    u = (unit or "").strip().lower()
    return "usd_m" if u in ("$m", "usd m", "usd_m") else "pct" if u in ("%", "percent", "pct") else None


def label_family(label):
    """The unit a chart's axis label names: '$M' or '%'."""
    return "usd_m" if re.search(r"\$M\b", label or "") else "pct" if "%" in (label or "") else None


@dataclass
class Finding:
    rule: str
    severity: str  # fail | warn
    message: str
    where: str = ""

    def __str__(self):
        return f"[{self.severity.upper()}] {self.rule} {self.where + ': ' if self.where else ''}{self.message}"


@dataclass
class CheckResult:
    findings: list = field(default_factory=list)
    on_slides: set = field(default_factory=set)

    @property
    def failures(self):
        return [f for f in self.findings if f.severity == "fail"]

    @property
    def warnings(self):
        return [f for f in self.findings if f.severity == "warn"]

    @property
    def ok(self):
        return not self.failures

    def add(self, rule, severity, message, where=""):
        self.findings.append(Finding(rule, severity, message, where))

    def report(self):
        lines = [str(f) for f in self.findings]
        lines.append(f"{len(self.failures)} failure(s), {len(self.warnings)} warning(s)")
        return "\n".join(lines)


# ---------- helpers shared with the renderers ----------
SLIDE_REF_KEYS = ("title", "answer", "points", "takeaways", "claim", "x", "y", "items", "cells", "decisions", "actions", "takeaway", "unknowns")


def slide_claim_refs(slide):
    """Claim ids a slide renders directly (titles, points, chart values, table cells...)."""
    out = []

    def walk(o, key=None):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, str) and key in SLIDE_REF_KEYS and re.fullmatch(ID, o):
            out.append(o)
    walk({k: v for k, v in slide.items() if k not in ("id", "archetype", "eyebrow", "notes")})
    return out


def expand_refs(refs, claims):
    """Direct refs plus claims named by {tokens} in their text, in order, without repeats."""
    seen, order = set(), []
    stack = list(refs)
    while stack:
        cid = stack.pop(0)
        if cid in seen:
            continue
        seen.add(cid)
        order.append(cid)
        c = claims.get(cid)
        if c:
            stack.extend(tokens_in(c.get("text")))
    return order


def calc_chain(cid, claims, _seen=None):
    """Every claim a calculated claim depends on, recursively."""
    _seen = set() if _seen is None else _seen
    c = claims.get(cid) or {}
    for i in calc_inputs((c.get("calculation") or {}).get("calc")):
        if i not in _seen:
            _seen.add(i)
            calc_chain(i, claims, _seen)
    return _seen


def assumptions_behind(cid, claims):
    chain = calc_chain(cid, claims) | {cid}
    return sorted(i for i in chain if (claims.get(i) or {}).get("type") == "assumption")


def slide_texts(slide, spec):
    """Plain text the slide shows that is not a claim (labels, axis names, column heads)."""
    out = [slide.get("eyebrow", "")]
    for k in ("series_name", "x_label", "y_label", "x_low", "x_high", "y_low", "y_high", "unit_label"):
        if slide.get(k):
            out.append(slide[k])
    for p in slide.get("points", []) if isinstance(slide.get("points"), list) else []:
        if isinstance(p, dict):
            out.append(p.get("label", ""))
    for t in slide.get("tiles", []):
        out.append(t.get("label", ""))
    for s in slide.get("steps", []):
        out.append(s.get("label", ""))
    for it in slide.get("items", []):
        if isinstance(it, dict):
            out.append(it.get("label", ""))
    out += slide.get("columns", [])
    for r in slide.get("rows", []):
        out.append(r.get("label", ""))
    for w in slide.get("waves", []):
        out += [w.get("name", ""), w.get("timing", "")]
    if slide.get("archetype") == "risks":
        for key, coll, fields in (("conflicts", "conflicts", ("description", "resolution")), ("risks", "risks", ("text", "mitigation", "dependency")),
                                  ("questions", "open_questions", ("text",))):
            index = {x["id"]: x for x in spec.get(coll, [])}
            for k in slide.get(key, []):
                out += [index[k].get(f, "") for f in fields if k in index]
    if slide.get("archetype") == "issue_tree" and spec.get("issue_tree"):
        out.append(spec["issue_tree"]["question"])
        out += [b["text"] for b in spec["issue_tree"]["branches"]]
    return [t for t in out if t]


def file_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _squash(t):
    return re.sub(r"\s+", " ", t or "").strip()


# ---------- the checker ----------
def check(spec, base_dir=None, schema_path=SCHEMA_PATH):
    r = CheckResult()
    # 1. schema
    try:
        import jsonschema
        with open(schema_path, encoding="utf-8") as f:
            v = jsonschema.Draft202012Validator(json.load(f))
        errs = sorted(v.iter_errors(spec), key=lambda e: list(e.path))
        for e in errs:
            r.add("SCHEMA", "fail", e.message[:200], "/".join(map(str, e.path)))
        if errs:
            return r  # the cross-checks assume a valid shape
    except ImportError:
        r.add("SCHEMA", "warn", "jsonschema not installed; schema not checked")

    eng = spec["engagement"]
    preparer = eng["prepared_by"]["handle"]
    sources = {s["id"]: s for s in spec["sources"]}
    claims = {}
    for c in spec["claims"]:
        if c["id"] in claims:
            r.add("ID-01", "fail", "duplicate claim id", c["id"])
        claims[c["id"]] = c
    for kind, items in (("source", spec["sources"]), ("slide", spec["slides"])):
        ids = [i["id"] for i in items]
        for d in {i for i in ids if ids.count(i) > 1}:
            r.add("ID-01", "fail", f"duplicate {kind} id", d)

    # 2. sources: files, hashes
    texts = {}
    for s in spec["sources"]:
        if s.get("path") and base_dir:
            p = os.path.realpath(os.path.join(base_dir, s["path"]))
            if not p.startswith(os.path.realpath(base_dir) + os.sep):
                r.add("EV-02", "fail", "source path leaves the engagement folder", s["id"])
                continue
            if not os.path.isfile(p):
                r.add("EV-02", "fail", f"source file not found: {s['path']}", s["id"])
                continue
            data = open(p, "rb").read()
            if s.get("sha256") and hashlib.sha256(data).hexdigest() != s["sha256"]:
                r.add("EV-02", "fail", "source file changed: its SHA-256 does not match the register", s["id"])
            texts[s["id"]] = data.decode("utf-8", "replace")
        elif not s.get("path") and s["origin"] == "client":
            r.add("EV-02", "warn", "client source has no file in the engagement folder", s["id"])

    # 3. claims
    for c in spec["claims"]:
        cid, t = c["id"], c["type"]
        where = cid
        if c.get("source_id") and c["source_id"] not in sources:
            r.add("REF-01", "fail", f"unknown source {c['source_id']}", where)
        for tok in tokens_in(c["text"]):
            if tok not in claims:
                r.add("REF-01", "fail", f"text names unknown claim {{{tok}}}", where)
            elif claims[tok].get("value") is None and claims[tok]["type"] != "unknown":
                r.add("TOK-01", "fail", f"token {{{tok}}} has no value to show", where)
        for b in c.get("basis", []) + (c.get("hypothesis") or {}).get("evidence", []):
            if b not in claims:
                r.add("REF-01", "fail", f"basis names unknown claim {b}", where)
            elif claims[b]["status"] == "rejected":
                r.add("ST-03", "warn", f"rests on rejected claim {b}", where)
        calc = (c.get("calculation") or {}).get("calc")
        if calc:
            missing = [i for i in calc_inputs(calc) if i not in claims]
            if missing:
                r.add("REF-01", "fail", f"calc names unknown claims {', '.join(missing)}", where)
            else:
                try:
                    got = safe_eval(calc, {k: v.get("value") for k, v in claims.items()})
                    val = c.get("value")
                    if val is None or abs(got - val) > max(0.011 if abs(val) >= 1 else 0.0005, abs(val) * 0.005):
                        r.add("CALC-01", "fail", f"calc '{calc}' gives {got:.6g}, value is {val}", where)
                except CalcError as e:
                    r.add("CALC-01", "fail", f"calc cannot be evaluated: {e}", where)
            if re.search(r"\d", c["calculation"]["method"]):
                r.add("CALC-02", "fail", "method text holds a number; numbers live in the inputs so it cannot go stale", where)
            if t == "fact" and not missing:
                behind = assumptions_behind(cid, claims)
                if behind:
                    r.add("CALC-03", "fail", f"a fact cannot rest on assumptions ({', '.join(behind)}); make it an analysis", where)
        if t == "fact":
            if not calc and not c.get("source_id"):
                r.add("EV-01", "fail", "a fact needs a source or a reproducible calculation", where)
            if c.get("source_id") and not calc:
                if not c.get("location"):
                    r.add("EV-01", "fail", "a sourced fact needs its location (page, section, table, row)", where)
                if not c.get("excerpt"):
                    r.add("EV-01", "fail", "a sourced fact needs the excerpt it rests on", where)
        if c.get("excerpt") and c.get("value") is not None and not calc and t in ("fact", "analysis"):
            if not value_in_excerpt(c["value"], c.get("format"), c["excerpt"]):
                r.add("V-01", "fail", f"value {c['value']} is not in its excerpt", where)
        if c.get("excerpt") and c.get("source_id") in texts:
            if _squash(c["excerpt"]) not in _squash(texts[c["source_id"]]):
                r.add("EV-02", "fail", "excerpt is not found word for word in the source document", where)
        if c.get("version") and c.get("source_id") in sources and c["version"] != sources[c["source_id"]]["version"]:
            r.add("EV-03", "fail", f"claim cites version {c['version']}, the register holds {sources[c['source_id']]['version']}", where)
        stated = unit_family(unit=c.get("unit"))
        if stated and c.get("value") is not None and unit_family(c.get("format") or "dec1") != stated:
            r.add("UNIT-01", "fail", f"unit {c['unit']} is shown with format {c.get('format') or 'dec1'}; "
                                     f"a $M value is never shown as a percentage, nor a percentage as $M", where)
        if t == "fact":
            if c.get("assumption"):
                r.add("AS-02", "fail", "a fact carries an assumption's basis, owner and range; keep it an assumption", where)
            src = sources.get(c.get("source_id"))
            if src and src.get("assumptions_only"):
                r.add("AS-02", "fail", f"a fact cannot cite {src['id']}, which holds planning assumptions, not evidence", where)
            elif src and re.search(r"assumption", f"{src.get('kind', '')} {c.get('location', '')}", re.I):
                r.add("AS-02", "warn", f"a fact cites {src['id']} at a place that names assumptions; mark the source "
                                      f"assumptions_only or confirm it is evidence", where)
        if t == "assumption":
            a = c.get("assumption")
            if not a:
                r.add("AS-01", "fail", "an assumption needs its basis, owner and how it will be tested", where)
            elif c.get("value") is not None and a.get("low") is not None and a.get("high") is not None \
                    and not a["low"] <= c["value"] <= a["high"]:
                r.add("AS-01", "fail", "value is outside its low to high range", where)
        if t == "hypothesis" and not c.get("hypothesis"):
            r.add("HY-01", "fail", "a hypothesis needs its test and result", where)
        if t == "recommendation" and not c.get("basis"):
            r.add("RC-01", "fail", "a recommendation needs the claims it rests on (basis)", where)
        if t == "unknown" and c.get("value") is not None:
            r.add("UK-01", "fail", "an unknown has no value", where)
        if c["status"] == "approved" and c["reviewer"]["handle"] == preparer:
            r.add("SOD-01", "fail", "the preparer cannot approve their own claim", where)

    # 4. slides: approved only, numbers, refs
    allowed = set(spec.get("allowed_literals", []))
    on_slides = set()
    risks = {x["id"] for x in spec.get("risks", [])}
    conflicts = {x["id"]: x for x in spec.get("conflicts", [])}
    questions = {x["id"] for x in spec.get("open_questions", [])}
    hyps = {h for b in (spec.get("issue_tree") or {}).get("branches", []) for h in b["hypotheses"]}
    for sl in spec["slides"]:
        where = sl["id"]
        refs = slide_claim_refs(sl)
        if sl["archetype"] == "issue_tree":
            if not spec.get("issue_tree"):
                r.add("REF-01", "fail", "issue tree slide but the spec has no issue_tree", where)
            refs += sorted(hyps)
        if sl["archetype"] == "assumptions":
            refs += [i for i in sl.get("items", []) if isinstance(i, str)]
        if sl["archetype"] == "risks":
            for k in sl.get("risks", []):
                if k not in risks:
                    r.add("REF-01", "fail", f"unknown risk {k}", where)
            for k in sl.get("questions", []):
                if k not in questions:
                    r.add("REF-01", "fail", f"unknown open question {k}", where)
            for k in sl.get("conflicts", []):
                if k not in conflicts:
                    r.add("REF-01", "fail", f"unknown conflict {k}", where)
        for cid in refs:
            if cid not in claims:
                r.add("REF-01", "fail", f"slide names unknown claim {cid}", where)
        refs += [t for txt in slide_texts(sl, spec) for t in tokens_in(txt)]
        shown = expand_refs([c for c in refs if c in claims], claims)
        on_slides.update(shown)
        for cid in shown:
            for dep in sorted(calc_chain(cid, claims) | {cid}):
                if dep in claims and claims[dep]["status"] != "approved":
                    via = "" if dep == cid else f" (input to {cid})"
                    r.add("ST-01", "fail", f"claim {dep}{via} is {claims[dep]['status']}; only approved claims are rendered", where)
        texts_here = [claims[c]["text"] for c in shown if c in claims] + slide_texts(sl, spec)
        for txt in texts_here:
            plain = TOKEN.sub("", txt)
            for m in LITERAL.finditer(plain):
                n = m.group(1)
                if n in allowed or YEAR.match(n):
                    continue
                r.add("NUM-01", "fail", f"number '{n}' is not tied to a claim (use a {{claim}} token or allowed_literals): \"{txt[:60]}\"", where)
            horizon = eng.get("horizon", "").lower()
            plain = WORD_EXEMPT.sub("", plain)
            plain = re.sub(r"\b(\w+)[- ]years?\b", lambda m: "" if m.group(1).lower() in horizon.split() else m.group(0), plain)
            for m in NUMBER_WORDS.finditer(plain):
                r.add("NUM-02", "warn", f"number word '{m.group(0)}' cannot be checked against the evidence: \"{txt[:60]}\"", where)
        if sl["archetype"] == "waterfall":
            steps = sl.get("steps", [])
            totals = [x for x in steps if x.get("total")]
            vals = {x["claim"]: (claims.get(x["claim"]) or {}).get("value") for x in steps}
            if len(totals) != 1 or steps[-1] is not totals[0]:
                r.add("WF-01", "fail", "a waterfall ends with exactly one total step", where)
            elif None not in vals.values():
                run = sum(-vals[x["claim"]] if x.get("negate") else vals[x["claim"]] for x in steps[:-1])
                tot = vals[totals[0]["claim"]]
                if abs(run - tot) > max(0.011, abs(tot) * 0.005):
                    r.add("WF-01", "fail", f"steps sum to {run:.6g} but the total is {tot}", where)
        if sl["archetype"] in CHARTS:
            plotted = [x.get("claim") for x in sl.get("points", []) + sl.get("steps", []) if isinstance(x, dict) and x.get("claim") in claims]
            fams = {unit_family(claims[c].get("format") or "dec1") for c in plotted}
            named = label_family(sl.get("unit_label"))
            if len(fams) > 1:
                r.add("UNIT-01", "fail", "one chart plots values in different units ($M, % or counts)", where)
            elif named and fams and fams != {named}:
                r.add("UNIT-01", "fail", f"the chart label names {'$M' if named == 'usd_m' else '%'} but the plotted values are not in that unit", where)
        if sl["archetype"] != "cover" and sl.get("title") in claims and claims[sl["title"]]["type"] not in ("analysis", "recommendation", "fact"):
            r.add("TT-01", "fail", "an action title is a fact, analysis or recommendation claim", where)
    r.on_slides = on_slides

    # 5. conflicts
    for k in spec.get("conflicts", []):
        for cid in k["claims"]:
            if cid not in claims:
                r.add("REF-01", "fail", f"conflict names unknown claim {cid}", k["id"])
        if k["status"] == "resolved" and not k.get("resolution"):
            r.add("CF-01", "fail", "a resolved conflict needs its resolution", k["id"])
        if k["status"] == "open" and set(k["claims"]) & on_slides:
            r.add("CF-02", "warn", "an open conflict touches a claim on a slide; show it or resolve it", k["id"])

    # 6. approvals and separation of duties
    gates, by_gate = {}, {}
    for a in spec["approvals"]:
        if a["reviewer"]["handle"] == preparer:
            r.add("SOD-01", "fail", "the preparer cannot approve a gate", a["gate"])
        if a["decision"] == "approved":
            gates.setdefault(a["gate"], a)
            by_gate.setdefault(a["gate"], set()).add(a["reviewer"]["handle"])
    if by_gate.get("storyline", set()) & by_gate.get("final_release", set()):
        r.add("SOD-02", "fail", "the final release needs people other than the storyline approver", "final_release")
    if "final_release" in by_gate and len(by_gate["final_release"]) < 2:
        r.add("SOD-03", "fail", "the final release needs a named first approver and a different named second approver", "final_release")
    order = [g for g in ("analysis_plan", "storyline", "final_release") if g in gates]
    for a, b in zip(order, order[1:]):
        if gates[a]["on"] > gates[b]["on"]:
            r.add("AP-01", "fail", f"{b} is dated before {a}", b)
    if "storyline" not in gates:
        r.add("AP-02", "warn", "storyline not approved: the deck renders as a draft", "approvals")

    # 7. example labelling
    if eng["example"]:
        if "example" not in spec["deck"]["footer"].lower() or "example" not in eng["classification"].lower():
            r.add("EX-01", "fail", "an example engagement says 'example' in its classification and on every page footer", "engagement")
    return r


def release_approved(spec):
    return any(a["gate"] == "final_release" and a["decision"] == "approved" for a in spec.get("approvals", []))


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
