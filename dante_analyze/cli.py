"""The commands `view` and `journey`, each computed when it is asked for."""
import sys

from . import journey, view

COMMANDS = {"view": (view.main, "what each scene holds: where, who, and who does what"),
            "journey": (journey.main, "places, who comes and goes, and the scenes cut by them")}


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name in COMMANDS:
        return COMMANDS[name][0](sys.argv[2:], prog=f"dante-analyze {name}")
    asked = name in ("-h", "--help")
    print("usage: dante-analyze <command> <canticle> <canto> [-h]\n\n" + "\n".join(f"  {k:8} {about}" for k, (_, about) in COMMANDS.items()),
          file=sys.stdout if asked else sys.stderr)
    return 0 if asked else 2


if __name__ == "__main__":
    raise SystemExit(main())
