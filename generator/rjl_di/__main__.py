"""RJL Decision Intelligence generator command line.

  check   SPEC [--base DIR]                      run the checker; exit 1 on any failure
  render  SPEC --out DIR [--base DIR]            render the deck and the evidence workbook (refused if the check fails)
  adapt   --export RUN.json ... --overlay OVERLAY.json --base DIR --out SPEC [--trusted-keys KEYS.json] [--allow-unsigned]
  build   --export RUN.json ... --overlay OVERLAY.json --base DIR --out DIR [--trusted-keys KEYS.json] [--allow-unsigned] [--name NAME]
                                                 adapt + check + render, the "Generate the deliverable pack" step
          --trusted-keys: Workflow Studio public keys; each signed export is verified against them
          --allow-unsigned: example mode; accepts unsigned exports, or signed ones without --trusted-keys
  recheck SPEC                                   re-check excerpts of public https sources (no local or private hosts)
  template MASTER.pptx OUT.pptx                  rebuild the RJL template from the master deck

Run with the generator folder as the working directory: python -I rjl-di.py <command> ...
"""
import argparse
import hashlib
import json
import os
import sys

from . import checks, pptx_render, recheck, template, ws_adapter, xlsx_render


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _render(spec, out_dir, base, name):
    deck = os.path.join(out_dir, f"{name}.pptx")
    book = os.path.join(out_dir, f"{name}-evidence.xlsx")
    trace = pptx_render.render(spec, deck, base)
    xlsx_render.render(spec, book, base, trace)
    report = checks.check(spec, base).report()
    with open(os.path.join(out_dir, "check-report.txt"), "w", encoding="utf-8") as f:
        f.write(report + "\n")
    for p in (deck, book):
        print(f"{p}  sha256 {_sha(p)}")
    print(report.splitlines()[-1])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rjl-di", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("spec"); c.add_argument("--base")
    r = sub.add_parser("render"); r.add_argument("spec"); r.add_argument("--out", required=True); r.add_argument("--base"); r.add_argument("--name", default="deliverable")
    for name in ("adapt", "build"):
        a = sub.add_parser(name)
        a.add_argument("--export", nargs="+", required=True)
        a.add_argument("--overlay", required=True)
        a.add_argument("--base", required=True)
        a.add_argument("--out", required=True)
        a.add_argument("--trusted-keys", help="JSON file of trusted Workflow Studio public keys (key id and public key)")
        a.add_argument("--allow-unsigned", action="store_true")
        a.add_argument("--name", default="deliverable")
    k = sub.add_parser("recheck"); k.add_argument("spec")
    t = sub.add_parser("template"); t.add_argument("master"); t.add_argument("out")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        res = checks.check(checks.load(args.spec), args.base or os.path.dirname(os.path.abspath(args.spec)))
        print(res.report())
        return 0 if res.ok else 1
    if args.cmd == "render":
        spec = checks.load(args.spec)
        try:
            _render(spec, args.out, args.base or os.path.dirname(os.path.abspath(args.spec)), args.name)
        except pptx_render.RenderRefused as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    if args.cmd in ("adapt", "build"):
        with open(args.overlay, encoding="utf-8") as f:
            overlay = json.load(f)
        try:
            trusted = ws_adapter.load_trusted_keys(args.trusted_keys) if args.trusted_keys else None
            spec, notes = ws_adapter.adapt(ws_adapter.load_exports(args.export), overlay, args.base, args.allow_unsigned, trusted)
        except ws_adapter.AdapterError as e:
            print(f"adapter refused: {e}", file=sys.stderr)
            return 1
        for n in notes:
            print("note:", n)
        if args.cmd == "adapt":
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(spec, f, indent=1, ensure_ascii=False)
            res = checks.check(spec, args.base)
            print(res.report())
            return 0 if res.ok else 1
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, f"{args.name}-spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, indent=1, ensure_ascii=False)
        try:
            _render(spec, args.out, args.base, args.name)
        except pptx_render.RenderRefused as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    if args.cmd == "recheck":
        for row in recheck.recheck(checks.load(args.spec)):
            print(json.dumps(row))
        return 0
    if args.cmd == "template":
        print(template.build(args.master, args.out))
        return 0


if __name__ == "__main__":
    sys.exit(main())
