"""Workflow Studio connector: approved extraction and review output -> the generator's deliverable spec.

RJL-owned. Input is Workflow Studio's run evidence export (type "rjl-workflow-evidence", schemaVersion 1, with the
"rjl.document-extraction.v1" block from src/lib/document-extraction.ts extractionOutput, and run.review from
src/lib/workflow-contract.ts WorkflowRun) plus the engagement overlay: the consultant-authored register records,
claim decisions and storyline approved in the analysis and storyline workflow.

What the adapter decides, and what it refuses:
- An extracted value becomes a claim only if its document and concept are mapped in the overlay
  (extracted_claims). Its value is the reviewer's final value (finalNormalizedValue), its excerpt the grounded
  quote, its location Workflow Studio's located line, page or box, its version the document's own stated version.
- The claim is "validated" only if the run was accepted by an independent reviewer (review.separate) and the value
  was confirmed, corrected or accepted with the packet. Otherwise it stays "draft".
- The storyline gate's claim decisions then apply. Approving an extracted claim that was never validated is refused.
- The same measure with different values in different documents becomes a conflict, open unless the overlay gives
  the resolution. Nothing is reconciled silently.
- Each document's text in the export must hash to the file registered for that source; a changed document is refused.
- Gate approvals come from the runs of the three template workflows: analysis plan (workflow 1), storyline
  (workflow 2), final release (workflow 3, approved only with the named second approval).
- Signatures: Workflow Studio signs each run evidence export with Ed25519 (src/lib/evidence-signing.ts signEvidence).
  With a trusted key set, each signed export is verified (verify_export) and its key id recorded; an export whose
  content changed, whose key is not trusted or whose signature does not verify is always refused. Unsigned exports,
  and signed exports when no trusted key set is given, are refused unless allow_unsigned is set (example mode; the
  example exports are unsigned). The spec records each export's signature status in engagement.export_signatures.
"""
import base64
import decimal
import hashlib
import json
import os
import re

from .core import CLAIM_STATUSES

GATE_BY_WORKFLOW = {"Decision Intelligence 1": "analysis_plan", "Decision Intelligence 2": "storyline", "Decision Intelligence 3": "final_release"}


class AdapterError(ValueError):
    pass


# ---------- Workflow Studio export signatures (src/lib/evidence-signing.ts) ----------
EVIDENCE_FORMAT = "rjl-workflow-evidence@1"
_SURROGATE = re.compile("[\ud800-\udfff]")


def _js_number(x):
    """A JSON number as JavaScript's JSON.stringify writes it (shortest round-trip digits, ECMAScript layout)."""
    if isinstance(x, int) and abs(x) < 2 ** 53:
        return str(x)
    x = float(x)
    if x != x or x in (float("inf"), float("-inf")):
        return "null"
    if x == 0:
        return "0"
    t = decimal.Decimal(repr(abs(x))).normalize().as_tuple()
    digits = "".join(map(str, t.digits))
    k, n = len(digits), t.exponent + len(digits)
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * -n + digits
    else:
        e = n - 1
        out = (digits[0] + ("." + digits[1:] if k > 1 else "")) + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return ("-" if x < 0 else "") + out


def _js_string(s):
    out = json.dumps(s, ensure_ascii=False)
    return _SURROGATE.sub(lambda m: f"\\u{ord(m.group(0)):04x}", out)  # lone surrogates, as JSON.stringify writes them


def canonical_json(value):
    """Workflow Studio's canonicalJson: keys sorted by UTF-16 code units, no spaces, JSON.stringify's numbers and strings."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return _js_number(value)
    if isinstance(value, str):
        return _js_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical_json(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(_js_string(k) + ":" + canonical_json(value[k]) for k in keys) + "}"
    raise TypeError(f"not a JSON value: {type(value).__name__}")


def export_sha256(export):
    """SHA-256 of the export without its integrity block, in canonical form: what Workflow Studio signs."""
    body = {k: v for k, v in export.items() if k != "integrity"}
    return hashlib.sha256(canonical_json(body).encode("utf-8", "surrogatepass")).hexdigest()


def key_id(public_key_raw):
    """Workflow Studio's key id: the first 16 hex characters of the SHA-256 of the raw 32-byte Ed25519 public key."""
    return hashlib.sha256(public_key_raw).hexdigest()[:16]


