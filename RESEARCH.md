# Research: typing the ns2jb `bootstrap.bas` into a Switch 2 from a Steam Deck

Verification update: [The USB keyboard probe](README.md) checks the Deck-to-Switch
connection using four SmileBASIC comment lines. GadgetDeck defines eight-byte
keyboard reports but does not advertise boot-keyboard mode. Linux accepting a
HID write means the report was queued, so check the text in the editor to confirm
receipt. Nintendo documents the dock USB port for keyboard use in TV mode.
With the boot-protocol advertisement fix, the probe types the expected lines into
the SmileBASIC editor and two full laptop captures show zero transport loss (see
the README Verification log).

Date: 2026-11-19 (updated 2026-12-22)
Status: implemented. The Deck-side probe and bootstrap typer are built and the
USB transport/editor rules are hardware-verified. The upstream `bootstrap.bas` was
updated to the 240-line Deck-to-Switch RPC version on 2026-12-22; it passes the
offline dry run and tests and was verified on a Switch 2 on 2026-12-23. The
bootstrap is downloaded from ns2jb on demand and is not redistributed in this
repo.

## Goal

Steam Deck (GadgetDeck installed, BIOS USB Dual Role = DRD) → USB-C cable →
Nintendo Switch 2. The Deck acts as a USB HID keyboard and types the 240-line
`bootstrap.bas` from so1anum/ns2jb into SmileBASIC 4's editor, then the per-run
Direct-mode commands, replacing the "type 240 lines by hand" step.

## TL;DR — the way

The Switch 2 accepts a USB keyboard (System Settings → Controllers & Accessories →
USB Keyboard) and SmileBASIC 4 has no file import, so the bootstrap must be *typed*.
mac2jb (cpypwn, Apple Silicon Mac) already proves a Linux-style USB gadget keyboard
can do the typing over a USB-C cable. GadgetDeck already exposes exactly that kind
of keyboard HID from the Steam Deck (configfs `gadget-deck`, `/dev/hidg*` chmod
0666 by `gadget-deck-manager.py`). So a script on the Deck writes raw 8-byte HID
keyboard reports — a 1:1 port of mac2jb's verified `sender.c` — while the Deck can
also run the Node.js exploit host itself.

## Sources / local artifacts

- so1anum/ns2jb (the exploit host this project targets; 240-line RPC bootstrap):
  https://gitlab.com/so1anum/ns2jb — README + `bootstrap.bas` (five-argument START)
- kurumuz/ns2jb (original upstream; older 229-line bootstrap):
  https://gitlab.com/kurumuz/ns2jb
- cpypwn/mac2jb: https://github.com/cpypwn/mac2jb — `sender.c` (verified typer),
  `commands.c` (post-bootstrap commands), README (power direction, US-English
  keyboard, 10 ms/key, LOAD second-Enter), `docs/USB_TIMING.md`
- Frederic98/GadgetDeck: https://github.com/Frederic98/GadgetDeck — gadget manager,
  services, `usb_gadget` package usage
- NiftyNova/GPUBrewLauncher `smilebasic/pico-keyboard` (bundled in mac2jb/vendor):
  RP2040 CircuitPython typer — conservative timing defaults + "English (US) for the
  Switch USB keyboard language"
- mhzsajan/ns2jb: https://github.com/mhzsajan/ns2jb — Linux/Windows route, "you type
  the bootstrap yourself", 240 lines
- thec0de.com/switch2loader — dock USB-A keyboard path (NXHID from a Switch 1) and
  the active brick-failure analysis warning
- GoNintendo — firmware 23.5.0 (Nov 11, 2026) patches the exploit and forces update
  for SmileBASIC/Civ7 while online; tgames.fr — SmileBASIC 4 pulled from US eShop
  Oct 23, 2026; switch2unlock.com — jailbreak status/guide
- Local scratch clones of the projects above were used during research only;
  they are not required to use this repo.

## The typing protocol (verified rules from mac2jb `sender.c`)

Report format: standard 8-byte HID boot-keyboard report
`[modifier_byte, 0x00, key_usage, 0,0,0,0,0]`, then an all-zero release report.
LeftShift modifier = `0x02`. Enter = usage `0x28`, Backspace = `0x2A`, Space = `0x2C`.

Three non-obvious rules:

1. **Case inversion (SmileBASIC editor auto-caps).** A bare letter key lands as
   UPPERCASE; Shift+letter lands as lowercase. `encode('a')` → Shift+usage, and
   `encode('A')` → bare usage. Getting this backwards corrupts every lowercase
   string/comment and every uppercase keyword.
