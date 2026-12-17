"""Workflow Studio export signatures: canonical form, Ed25519 verification, trusted keys and refusals.

Workflow Studio signs a run evidence export (src/lib/evidence-signing.ts signEvidence) with Ed25519 over
"rjl-workflow-evidence@1\\n<signedAt>\\n<sha256>", where sha256 is the SHA-256 of the export without its integrity
block in canonical JSON. The vectors in fixtures/ were made with Node.js using that code, so these tests also prove the
Python canonical form and verification match it. Key pairs here are generated per test and never written to disk.
"""
import base64
import hashlib
import json
import os

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from conftest import EX, GEN
from rjl_di import __main__ as cli
from rjl_di import checks, ws_adapter

FIX = os.path.join(GEN, "tests", "fixtures")
with open(os.path.join(FIX, "ws-signature-vectors.json"), encoding="utf-8") as f:
    VECTORS = json.load(f)


def raw_public(priv):
    return priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def ws_sign(export, priv, signed_at="2026-12-17T09:30:00.000Z"):
    """Sign a copy of an export the way Workflow Studio's signEvidence does."""
    raw = raw_public(priv)
    body = {k: v for k, v in export.items() if k != "integrity"}
    sha = hashlib.sha256(ws_adapter.canonical_json(body).encode("utf-8")).hexdigest()
    sig = priv.sign(f"rjl-workflow-evidence@1\n{signed_at}\n{sha}".encode("utf-8"))
    return {**body, "integrity": {"format": "rjl-workflow-evidence@1", "alg": "Ed25519", "keyId": ws_adapter.key_id(raw),
                                  "publicKey": base64.b64encode(raw).decode(), "signedAt": signed_at, "sha256": sha,
                                  "signature": base64.b64encode(sig).decode(), "verify": "https://rjlsol.com/workflow/api/evidence-key"}}


@pytest.fixture(scope="module")
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def trusted(key):
    return {ws_adapter.key_id(raw_public(key)): raw_public(key)}


@pytest.fixture
def signed(exports, key):
    return [ws_sign(e, key) for e in exports]


# ---------- the same canonical form and signature as Workflow Studio (Node.js vectors) ----------
def test_canonical_json_matches_workflow_studio():
    with open(os.path.join(FIX, VECTORS["canonical_input"]), encoding="utf-8") as f:
        value = json.load(f)
    out = ws_adapter.canonical_json(value)
    assert out == VECTORS["canonical_output"]
    assert hashlib.sha256(out.encode("utf-8", "surrogatepass")).hexdigest() == VECTORS["canonical_sha256"]


@pytest.mark.parametrize("name", sorted(VECTORS["export_sha256"]))
def test_export_digest_matches_workflow_studio(name):
    with open(os.path.join(EX, "ws-export", name), encoding="utf-8") as f:
        assert ws_adapter.export_sha256(json.load(f)) == VECTORS["export_sha256"][name]


def test_signature_made_by_node_verifies():
    v = VECTORS["node_signed"]
    with open(os.path.join(EX, "ws-export", v["file"]), encoding="utf-8") as f:
        ex = {**json.load(f), "integrity": v["integrity"]}
    keys = {v["integrity"]["keyId"]: base64.b64decode(v["integrity"]["publicKey"])}
    got = ws_adapter.verify_export(ex, keys)
    assert got["status"] == "verified" and got["key_id"] == v["integrity"]["keyId"]


def test_example_exports_are_unsigned(exports):
    assert all(e["integrity"] is None for e in exports)  # documented: example material, refused without allow_unsigned


# ---------- verification in the adapter ----------
def test_signed_exports_verify_and_are_recorded(signed, overlay, trusted):
    spec, notes = ws_adapter.adapt(signed, overlay, EX, trusted_keys=trusted)
    kid = next(iter(trusted))
    sigs = spec["engagement"]["export_signatures"]
    assert len(sigs) == 4 and all(s["status"] == "verified" and s["key_id"] == kid for s in sigs)
    assert sum(n.startswith("signature verified") and kid in n for n in notes) == 4
    assert checks.check(spec, EX).ok


def test_tampered_body_fails(signed, overlay, trusted):
    signed[0]["run"]["review"]["note"] = "Approved."  # changed after signing
    with pytest.raises(ws_adapter.AdapterError, match="content changed after export"):
        ws_adapter.adapt(signed, overlay, EX, trusted_keys=trusted)


def test_tampered_value_with_recomputed_digest_fails(signed, overlay, trusted):
    ex = signed[0]
    ex["extraction"]["steps"][0]["documents"][0]["fields"]["claim_statement"]["finalValue"] = "Edited."
    ex["integrity"]["sha256"] = ws_adapter.export_sha256(ex)  # the digest can be recomputed; the signature cannot
    with pytest.raises(ws_adapter.AdapterError, match="signature does not verify"):
        ws_adapter.adapt(signed, overlay, EX, trusted_keys=trusted)


