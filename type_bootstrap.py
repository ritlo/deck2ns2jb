#!/usr/bin/env python3
"""Type the upstream ns2jb bootstrap.bas into a SmileBASIC 4 editor on a Switch 2.

bootstrap.bas is so1anum/ns2jb's bootstrap, downloaded from upstream next to
this script (see README). The default run validates it against the copy verified
in RESEARCH.md and prints the typing plan. --send types the plan through
GadgetDeck's keyboard function; --file reads a different local copy.
"""

import argparse
import hashlib
import os
from pathlib import Path
import select
import stat
import sys
import time

import keyboard_probe as probe

# so1anum/ns2jb bootstrap, downloaded byte-for-byte from upstream (see README).
# https://gitlab.com/so1anum/ns2jb/-/raw/main/bootstrap.bas?ref_type=heads
BOOTSTRAP = Path(__file__).resolve().with_name("bootstrap.bas")
PROGRESS_EVERY = 250

# Dry-run numbers for the bootstrap.bas copy verified in RESEARCH.md.
RESEARCH_SHA256 = "36bb765e53bb7b761b7e5ff6256283a019e34e96381ccb17685dd99aa64e8140"
RESEARCH_STATS = {
    "bytes": 8263,
    "lines": 240,
    "enters": 239,
    "adjustments": 0,
    "strokes": 8263,
}

TAB, ENTER, BACKSPACE, SPACE = 0x2B, 0x28, 0x2A, 0x2C

# Punctuation rows: plain and shifted characters share one HID usage.
UNSHIFTED_PUNCT = {
    "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31,
    ";": 0x33, "'": 0x34, "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38,
}
SHIFTED_PUNCT = {
    "_": 0x2D, "+": 0x2E, "{": 0x2F, "}": 0x30, "|": 0x31,
    ":": 0x33, '"': 0x34, "<": 0x36, ">": 0x37, "~": 0x35, "?": 0x38,
}
SHIFTED_DIGITS = {
    "!": 0x1E, "@": 0x1F, "#": 0x20, "$": 0x21, "%": 0x22,
    "^": 0x23, "&": 0x24, "*": 0x25, "(": 0x26, ")": 0x27,
}


def encode(byte):
    """Map one ASCII byte to a (modifier, usage) HID boot-keyboard stroke.

    Port of mac2jb's sender.c encode(). SmileBASIC's editor auto-caps, so a
    bare letter key lands UPPERCASE and Shift+letter lands lowercase: 'a' is
    sent as Shift+A and 'A' as a bare key.
    """
    char = chr(byte)
    if "a" <= char <= "z":
        return probe.SHIFT, 0x04 + byte - ord("a")
    if "A" <= char <= "Z":
        return 0, 0x04 + byte - ord("A")
    if "1" <= char <= "9":
        return 0, 0x1E + byte - ord("1")
    if char == "0":
        return 0, 0x27
    if char == "\n":
        return 0, ENTER
    if char == "\t":
        return 0, TAB
    if char == " ":
        return 0, SPACE
    if char in UNSHIFTED_PUNCT:
        return 0, UNSHIFTED_PUNCT[char]
    if char in SHIFTED_PUNCT:
        return probe.SHIFT, SHIFTED_PUNCT[char]
    if char in SHIFTED_DIGITS:
        return probe.SHIFT, SHIFTED_DIGITS[char]
    raise ValueError(f"byte 0x{byte:02X} cannot be typed on a US keyboard")


def build_plan(data):
    """Expand bootstrap.bas bytes into HID strokes. Returns (strokes, stats).

    SmileBASIC's auto-indent carries the previous line's leading spaces into
    each new line, so at every line start the plan emits Backspace or Space
    strokes to reconcile the inherited indent with the line's real indent.
    Raises ValueError for an empty file or a byte encode() cannot type.
    """
    if not data:
        raise ValueError("bootstrap.bas is empty.")
    strokes = []
    keys = enters = adjustments = 0
    indent = 0
    line_start = True
    i = 0
    while i < len(data):
        if line_start:
            desired = 0
            while i + desired < len(data) and data[i + desired] == 0x20:
                desired += 1
            while indent > desired:
                strokes.append((0, BACKSPACE))
                indent -= 1
                adjustments += 1
            while indent < desired:
                strokes.append((0, SPACE))
                indent += 1
                adjustments += 1
            i += desired
            line_start = False
            if i >= len(data):
                break
        byte = data[i]
        i += 1
        try:
            strokes.append(encode(byte))
        except ValueError:
            line = data.count(b"\n", 0, i - 1) + 1
            column = i - 1 - data.rfind(b"\n", 0, i - 1)
            hint = " — the file may have CRLF line endings" if byte == 0x0D else ""
            raise ValueError(
                f"bootstrap.bas line {line}, column {column}: byte 0x{byte:02X}"
                f" cannot be typed on a US keyboard{hint}."
            ) from None
        if byte == 0x0A:
            enters += 1
            line_start = True
        else:
            keys += 1
    stats = {
        "bytes": len(data),
        "lines": data.count(b"\n") + 1,
        "keys": keys,
        "enters": enters,
        "adjustments": adjustments,
        "strokes": len(strokes),
    }
    return strokes, stats


