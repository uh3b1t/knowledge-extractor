"""CLI: parse pytest test files into spec.json + spec.md."""
import argparse
import sys
from pathlib import Path
from .step_parser import parse_file
from .render_md import render


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="knowledge-extractor")
    ap.add_argument("path", help="test file or directory")
    ap.add_argument("--out", default="specs")
    ap.add_argument("--nl", action="store_true",
                    help="enrich with LLM natural language (Approach B)")
    args = ap.parse_args(argv)

    target = Path(args.path)
    files = sorted(target.rglob("test_*.py")) if target.is_dir() else [target]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    for f in files:
        try:
            ir = parse_file(str(f))
        except (SyntaxError, OSError, ValueError) as e:
            print(f"[skip] {f}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        (out_dir / f"{f.stem}.spec.json").write_text(ir.to_json(), encoding="utf-8")
        (out_dir / f"{f.stem}.spec.md").write_text(render(ir), encoding="utf-8")
        if args.nl:
            try:
                from .render_nl import enrich
                enrich(ir, out=out_dir, stem=f.stem)
            except ImportError:
                pass  # Approach B not installed; skip silently
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
