#!/usr/bin/env python
"""Ask the reference, speech and identity questions of a canto, one per model call.

Examples:
  # Print the first prompts (no model call)
  uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --show 3

  # Three runs of one condition; each resumes where it stopped
  uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --runs 3 --out tmp/x/base -m MODEL
  uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --runs 3 --out tmp/x/reading --reading v1 -m MODEL
  uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --runs 3 --out tmp/x/session --session -m MODEL

  # Score against ref/answers (no model call)
  uv run python interpretations/ask.py --score tmp/x/base tmp/x/reading tmp/x/session
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from dante_corpus import api as dc_api
from dante_corpus.harness import CorpusRunner, JsonlLog, add_harness_args, config_from_args
from dante_corpus.harness.llm import llm7shi_generate
from dante_corpus.harness.statusline import HarnessStatusLine

from dante_analyze import CantoAdapter, load_scenes
from dante_analyze.interpretation import load_clean_v1_readings, strip_reading_tags
from dante_analyze.checkpoint import scene_bodies
from dante_analyze.questions import PROMPTS, QuestionAdapter, Questions, Session, answers_path
from dante_analyze.scoring import score, usage


def line_range(text: str) -> tuple[int, int]:
    first, _, last = text.partition("-")
    found = int(first), int(last or first)
    if not 1 <= found[0] <= found[1]:
        raise argparse.ArgumentTypeError(f"not a line range: {text}")
    return found


def reading_source(value: str | None):
    """`v1` for the committed 03-reading, or a directory laid out like it."""
    if value is None:
        return None
    if value == "v1":
        return load_clean_v1_readings

    def load(canticle: str, canto: int) -> dict[tuple[int, int], str]:
        path = Path(value) / canticle / f"{canto:02}.txt"
        return {k: strip_reading_tags(body) for k, body in scene_bodies(path).items()}
    return load


def show(args, targets) -> None:
    readings = reading_source(args.reading)
    for canticle, canto in targets:
        _, scenes = load_scenes(canticle, canto)
        questions = Questions(CantoAdapter(canticle, canto, scenes), lines=args.lines,
                              readings=readings(canticle, canto) if readings else None)
        for index, q in enumerate(questions.ask()):
            if index < args.show:
                print(f"=== {canticle} {canto} {q.id}\n{q.prompt()}\n")


def ask(args, targets) -> bool:
    readings = reading_source(args.reading)
    if readings:
        for canticle, canto in targets:
            if not readings(canticle, canto):
                raise SystemExit(f"no reading for {canticle} {canto}")
    passed = True
    for index in range(1, args.runs + 1):
        root = args.out / f"run{index}"
        args.log_path = str(root / "run.jsonl")
        config = config_from_args(args, prompt_digest=PROMPTS.digest())
        step, steps = args.step or (1, 1)      # each command of the Makefile makes `--runs` runs
        config.step = (step - 1) * args.runs + index, steps * args.runs
        status = HarnessStatusLine(run_started_at=config.started_at) if HarnessStatusLine else None
        with JsonlLog(root / "requests.jsonl", append=config.log_append) as requests:
            generate = llm7shi_generate(
                model=config.model, temperature=config.temperature, quiet=not config.verbose,
                file=status.stream if status else sys.stderr, request_log=requests.stream,
                min_send_interval=config.min_send_interval, max_length=config.max_length)
            session = Session(generate) if args.session else None
            report = CorpusRunner().run(
                targets, adapter=QuestionAdapter(root, lines=args.lines, readings=readings, session=session,
                                                 screen=status.stream if status else sys.stderr),
                config=config, generate=session or generate, status_line=status)
        passed &= report.gate_passed
    return passed


def print_scores(folders: list[Path], details: bool) -> None:
    """One line per run of each condition, summed over the passages below its folder."""
    for folder in folders:
        found_runs: dict[str, list[Path]] = {}
        for path in sorted(folder.rglob("run*")):
            if path.is_dir():
                found_runs.setdefault(path.name, []).append(path)
        print(folder)
        for name, runs in sorted(found_runs.items()):
            answers, figures, used, wrong, unscored = Counter(), Counter(), Counter(), [], []
            for run in runs:
                used.update(usage(run / "requests.jsonl"))
                for canticle in dc_api.VALID_CANTICLES:
                    for path in sorted((run / canticle).glob("*.jsonl")):
                        found = score(path, canticle, int(path.stem))
                        answers += found.answers
                        figures += found.figures
                        wrong += [f"{path.stem} {x}" for x in found.wrong]
                        unscored += [f"{path.stem} {x}" for x in found.unscored]
            total = Counter()
            for (_, state), n in answers.items():
                total[state] += n
            print(f"  {name}: answers {total['right']} right, {total['wrong']} wrong, "
                  f"{total['unscored']} unscored; figures {figures['right']} right, "
                  f"{figures['wrong']} wrong, {figures['open']} open; "
                  f"{used.get('calls', 0):.0f} calls, {used.get('thought_tokens', 0):.0f} thought tokens, "
                  f"{used.get('duration_seconds', 0) / 60:.1f} min")
            kinds = sorted({k for k, _ in answers})
            print("    " + ", ".join(f"{k} {answers[k, 'right']}/"
                                     f"{answers[k, 'right'] + answers[k, 'wrong']}" for k in kinds))
            if details:
                for x in wrong:
                    print(f"    wrong     {x}")
                for x in unscored:
                    print(f"    unscored  {x}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticles", nargs="*", metavar="canticle", help="inferno / purgatorio / paradiso")
    ap.add_argument("-c", "--cantos", help=dc_api.CANTO_SPEC_HELP)
    ap.add_argument("--lines", type=line_range, help="only questions about these verses, e.g. 82-99")
    ap.add_argument("--reading", help="show the prose reading of the scene: `v1`, or a directory like 03-reading")
    ap.add_argument("--session", action="store_true", help="one conversation per canto instead of independent calls")
    ap.add_argument("--runs", type=int, default=1, help="repetitions, in OUT/run1, OUT/run2...")
    ap.add_argument("--out", type=Path, help="directory for answers and logs")
    ap.add_argument("--show", type=int, default=0, metavar="N", help="print the first N prompts and stop")
    ap.add_argument("--score", nargs="+", type=Path, metavar="DIR", help="score finished runs and stop")
    ap.add_argument("--details", action="store_true", help="with --score: list the wrong answers")
    add_harness_args(ap)
    args = ap.parse_args()

    if args.score:
        print_scores(args.score, args.details)
        return 0
    if not args.canticles or set(args.canticles) - set(dc_api.VALID_CANTICLES):
        ap.error("name one or more canticles: " + ", ".join(dc_api.VALID_CANTICLES))
    if err := dc_api.check_canto_spec(args.canticles, args.cantos):
        ap.error(err)
    targets = [(c, n) for c in args.canticles for n in dc_api.select_cantos(c, args.cantos)]
    if args.show:
        show(args, targets)
        return 0
    if args.dry_run or args.log_path:
        ap.error("use --show N to look at prompts; logs go to --out")
    if not args.model or not args.out:
        ap.error("give -m MODEL and --out DIR (or --show N, or --score DIR)")
    return 0 if ask(args, targets) else 3      # 3: some question stayed unanswered


if __name__ == "__main__":
    raise SystemExit(main())