def research_report(data, stats):
    """Compare the file with the RESEARCH.md-verified copy.

    Returns (sha256, warnings). A different hash only warns; the same hash with
    different stats means this typer disagrees with the verified dry run.
    """
    digest = hashlib.sha256(data).hexdigest()
    if digest != RESEARCH_SHA256:
        return digest, [
            f"bootstrap.bas sha256 {digest} does not match the copy verified"
            f" in RESEARCH.md ({RESEARCH_SHA256}); the file differs, so those"
            " dry-run numbers no longer apply."
        ]
    wrong = [
        f"{name} is {stats[name]}, RESEARCH.md verified {expected}"
        for name, expected in RESEARCH_STATS.items()
        if stats[name] != expected
    ]
    if wrong:
        raise RuntimeError(
            "the typing plan for the verified bootstrap.bas disagrees with"
            " RESEARCH.md: " + "; ".join(wrong)
        )
    return digest, []


def send_strokes(fd, poller, state, strokes, lines):
    """Play the plan into the HID gadget, one key down plus release per stroke."""
    total = len(strokes)
    probe.write_report(fd, poller, probe.NEUTRAL)
    probe.check_configuration(state)
    enters_sent = 0
    try:
        for index, (modifier, key) in enumerate(strokes, start=1):
            probe.write_report(fd, poller, bytes((modifier, 0, key, 0, 0, 0, 0, 0)))
            time.sleep(probe.KEY_HOLD)
            probe.write_report(fd, poller, probe.NEUTRAL)
            time.sleep(probe.ENTER_GAP if key == ENTER else probe.KEY_GAP)
            if key == ENTER:
                enters_sent += 1
            if index % PROGRESS_EVERY == 0:
                probe.check_configuration(state)
                print(f"typed {index}/{total} strokes, line {enters_sent + 1}/{lines}",
                      file=sys.stderr, flush=True)
        probe.check_configuration(state)
    except (OSError, KeyboardInterrupt):
        try:
            probe.write_report(fd, poller, probe.NEUTRAL)
        except OSError as error:
            print(f"Could not confirm key release: {error}", file=sys.stderr)
        raise


def run_sender(strokes, lines):
    """Open GadgetDeck's keyboard and type the whole plan."""
    device, expected_number, state = probe.find_keyboard()
    fd = os.open(device, os.O_WRONLY | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISCHR(info.st_mode) or info.st_rdev != expected_number:
            raise OSError(f"{device} is not GadgetDeck's keyboard device.")
        poller = select.poll()
        poller.register(fd, select.POLLOUT)
        print(f"Waiting for a configured USB host on {device}…", file=sys.stderr, flush=True)
        probe.wait_for_configuration(state)
        send_strokes(fd, poller, state, strokes, lines)
    finally:
        os.close(fd)


def plural(count, word):
    """Spell a count with its noun, e.g. "228 Enters" or "1 Enter"."""
    return f"{count} {word}{'s' if count != 1 else ''}"


def print_summary(stats, digest, warnings):
    """Print the plan summary for both dry runs and sends."""
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    verdict = "matches the RESEARCH.md copy" if not warnings else "differs from the RESEARCH.md copy"
    print(f"bootstrap.bas: {stats['bytes']} bytes, {stats['lines']} lines, sha256 {digest} ({verdict}).")
    print(
        f"Typing plan: {plural(stats['strokes'], 'HID stroke')} —"
        f" {plural(stats['keys'], 'key')}, {plural(stats['enters'], 'Enter')},"
        f" {plural(stats['adjustments'], 'indent adjustment')}."
    )
    seconds = (
        (stats["strokes"] - stats["enters"]) * (probe.KEY_HOLD + probe.KEY_GAP)
        + stats["enters"] * (probe.KEY_HOLD + probe.ENTER_GAP)
    )
    print(
        f"ETA ≈ {seconds / 60:.1f} min at the conservative pacing"
        f" ({probe.KEY_HOLD * 1000:g} ms hold, {probe.KEY_GAP * 1000:g} ms gap,"
        f" {probe.ENTER_GAP * 1000:g} ms after Enter)."
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--send", action="store_true",
        help="type the plan through GadgetDeck's keyboard instead of only printing it",
    )
    parser.add_argument(
        "--file", type=Path, metavar="PATH", default=BOOTSTRAP,
        help="read a different bootstrap.bas instead of the local copy next to this script",
    )
    arguments = parser.parse_args(argv)

    try:
        data = arguments.file.read_bytes()
        strokes, stats = build_plan(data)
        digest, warnings = research_report(data, stats)
    except FileNotFoundError as error:
        print(f"Could not read {arguments.file}: {error.strerror}.", file=sys.stderr)
        if arguments.file == BOOTSTRAP:
            print(
                "Download bootstrap.bas from https://gitlab.com/so1anum/ns2jb "
                "(see README Install).",
                file=sys.stderr,
            )
        return 1
    except OSError as error:
        print(f"Could not read bootstrap.bas: {error}.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Refusing to type: {error}", file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(f"Typer bug: {error}", file=sys.stderr)
        return 1

    print_summary(stats, digest, warnings)
    if not arguments.send:
        print("Dry run only. Run again with --send to type it into the SmileBASIC editor.")
        return 0

    try:
        run_sender(strokes, stats["lines"])
    except KeyboardInterrupt:
        print(
            "Typing interrupted. Keys released where possible; clear the"
            " partial program before retrying.",
            file=sys.stderr,
        )
        return 130
    except FileNotFoundError as error:
        print(f"Missing GadgetDeck or USB device path: {error.filename}", file=sys.stderr)
        print("Check that the GadgetDeck base and keyboard services are active.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"Typer stopped: {error}", file=sys.stderr)
        return 1
    print(f"Sent {plural(stats['strokes'], 'HID stroke')}.")
    print("Check the editor before saving — missed keys are a documented failure mode.")
    print("Then press X → Direct mode and type SAVE \"NS2\"; the Direct-mode commands are still manual.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