2. **Auto-indent reconciliation.** After Enter, the editor carries the previous
   line's leading spaces into the new line. At each line start, compute desired
   indent, then emit Backspaces (0x2A) / Spaces (0x2C) to fix what the editor
   already inserted (track `inherited_indent`). This bootstrap needs none (every
   line starts in column 1).
3. **US layout mandatory.** Switch 2 USB keyboard language must be English (US).
   Verified: bootstrap.bas is 8,263 bytes, 240 lines, pure printable US-ASCII
   (`!"#$&'()*+,-./0-9:;<=>A-Z[]a-z|` + newlines) — full coverage, no tabs.

Encode table (port of `sender.c encode()`):

| input | HID usage | mods |
|---|---|---|
| `a`–`z` | 0x04 + idx | Shift (0x02) — produces lowercase on screen |
| `A`–`Z` | 0x04 + idx | none — produces uppercase on screen |
| `1`–`9` | 0x1E + idx | none |
| `0` | 0x27 | none |
| `\n` | 0x28 | none |
| `\t` | 0x2B | none (unused in bootstrap.bas) |
| space | 0x2C | none |
| `- = [ ] \ ; ' \` , . /` | 0x2D,0x2E,0x2F,0x30,0x31,0x33,0x34,0x35,0x36,0x37,0x38 | none |
| `_ + { } \| : " < > ~` | same codes as above, per index | Shift |
| `! @ # $ % ^ & * (` | 0x1E..0x26 | Shift |
| `)` | 0x27 | Shift |

Timing profiles (both hardware-verified, on different rigs):

- mac2jb stock: 0 ms hold, 10 ms release gap, HS bInterval 10 (64 ms polls);
  1 s wait after the LOAD-confirm Enter before RUN. Failure mode on record
  (`docs/USB_TIMING.md`): the experimental fast profile *dropped one Enter* on a
  228-line transfer, silently joining two lines while the character count still
  matched. A successful USB write does not prove the editor accepted the key.
- pico-keyboard conservative: 25 ms hold, 35 ms gap, 250 ms line delay, 15 s start
  delay after cable connect. Defaults "favor reliable entry".

Dry-run verification performed on the real so1anum `bootstrap.bas`
(sha256 `36bb765e53bb7b761b7e5ff6256283a019e34e96381ccb17685dd99aa64e8140`,
239 newlines / 240 content lines): **8,263 total HID strokes** (8,024 keys + 239 Enters
+ 0 indent adjustments), **zero unsupported bytes**. ETA ≈ 9.1 min at the
conservative pacing, ≈ 1.5 min at mac2jb stock pacing.

## Reference core (port of sender.c; the real build gets TDD + arg handling)

```python
import os, time
HOLD, GAP, LINE = 0.025, 0.035, 0.250          # conservative pico profile

def stroke(hidg, mods, key):
    os.write(hidg, bytes([mods, 0, key, 0, 0, 0, 0, 0]))   # key down
    time.sleep(HOLD)
    os.write(hidg, bytes(8))                               # key up
    time.sleep(GAP if key != 0x28 else LINE)               # Enter settles longer

def type_text(hidg, data: bytes):              # data = bootstrap.bas contents
    indent = 0; line_start = True; i = 0
    while i < len(data):
        if line_start:
            desired = 0
            while i + desired < len(data) and data[i + desired] == 0x20:
                desired += 1
            while indent > desired: stroke(hidg, 0, 0x2A); indent -= 1  # Backspace
            while indent < desired: stroke(hidg, 0, 0x2C); indent += 1  # Space
            i += desired; line_start = False
            if i >= len(data): break
        c = data[i]; i += 1
        mods, key = encode(c)                   # table above
        stroke(hidg, mods, key)
        if c == 0x0A: line_start = True        # Enter carries indent unchanged
```

Deck-side specifics:

- Bring up keyboard-only (no Steam app, no composite device):
  `sudo systemctl start gadget-deck-base && sudo systemctl start gadget-deck@keyboard`
  → the Switch sees a plain USB keyboard (`/dev/hidg0` when keyboard is the only
  function). `gadget-deck-manager.py` already chmods `/dev/hidg*` 0666, so the
  typer needs no root. Resolve the node robustly via `udevadm` from the configfs
  function (as `usb_gadget.HIDFunction.device` does), or match the 8-byte-input
  report descriptor.
