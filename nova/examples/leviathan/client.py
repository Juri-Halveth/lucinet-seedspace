"""Portable command entry for just the NOVA peer capability."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from halveth_nova.leviathan.arguments import configure


def main():
    parser = argparse.ArgumentParser(prog="leviathan", description="LEVIATHAN Drop 1")
    parser.add_argument("--workspace", required=True)
    from halveth_nova.leviathan import integration
    actions = configure(parser)
    integration.configure(actions.add_parser("netz", help="Search received sources and the public snapshot"))
    args = parser.parse_args()
    try:
        from halveth_nova.leviathan.commands import run
        result = integration.run_cli(args) if args.action == "netz" else run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        if args.action == "netz":
            return 0 if result["state"] == "OK" else 3
        return 0
    except ModuleNotFoundError as exc:
        if exc.name == "cryptography":
            print('LEVIATHAN requires Python cryptography >= 40. See START_HIER.md.', file=sys.stderr)
            return 2
        raise
    except Exception as exc:
        print(f"LEVIATHAN: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