def load_trusted_keys(path):
    """Trusted Workflow Studio public keys from a JSON file, as {key id: raw public key}.

    Accepts the evidence-key endpoint's response ({"keyId", "publicKey"}), {"keys": [{"key_id", "public_key"}, ...]}
    (the Context Engine's workflow_evidence_keys entries as JSON) or a plain list of such entries. Each entry's key id
    must be the one its public key gives. Public keys only: a file holding anything that looks like a private key is
    refused."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "publicKey" in data:
        entries = [{"key_id": data.get("keyId"), "public_key": data["publicKey"]}]
    elif isinstance(data, dict):
        entries = data.get("keys", [])
    else:
        entries = data
    if not isinstance(entries, list) or not entries:
        raise AdapterError(f"{path}: no trusted keys found")
    out = {}
    for e in entries:
        if not isinstance(e, dict) or any("private" in str(k).lower() or k in ("d", "seed") for k in e):
            raise AdapterError(f"{path}: trusted key entries hold a key id and a public key only")
        try:
            raw = base64.b64decode(e["public_key"], validate=True)
        except (KeyError, TypeError, ValueError):
            raise AdapterError(f"{path}: an entry has no base64 public_key") from None
        if len(raw) != 32:
            raise AdapterError(f"{path}: public key {e.get('key_id')} is not a raw 32-byte Ed25519 key")
        if e.get("key_id") != key_id(raw):
            raise AdapterError(f"{path}: key id {e.get('key_id')} does not match its public key ({key_id(raw)})")
        out[e["key_id"]] = raw
    return out


def verify_export(export, trusted_keys):
    """Verify one export's Ed25519 signature against the trusted keys. Returns the signature record; raises
    AdapterError with the reason when the export is unsigned or does not verify."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    run = (export.get("run") or {}).get("id")
    i = export.get("integrity")
    if not i:
        raise AdapterError(f"run {run}: unsigned export")
    if i.get("format") != EVIDENCE_FORMAT or i.get("alg") != "Ed25519":
        raise AdapterError(f"run {run}: not a Workflow Studio Ed25519 evidence signature")
    sha = export_sha256(export)
    if sha != i.get("sha256"):
        raise AdapterError(f"run {run}: content changed after export (SHA-256 does not match the signed digest)")
    kid = i.get("keyId")
    trusted = trusted_keys.get(kid)
    if trusted is None:
        raise AdapterError(f"run {run}: signed by key {kid}, which is not in the trusted key set")
    if i.get("publicKey") != base64.b64encode(trusted).decode("ascii"):
        raise AdapterError(f"run {run}: the export's public key is not the trusted key {kid}")
    message = f"{EVIDENCE_FORMAT}\n{i.get('signedAt')}\n{sha}".encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(trusted).verify(base64.b64decode(i.get("signature") or ""), message)
    except (InvalidSignature, ValueError):
        raise AdapterError(f"run {run}: signature does not verify with trusted key {kid}") from None
    return {"run": run, "status": "verified", "key_id": kid, "signed_at": i["signedAt"], "sha256": sha}


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _date(at):
    return (at or "")[:10]


def _level(conf, action):
    if action == "confirmed" or (action == "accepted_with_packet" and (conf or 0) >= 0.9):
        return "high"
    if action == "corrected":
        return "medium"
    return "low"


def _person(people, who):
    p = people.get(who)
    if not p:
        raise AdapterError(f"reviewer {who!r} is not in the overlay's people list (records carry roles and handles)")
    return dict(p)