- Do not run the GadgetDeck UI while the script types (two writers on the hidg node).
- Wait for enumeration before typing: write a neutral report with `O_NONBLOCK`
  until the Switch polls it (mirrors sender.c's enumeration loop). Release-all
  (zero report) on exit and on Ctrl-C.

## End-to-end procedure

Prerequisites on the console: Switch 2, firmware 23.0.1 (23.5.0 blocks it; Nintendo
forces the update to launch SmileBASIC while online → block updates, e.g. 90DNS;
stay offline), SmileBASIC 4.4.9 full (pulled from US eShop Oct 23 — must already
be owned) or demo 4.4.6 (upstream host supports it), >20 MiB free in the SmileBASIC
save, game on internal storage, USB keyboard language English (US).

One-time (per console):

1. Restart the console. SmileBASIC → Make a Program → empty editor in slot 0.
2. Connect Deck → Switch 2, run the typer. It waits for enumeration, then types
   all 240 lines (0 indent adjustments for this bootstrap).
3. Verify the text on screen (missed keys are a documented failure mode; a
   line-count/visual check is the minimum).
4. Press X on the controller to leave the editor → Direct mode.
5. Script types `SAVE "NS2"` + one Enter; confirm the save prompt on the console.
   - Demo version save: `PRGEDIT 0:C$="":FOR I=0 TO PRGSIZE(0)-1:C$=C$+PRGGET$() :NEXT:SAVEV "TXT:NS2",C$`

Per exploit run (the Deck can be typer AND host — Node 22 via official tarball in
`~/`, no root; Deck on Wi-Fi, Switch 2 on wired ethernet, same LAN, TCP 39380):

1. Restart the console; fresh SmileBASIC in Direct mode.
2. On the Deck: `node run.cjs` (so1anum repo; prints the session's
   `V=START(39380,A,B,C,D)` line).
3. Script types, one at a time:
   - `LOAD "TXT:NS2"` + Enter, then a **second Enter** to confirm the load prompt,
     wait ~1 s;
   - `RUN` + Enter (bootstrap prints `DIST BOOT READY`, 1015);
   - `REMOVE NSR,&H60000000,&H3FFFFFFF` + Enter — its **Out of memory** reply is
     the bug working, not a failure. Never send REMOVE twice per SmileBASIC launch;
   - the exact `V=START(39380,...)` line the host printed for this session + Enter.
     (the upstream bootstrap is the five-argument form; "Wrong number of arguments"
     would mean an old nine-argument bootstrap was saved instead.)
4. Leave it alone until the host prints `4/4 verified` (upstream README: FS demo;
   for kaiHEN the host prints the HEN PID). Restart the console when done —
   nothing persists; a reboot also undoes everything.

## Physical connection

- Option A (mac2jb-verified topology): direct USB-C data cable, Deck ↔ Switch 2
  USB-C port. Check power direction — the Switch must be the host supplying power
  to the Deck; if the Switch 2 shows charging, unplug from the Switch, wait ~1 s,
  replug.
- Option B (Nintendo-documented, NXHID-verified through a Switch 1): Deck →
  USB-C→USB-A data cable → Switch 2 dock USB-A port, console in TV mode. The dock
  is always host, so there is no role ambiguity.

## Risks / caveats

- Exploit is tethered, installs nothing, and dies on reboot — but it writes to
  live process memory. The upstream README calls this experimental research
  software that "has been tested extensively, but rare failures are still under
  investigation." If a run errors or the console stops responding, restart the
  console before trying again; enter `REMOVE` only once per SmileBASIC process.
- A console brick from this scene is under active investigation (thec0de); don't
  retry failed runs blindly and don't run the FS demo while that's unresolved.
- Firmware 23.5.0 + forced-update-for-SmileBASIC means the console must stay on
  23.0.1 and offline.
- Verified vs inferred: mac2jb (Mac→Switch 2), pico-keyboard/ESP32-class MCUs
  (→Switch 2), and GadgetDeck (Deck→PC) are each hardware-verified. This repo's
  Deck→Switch 2 probe, laptop transport captures, and updated 240-line bootstrap
  are hardware-verified as of 2026-12-23.

## Remaining work

The Deck-side probe and bootstrap typer are implemented. Still open: build a
host wrapper that starts `node run.cjs`, captures its printed `V=START(...)`
line, and types the four Direct-mode commands in sequence.
