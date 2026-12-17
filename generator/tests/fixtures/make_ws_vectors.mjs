// Test vectors for the adapter's signature verification, made with Node.js the way Workflow Studio signs run evidence
// exports (src/lib/evidence-signing.ts: canonicalJson, then Ed25519 over "format\nsignedAt\nsha256"). The key pair is
// generated for the run and discarded; only public outputs are printed. Run from the repository root:
//   node generator/tests/fixtures/make_ws_vectors.mjs examples/insurer-operating-model/ws-export/run-3-*.json \
//     examples/insurer-operating-model/ws-export/run-{1,2,4}-*.json
// and copy the output into ws-signature-vectors.json (export_sha256, canonical_output, canonical_sha256, node_signed).
import { readFileSync } from "node:fs";
import { createHash, generateKeyPairSync, sign } from "node:crypto";
const FORMAT = "rjl-workflow-evidence@1";
function canonicalJson(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value) ?? "null";
  if (Array.isArray(value)) return "[" + value.map((v) => (v === undefined ? "null" : canonicalJson(v))).join(",") + "]";
  const entries = Object.entries(value).filter(([, v]) => v !== undefined).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return "{" + entries.map(([k, v]) => JSON.stringify(k) + ":" + canonicalJson(v)).join(",") + "}";
}
const out = { exports: {} };
for (const f of process.argv.slice(2)) {
  const { integrity, ...ev } = JSON.parse(readFileSync(f, "utf8"));
  out.exports[f.split("/").pop()] = createHash("sha256").update(canonicalJson(ev)).digest("hex");
}
const tricky = JSON.parse(readFileSync(new URL("./canonical-json-input.json", import.meta.url), "utf8"));
out.tricky_canonical = canonicalJson(tricky);
out.tricky_sha256 = createHash("sha256").update(canonicalJson(tricky)).digest("hex");
const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const raw = publicKey.export({ format: "der", type: "spki" }).subarray(-32);
const f = process.argv[2];
const { integrity, ...ev } = JSON.parse(readFileSync(f, "utf8"));
const sha256 = createHash("sha256").update(canonicalJson(ev)).digest("hex");
const signedAt = "2026-12-17T12:00:00.000Z";
const signature = sign(null, Buffer.from(`${FORMAT}\n${signedAt}\n${sha256}`), privateKey).toString("base64");
out.node_signed = { file: f.split("/").pop(), integrity: { format: FORMAT, alg: "Ed25519", keyId: createHash("sha256").update(raw).digest("hex").slice(0, 16), publicKey: raw.toString("base64"), signedAt, sha256, signature, verify: "https://rjlsol.com/workflow/api/evidence-key" } };
console.log(JSON.stringify(out, null, 1));