def adapt(exports, overlay, base_dir, allow_unsigned=False, trusted_keys=None):
    """exports: list of parsed Workflow Studio evidence exports; trusted_keys: {key id: raw Ed25519 public key}
    (load_trusted_keys). Returns (spec, notes)."""
    notes = []
    signatures = []
    people = overlay["people"]
    sources = {s["id"]: dict(s) for s in overlay["sources"]}
    by_file = {os.path.basename(s["path"]): sid for sid, s in sources.items() if s.get("path")}
    for sid, s in sources.items():
        if s.get("path"):
            p = os.path.realpath(os.path.join(base_dir, s["path"]))
            if not p.startswith(os.path.realpath(base_dir) + os.sep):
                raise AdapterError(f"{sid}: source path leaves the engagement folder")
            with open(p, encoding="utf-8") as f:
                s["sha256"] = _sha(f.read())

    claim_map = {(m["concept"], m["source"]): m for m in overlay.get("extracted_claims", [])}
    concept_labels = {}
    claims, approvals, statements = {}, [], []
    values_by_concept = {}
    runs = []

    for ex in exports:
        if ex.get("type") != "rjl-workflow-evidence" or ex.get("schemaVersion") != 1:
            raise AdapterError("not a Workflow Studio run evidence export (type rjl-workflow-evidence, schemaVersion 1)")
        if ex.get("integrity") is None:
            if not allow_unsigned:
                raise AdapterError("unsigned export: verify Workflow Studio's signature, or pass allow_unsigned for example material")
            notes.append(f"unsigned export accepted: run {ex['run']['id']}")
            signatures.append({"run": ex["run"]["id"], "status": "unsigned"})
        elif trusted_keys:
            sig = verify_export(ex, trusted_keys)
            notes.append(f"signature verified: run {sig['run']}, key id {sig['key_id']}")
            signatures.append(sig)
        else:
            if not allow_unsigned:
                raise AdapterError("signed export but no trusted keys: pass the trusted Workflow Studio public keys to verify it")
            notes.append(f"signature not verified (no trusted keys given): run {ex['run']['id']}")
            signatures.append({"run": ex["run"]["id"], "status": "not_verified", "key_id": ex["integrity"].get("keyId", "")})
        run, title = ex["run"], ex["workflow"]["definition"]["title"]
        review = run.get("review") or {}
        accepted = run.get("status") == "accepted" and review.get("decision") == "accepted"
        independent = bool(review.get("separate"))
        runs.append(run["id"])
        texts = {s["id"]: s for s in run.get("sources", [])}

        gate = next((g for k, g in GATE_BY_WORKFLOW.items() if title.startswith(k)), None)
        if gate and accepted:
            if gate == "final_release":
                second = review.get("second") or {}
                if second.get("decision") != "approve":
                    notes.append("final release run accepted without the named second approval: not a release")
                else:
                    approvals.append({"gate": gate, "decision": "approved", "reviewer": _person(people, review["reviewer"]), "on": _date(review["at"]),
                                      "note": "First approval: " + review.get("note", ""), "record": f"Workflow Studio run {run['id']}"})
                    approvals.append({"gate": gate, "decision": "approved", "reviewer": _person(people, second["approver"]), "on": _date(second["at"]),
                                      "note": "Named second approval: " + second.get("note", ""), "record": f"Workflow Studio run {run['id']}"})
            else:
                approvals.append({"gate": gate, "decision": "approved", "reviewer": _person(people, review["reviewer"]), "on": _date(review["at"]),
                                  "note": review.get("note", ""), "record": f"Workflow Studio run {run['id']}"})

        extraction = ex.get("extraction") or {}
        if extraction.get("steps") and extraction.get("type") != "rjl.document-extraction.v1":
            raise AdapterError("unknown extraction format")
        for st in extraction.get("steps", []):
            for doc in st["documents"]:
                sid = by_file.get(doc["title"])
                if not sid:
                    notes.append(f"document {doc['title']} is not a registered source: ignored")
                    continue
                txt = texts.get(doc["sourceId"], {}).get("text")
                if txt is not None and _sha(txt) != sources[sid]["sha256"]:
                    raise AdapterError(f"{sid}: the document in the Workflow Studio run differs from the registered file (hash mismatch)")
                f = doc["fields"]

                def final(concept):
                    v = f.get(concept) or {}
                    return v.get("finalNormalizedValue") if v.get("finalValue") is not None else None
                for key, concept in (("version", "source_version"), ("effective_date", "source_effective_date"), ("reference", "source_reference")):
                    val = final(concept)
                    if val:
                        if sources[sid].get(key) and sources[sid][key] != val:
                            raise AdapterError(f"{sid}: {key} {val} in the run differs from the register's {sources[sid][key]}")
                        sources[sid][key] = val
                stmt = f.get("claim_statement") or {}
                if stmt.get("finalValue"):
                    statements.append((sid, stmt, final("claim_type"), run["id"]))
                for concept, v in f.items():
                    if v.get("type") != "decimal" or v.get("finalValue") is None:
                        continue
                    lab = v.get("label") or concept
                    concept_labels[concept] = lab[:1].lower() + lab[1:]
                    num = float(v["finalNormalizedValue"])
                    values_by_concept.setdefault(concept, []).append((sid, num))
                    m = claim_map.get((concept, sid))
                    if not m:
                        notes.append(f"{sid} {concept}={num:g}: extracted but not mapped to a claim")
                        continue
                    action = (v.get("reviewerAction") or {}).get("action")
                    validated = accepted and independent and action in ("confirmed", "corrected", "accepted_with_packet")
                    value = round(num * m.get("scale", 1), 10)
                    claims[m["claim"]] = {
                        "id": m["claim"], "type": "fact", "text": m["text"], "value": value, "format": m["format"], "unit": m.get("unit", ""),
                        "period": m.get("period", ""), "source_id": sid, "location": v.get("location") or "", "excerpt": v.get("sourceQuote") or "",
                        "confidence": {"level": _level(v.get("confidence"), action),
                                       "rationale": f"Grounded in the document by Workflow Studio: measured confidence {v.get('confidence')}, "
                                                    f"{v.get('location')}; reviewer action: {(action or 'none').replace('_', ' ')}"
                                                    + (f" ({v['reviewerAction'].get('note')})" if (v.get('reviewerAction') or {}).get('note') else "") + "."},
                        "reviewer": _person(people, review["reviewer"]) if review.get("reviewer") else dict(overlay["engagement"]["prepared_by"]),
                        "status": "validated" if validated else "draft",
                        "extracted": {"run": run["id"], "step": st["step"], "document": doc["title"], "concept": concept,
                                      "proposed": v.get("value"), "final": v.get("finalValue"), "confidence": v.get("confidence"),
                                      "route": v.get("route"), "reviewer_action": action},
                    }

    # versions onto extracted claims
    for c in claims.values():
        c["version"] = sources[c["source_id"]].get("version", "")
    # key findings: draft claims for a reviewer to classify
    for n, (sid, v, ftype, run_id) in enumerate(statements, start=1):
        cid = f"E{n:02d}"
        claims[cid] = {"id": cid, "type": "analysis", "text": v["finalValue"], "source_id": sid, "location": v.get("location") or "",
                       "excerpt": v.get("sourceQuote") or "", "version": sources[sid].get("version", ""),
                       "confidence": {"level": "medium", "rationale": f"The document's own stated finding (figure type: {ftype or 'not stated'}); not yet classified."},
                       "reviewer": dict(overlay["engagement"]["prepared_by"]), "status": "draft",
                       "extracted": {"run": run_id, "document": sources[sid]["path"], "concept": "claim_statement", "figure_type": ftype}}

    # consultant-authored claims
    for c in overlay.get("claims", []):
        if c["id"] in claims:
            raise AdapterError(f"claim id {c['id']} is used by both an extracted value and the overlay")
        claims[c["id"]] = dict(c)
    missing = [m["claim"] for m in overlay.get("extracted_claims", []) if m["claim"] not in claims]
    if missing:
        notes.append(f"mapped but not extracted: {', '.join(missing)}")

    # storyline gate claim decisions
    for cid, r in overlay.get("claim_reviews", {}).items():
        c = claims.get(cid)
        if c is None:
            raise AdapterError(f"claim review for unknown claim {cid}")
        if r["status"] not in CLAIM_STATUSES:
            raise AdapterError(f"{cid}: unknown status {r['status']}")
        if r["status"] == "approved" and c.get("extracted") and c["status"] != "validated":
            raise AdapterError(f"{cid}: cannot approve an extracted value that was not validated in an accepted, independently reviewed run")
        reviewer = next((p for p in people.values() if p["handle"] == r["reviewer"]), None)
        if reviewer is None:
            raise AdapterError(f"{cid}: reviewer {r['reviewer']} is not in the overlay's people list")
        c.update({"status": r["status"], "reviewer": dict(reviewer), "reviewed_on": r["on"]})
        if r.get("note"):
            c["review_note"] = r["note"]
    for c in claims.values():
        c.setdefault("reviewer", dict(overlay["engagement"]["prepared_by"]))
        c.setdefault("status", "draft")

    # conflicts: same measure, different values, different documents
    conflicts = list(overlay.get("conflicts", []))
    res = overlay.get("conflict_resolutions", {})
    for concept, vals in values_by_concept.items():
        distinct = {round(v, 9) for _, v in vals}
        if len(distinct) < 2:
            continue
        ids = [claim_map[(concept, s)]["claim"] for s, _ in vals if (concept, s) in claim_map]
        r = res.get(concept)
        # values appear as claim tokens so the rendered text stays tied to the evidence
        desc = " and ".join(f"{{{claim_map[(concept, s)]['claim']}}} in {s}" if (concept, s) in claim_map else f"{v:g} in {s}" for s, v in vals)
        label = (concept_labels or {}).get(concept, concept.replace("_", " "))
        conflicts.append({"id": r["id"] if r else f"K{len(conflicts) + 1}", "claims": ids,
                          "description": f"Documents disagree on {label}: {desc}." + (" " + r["description"] if r and r.get("description") else ""),
                          **({"resolution": r["resolution"]} if r else {}), "status": "resolved" if r else "open",
                          "owner": r["owner"] if r else overlay["engagement"]["prepared_by"]["role"]})
        if not r:
            notes.append(f"open conflict on {concept}: {desc}")

    eng = dict(overlay["engagement"])
    eng["workflow_runs"] = runs
    eng["export_signatures"] = signatures
    spec = {
        "spec_version": "rjl-di-spec/0.1",
        "engagement": eng,
        "deck": overlay["deck"],
        "sources": [sources[k] for k in sorted(sources)],
        "claims": sorted(claims.values(), key=lambda c: (c["id"][0], int(re.sub(r"\D", "", c["id"]) or 0))),
        "conflicts": conflicts,
        "approvals": approvals,
        "slides": overlay["slides"],
    }
    for k in ("issue_tree", "risks", "open_questions", "allowed_literals"):
        if k in overlay:
            spec[k] = overlay[k]
    for s in spec["sources"]:
        s.pop("reference", None)
        if not s.get("version") or not s.get("effective_date"):
            raise AdapterError(f"{s['id']}: version and effective date must come from the extraction or the overlay")
    return spec, notes


def load_exports(paths):
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            out.append(json.load(f))
    return out
