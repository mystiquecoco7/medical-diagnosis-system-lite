"""Render honest, line-safe progress for local training commands."""

import sys


def training_progress(label, current, total, detail="", *, finished=False, log=True):
    if total <= 0 or not 0 <= current <= total:
        raise ValueError("Invalid progress count")
    interactive = sys.stdout.isatty()
    if not (interactive or finished or log):
        return
    width = 24
    completed = current * width // total
    bar = "#" * completed + "-" * (width - completed)
    line = f"{label} [{bar}] {current}/{total} ({current / total:.0%})  {detail}".rstrip()
    if interactive:
        print("\r" + line.ljust(112), end="\n" if finished or current == total else "", flush=True)
    else:
        print(line, flush=True)
