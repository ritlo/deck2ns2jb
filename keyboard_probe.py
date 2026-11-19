#!/usr/bin/env python3
"""Send a fixed keyboard diagnostic to a blank SmileBASIC editor."""

import argparse
import os
from pathlib import Path
import re
import select
import stat
import sys
import time


SAMPLE = "'Ab1!?\n  'Cd2+-\n  'Ef3_=\n'Gh4/#"
NEUTRAL = bytes(8)
SHIFT = 0x02
ENTER, BACKSPACE, SPACE = 0x28, 0x2A, 0x2C
KEY_HOLD = 0.025
KEY_GAP = 0.035
ENTER_GAP = 0.250
CONFIGURATION_TIMEOUT = 15
REPORT_TIMEOUT = 1
GADGET = Path("/sys/kernel/config/usb_gadget/gadget-deck")

# Fixed US keyboard usages. SmileBASIC auto-caps bare letter keys.
# Enter inherits the current indent. Line three needs no extra spaces.
SAMPLE_KEYS = (
    (0, 0x34), (0, 0x04), (SHIFT, 0x05), (0, 0x1E), (SHIFT, 0x1E), (SHIFT, 0x38), (0, ENTER),
    (0, SPACE), (0, SPACE),
    (0, 0x34), (0, 0x06), (SHIFT, 0x07), (0, 0x1F), (SHIFT, 0x2E), (0, 0x2D), (0, ENTER),
    (0, 0x34), (0, 0x08), (SHIFT, 0x09), (0, 0x20), (SHIFT, 0x2D), (0, 0x2E), (0, ENTER),
    (0, BACKSPACE), (0, BACKSPACE),
    (0, 0x34), (0, 0x0A), (SHIFT, 0x0B), (0, 0x21), (0, 0x38), (SHIFT, 0x20),
)


def find_keyboard(gadget=GADGET, sys_root=Path("/sys"), dev_root=Path("/dev")):
    function = gadget / "functions" / "hid.keyboard"
    config = gadget / "configs" / "c.1"
    links = {entry.name for entry in config.iterdir() if entry.is_symlink()}
    if links != {"hid.keyboard"} or (config / "hid.keyboard").resolve() != function:
        raise ValueError("Enable the GadgetDeck keyboard only before running the probe.")
    length = (function / "report_length").read_text().strip()
    descriptor = (function / "report_desc").read_bytes()
    if length != "8" or not descriptor.startswith(bytes.fromhex("05 01 09 06 A1 01")):
        raise ValueError("GadgetDeck's keyboard function must use eight-byte keyboard reports.")

    number = (function / "dev").read_text().strip()
    if not re.fullmatch(r"[0-9]+:[0-9]+", number):
        raise ValueError("Missing device number for GadgetDeck's keyboard.")
    device_name = (sys_root / "dev" / "char" / number).resolve(strict=True).name
    if not re.fullmatch(r"hidg[0-9]+", device_name):
        raise ValueError(f"Unexpected HID device name: {device_name}")

    controller = (gadget / "UDC").read_text().strip()
    if not controller:
        raise ValueError("GadgetDeck is not bound to a USB controller. Check the Deck's USB DRD setting.")
    major, minor = (int(part) for part in number.split(":"))
    state = sys_root / "class" / "udc" / controller / "state"
    return dev_root / device_name, os.makedev(major, minor), state


def wait_for_configuration(state):
    deadline = time.monotonic() + CONFIGURATION_TIMEOUT
    while state.read_text().strip() != "configured":
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("USB host did not configure the keyboard. Check the dock and data cable.")
        time.sleep(min(0.05, remaining))


def wait_for_idle(poller, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("HID report did not drain. Check the USB connection.")
    events = poller.poll(max(1, int(remaining * 1000)))
    if not events:
        raise TimeoutError("HID report did not drain. Check the USB connection.")
    _, flags = events[0]
    if flags & (select.POLLERR | select.POLLHUP | select.POLLNVAL) or not flags & select.POLLOUT:
        raise OSError("HID endpoint became unavailable.")


def write_report(fd, poller, report):
    # f_hid accepts one request at a time and returns before it completes.
    deadline = time.monotonic() + REPORT_TIMEOUT
    while True:
        try:
            written = os.write(fd, report)
        except BlockingIOError:
            wait_for_idle(poller, deadline)
            continue
        if written != len(report):
            raise OSError(f"Short HID write ({written}/{len(report)} bytes).")
        wait_for_idle(poller, deadline)
        return


def check_configuration(state):
    if state.read_text().strip() != "configured":
        raise OSError("The USB host lost its keyboard configuration.")


def send_sample(fd, poller, state):
    write_report(fd, poller, NEUTRAL)
    check_configuration(state)
    try:
        for modifier, key in SAMPLE_KEYS:
            write_report(fd, poller, bytes((modifier, 0, key, 0, 0, 0, 0, 0)))
            time.sleep(KEY_HOLD)
            write_report(fd, poller, NEUTRAL)
            time.sleep(ENTER_GAP if key == ENTER else KEY_GAP)
        check_configuration(state)
    except (OSError, KeyboardInterrupt):
        try:
            write_report(fd, poller, NEUTRAL)
        except OSError as error:
            print(f"Could not confirm key release: {error}", file=sys.stderr)
        raise


def run_probe():
    device, expected_number, state = find_keyboard()
    fd = os.open(device, os.O_WRONLY | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISCHR(info.st_mode) or info.st_rdev != expected_number:
            raise OSError(f"{device} is not GadgetDeck's keyboard device.")
        poller = select.poll()
        poller.register(fd, select.POLLOUT)
        print(f"Waiting for a configured USB host on {device}…", file=sys.stderr, flush=True)
        wait_for_configuration(state)
        send_sample(fd, poller, state)
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="send the sample to GadgetDeck instead of previewing it")
    if not parser.parse_args(argv).send:
        print(SAMPLE)
        return 0

    try:
        run_probe()
    except KeyboardInterrupt:
        print("Probe interrupted. Clear any partial sample before retrying.", file=sys.stderr)
        return 130
    except FileNotFoundError as error:
        print(f"Missing GadgetDeck or USB device path: {error.filename}", file=sys.stderr)
        print("Check that the GadgetDeck base and keyboard services are active.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"Probe stopped: {error}", file=sys.stderr)
        return 1
    print("Reports queued and drained. Compare the editor with the expected lines below.")
    print(SAMPLE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