def test_wrong_key_fails(signed, overlay):
    other = Ed25519PrivateKey.generate()
    keys = {ws_adapter.key_id(raw_public(other)): raw_public(other)}
    with pytest.raises(ws_adapter.AdapterError, match="not in the trusted key set"):
        ws_adapter.adapt(signed, overlay, EX, trusted_keys=keys)


def test_signature_from_another_key_under_a_trusted_key_id_fails(exports, overlay, key, trusted):
    ex = ws_sign(exports[0], Ed25519PrivateKey.generate())
    ex["integrity"]["keyId"] = next(iter(trusted))  # claims the trusted key id
    with pytest.raises(ws_adapter.AdapterError, match="not the trusted key"):
        ws_adapter.verify_export(ex, trusted)
    ex["integrity"]["publicKey"] = base64.b64encode(raw_public(key)).decode()  # and the trusted public key
    with pytest.raises(ws_adapter.AdapterError, match="does not verify"):
        ws_adapter.verify_export(ex, trusted)


def test_unsigned_refused_without_the_flag_even_with_trusted_keys(exports, overlay, trusted):
    with pytest.raises(ws_adapter.AdapterError, match="unsigned"):
        ws_adapter.adapt(exports, overlay, EX, trusted_keys=trusted)


def test_signed_but_unverifiable_refused_without_the_flag(signed, overlay):
    with pytest.raises(ws_adapter.AdapterError, match="no trusted keys"):
        ws_adapter.adapt(signed, overlay, EX)
    spec, notes = ws_adapter.adapt(signed, overlay, EX, allow_unsigned=True)
    assert all(s["status"] == "not_verified" for s in spec["engagement"]["export_signatures"])


def test_example_mode_never_admits_a_bad_signature(signed, overlay, trusted):
    signed[1]["run"]["status"] = "accepted, edited"
    with pytest.raises(ws_adapter.AdapterError, match="content changed"):
        ws_adapter.adapt(signed, overlay, EX, allow_unsigned=True, trusted_keys=trusted)


def test_example_mode_records_unsigned_exports(exports, overlay):
    spec, _ = ws_adapter.adapt(exports, overlay, EX, allow_unsigned=True)
    assert [s["status"] for s in spec["engagement"]["export_signatures"]] == ["unsigned"] * 4


# ---------- the trusted key file and the command line ----------
def test_trusted_key_file_formats(tmp_path, key, trusted):
    kid, raw = next(iter(trusted.items()))
    pub = base64.b64encode(raw).decode()
    for n, data in enumerate(({"format": "rjl-workflow-evidence@1", "alg": "Ed25519", "keyId": kid, "publicKey": pub},
                              {"keys": [{"key_id": kid, "public_key": pub, "owner": "RJL Solutions"}]},
                              [{"key_id": kid, "public_key": pub}])):
        p = tmp_path / f"keys{n}.json"
        p.write_text(json.dumps(data))
        assert ws_adapter.load_trusted_keys(str(p)) == trusted


def test_trusted_key_file_refuses_a_wrong_key_id_or_a_private_key(tmp_path, trusted):
    kid, raw = next(iter(trusted.items()))
    pub = base64.b64encode(raw).decode()
    p = tmp_path / "keys.json"
    p.write_text(json.dumps({"keys": [{"key_id": "0" * 16, "public_key": pub}]}))
    with pytest.raises(ws_adapter.AdapterError, match="does not match"):
        ws_adapter.load_trusted_keys(str(p))
    p.write_text(json.dumps({"keys": [{"key_id": kid, "public_key": pub, "private_key": "..."}]}))
    with pytest.raises(ws_adapter.AdapterError, match="public key only"):
        ws_adapter.load_trusted_keys(str(p))


def test_command_line_verifies_with_trusted_keys(tmp_path, signed, trusted, capsys):
    kid, raw = next(iter(trusted.items()))
    keys = tmp_path / "trusted-keys.json"
    keys.write_text(json.dumps({"keys": [{"key_id": kid, "public_key": base64.b64encode(raw).decode()}]}))
    paths = []
    for n, ex in enumerate(signed):
        p = tmp_path / f"run-{n}.json"
        p.write_text(json.dumps(ex, ensure_ascii=False), encoding="utf-8")
        paths.append(str(p))
    ov = os.path.join(EX, "engagement-overlay.json")
    out = tmp_path / "spec.json"
    assert cli.main(["adapt", "--export", *paths, "--overlay", ov, "--base", EX, "--out", str(out), "--trusted-keys", str(keys)]) == 0
    assert f"signature verified: run {signed[0]['run']['id']}, key id {kid}" in capsys.readouterr().out
    spec = json.loads(out.read_text(encoding="utf-8"))
    assert {s["key_id"] for s in spec["engagement"]["export_signatures"]} == {kid}
    assert cli.main(["adapt", "--export", *paths, "--overlay", ov, "--base", EX, "--out", str(out)]) == 1  # no keys, no flag
    assert "no trusted keys" in capsys.readouterr().err
