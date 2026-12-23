# Steam Deck → Switch 2: type the ns2jb bootstrap by wire

A Steam Deck becomes a USB keyboard and types so1anum/ns2jb's 240-line
`bootstrap.bas` into SmileBASIC 4 on a Switch 2 — replacing the "type it by
hand" step with a ~9-minute automated transfer. The same Deck can run the
exploit host (`node run.cjs`) afterwards.

The USB path and SmileBASIC editor rules were hardware-verified on 2026-11-19
with the previous 229-line bootstrap: the Switch 2 enumerates the Deck's
keyboard, the editor probe types exactly as modeled (case inversion and
auto-indent included), and two full 7846-stroke laptop captures show zero
transport loss. The upstream `bootstrap.bas` was updated on 2026-12-22 to the
240-line Deck-to-Switch RPC version (8263 strokes) and verified on a Switch 2 on
2026-12-23. The repository does not redistribute `bootstrap.bas`; fetch it from
the upstream repo as shown below.
Background and sources: [RESEARCH.md](RESEARCH.md) ·
[ns2jb host](https://gitlab.com/so1anum/ns2jb)

## Requirements

**Console** — Switch 2 on firmware **23.0.1** (23.5.0 patches the exploit),
SmileBASIC 4 (**full 4.4.9 or demo 4.4.6**) on internal storage, **>20 MiB**
free in its save, USB keyboard language **English (US)**. For the exploit run:
docked ethernet is the reliable route, with DNS-blocking (see 90dns.com) so the
console can use your LAN without reaching Nintendo.

**Deck** — BIOS `USB Dual Role Device` set to **DRD** (hold `VOLUME UP` +
`POWER` → `setup utility` → `Advanced` → `USB Configuration`), a password for
the `deck` user, SSH enabled, and a **data** cable (USB-C↔USB-C for the console
port, or USB-C→USB-A into the dock with the console in TV mode).

## Install on the Deck (one-time)

GadgetDeck's official installer
(`curl -s https://raw.githubusercontent.com/Frederic98/GadgetDeck/main/setup | sudo bash`)
fails on SteamOS: its `make install` runs `pip install` before copying the
service units, and SteamOS ships no pip. Install the release by hand. The root
filesystem must be writable first (`sudo steamos-readonly disable`) because the
install writes to `/usr/share` and `/etc`:

```sh
# as deck: fetch the release and stage the two Python dependencies (no pip needed)
mkdir -p ~/gadgetdeck-setup && cd ~/gadgetdeck-setup
wget https://github.com/Frederic98/GadgetDeck/releases/download/V0.1/GadgetDeck.zip
unzip GadgetDeck.zip
mkdir -p pypkgs && cd pypkgs
wget https://files.pythonhosted.org/packages/17/37/55c0cd4cc0d6ff5365f211e0d538b64ab9b7fb85c16abb92251138d5e730/usb_gadget-0.2-py3-none-any.whl
mkdir wheel && cd wheel && unzip ../usb_gadget-0.2-py3-none-any.whl && cd ..
git clone https://github.com/Frederic98/python-hid-parser.git
PYTHONPATH=$PWD/wheel:$PWD/python-hid-parser python3 -c "import usb_gadget, hid_parser"

# what `make setup` and `make install` would have done (needs sudo)
site=$(python3 -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
sudo install -d /usr/share/gadget-deck
sudo install -m755 ../gadget-deck-manager.py /usr/share/gadget-deck/
sudo cp -r "../HID Descriptors" /usr/share/gadget-deck/
sudo cp -r wheel/usb_gadget python-hid-parser/hid_parser "$site/"
sudo cp ../util/gadget-deck-base.service ../util/gadget-deck@.service \
     ../util/gadget-deck@mtp.service ../util/gadget-deck@shell.service /etc/systemd/system/
sudo cp ../util/99-gadget-deck.rules /etc/polkit-1/rules.d/
sudo cp ../util/game_actions_480.vdf ~/.steam/steam/controller_config/
sudo systemctl daemon-reload
```

The polkit rule lets the `deck` user start and stop the `gadget-deck*` services
without sudo from now on.

### Required fix: advertise boot-keyboard protocol

GadgetDeck creates its keyboard function with `subclass=0, protocol=0` — it
does not advertise USB **boot-keyboard mode**. PCs don't care; the **Switch 2
does**: it enumerates the keyboard (it even appears in System Settings) but
never polls it, so no report ever drains and nothing types. One-line fix,
verified on hardware:

```sh
sudo sed -i "s/protocol=0, subclass=0/protocol=1, subclass=1/" /usr/share/gadget-deck/gadget-deck-manager.py
systemctl restart gadget-deck-base gadget-deck@keyboard
```

That patches the function factory defaults, so every future `enable keyboard`
builds a boot-protocol keyboard. (It would also set 1/1 for the unused
joystick/mouse functions; only keyboard matters here.) Without this fix you
will see `Probe stopped: HID report did not drain.` from the probe.

### Bring the keyboard up (after every reboot)

The services are not enabled at boot. Start them as the `deck` user — no sudo
needed thanks to the polkit rule:

```sh
systemctl start gadget-deck-base
systemctl start gadget-deck@keyboard
```

Health checks for a running gadget:

```sh
systemctl is-active gadget-deck-base gadget-deck@keyboard                              # active, active
cat /sys/class/udc/dwc3.1.auto/state                                                   # configured once the console enumerates
cat /sys/kernel/config/usb_gadget/gadget-deck/functions/hid.keyboard/report_length    # 8
ls -l /dev/hidg0                                                                       # 0666 (manager chmods it)
```

If `ls /sys/class/udc` is empty, the BIOS USB setting is still XHCI — see
Requirements.

### Get the tools onto the Deck

Copy this repository to the Deck (git clone, scp, or any file copy); the
examples below assume `~/switch2deckjb`. Python 3.10+ is enough; the offline
suite passes on the Deck's own 3.13.

This repository does not redistribute `bootstrap.bas`; fetch it from the
upstream [ns2jb](https://gitlab.com/so1anum/ns2jb) repo next to the scripts and
verify its hash:

```sh
cd ~/switch2deckjb
curl -fsSL 'https://gitlab.com/so1anum/ns2jb/-/raw/main/bootstrap.bas?ref_type=heads' -o bootstrap.bas
sha256sum bootstrap.bas   # 36bb765e53bb7b761b7e5ff6256283a019e34e96381ccb17685dd99aa64e8140
```

`bootstrap.bas` is gitignored locally; re-download it if upstream updates it.

## Using it

**1. Connect.** Plug the cable into the Switch 2 and watch the power
indicators: the **Deck must be the one charging** — the Switch is the USB host
supplying power. If the *Switch* shows charging, the Deck grabbed host mode:
unplug at the Switch, wait ~1 s, plug back in until the roles are right. On
the console, set **System Settings → Controllers & Accessories → USB Keyboard**
to **English (US)** once the keyboard is attached. (Docked TV mode via the
dock's USB-A port avoids the role dance entirely: the dock is always host.)

**2. Probe the editor (~30 s).** Open SmileBASIC → Make a Program → an empty
editor in slot 0 with the cursor at column 1, then on the Deck:

```sh
python3 ~/switch2deckjb/keyboard_probe.py --send
```

The editor must show exactly:

```
'Ab1!?
  'Cd2+-
  'Ef3_=
'Gh4/#
```

Lines 2 and 3 start with exactly two spaces — that verifies the two editor
rules the typer depends on (auto-caps inversion and auto-indent inheritance).
If anything differs, stop and read Troubleshooting.

**3. Type the bootstrap (~9.1 min).** Clear the editor so the cursor is back
at line 1, column 1, then on the Deck:

```sh
python3 ~/switch2deckjb/type_bootstrap.py            # offline dry run: validates the plan
python3 ~/switch2deckjb/type_bootstrap.py --send     # types all 240 lines
```

Keep the GadgetDeck UI closed and touch neither device while it runs. It prints
progress every ~15 s. When it finishes, verify on the console: 240 lines, last
program line `END`, cursor on the empty line after it. A plain dry run prints
the plan and checks the local `bootstrap.bas` (downloaded from upstream) against
the RESEARCH.md sha256 — no network, no USB.

**4. Save.** Press **X** → Direct mode.

- Full SmileBASIC: type `SAVE "NS2"` + Enter, confirm the prompt.
- Demo version (no `SAVE`): type this one-liner + Enter — it stores the program
  *text* as `TXT:NS2`:

  ```basic
  PRGEDIT 0:C$="":FOR I=0 TO PRGSIZE(0)-1:C$=C$+PRGGET$() :NEXT:SAVEV "TXT:NS2",C$
  ```

**5. Each exploit run.** Restart the console first — `REMOVE` may only be
sent once per SmileBASIC launch. Open SmileBASIC → Direct mode. On the Deck,
clone the ns2jb host once (`git clone https://gitlab.com/so1anum/ns2jb ~/ns2jb`;
Node 22+, same LAN as the console, docked ethernet recommended) and run:

```sh
node ~/ns2jb/run.cjs          # prints the session's V=START(39380,A,B,C,D) line
```

In Direct mode, hand-type one at a time, confirming the load prompt:

```basic
LOAD "TXT:NS2"      ' Enter, then a second Enter to confirm; wait ~1 s
RUN                ' prints DIST BOOT READY, 1015
REMOVE NSR,&H60000000,&H3FFFFFFF   ' its Out of memory reply is the bug WORKING
```

Then enter the exact `V=START(...)` line the host printed. Never repeat `RUN`
or `REMOVE` in one SmileBASIC launch. Leave it alone until the host prints
**Exploit verified and FS resources released**; restart the console when done —
nothing persists. This is experimental research software: if a run errors or
the console stops responding, restart the console before trying again — see
the cautions in [RESEARCH.md](RESEARCH.md).

## How the typer works

`type_bootstrap.py` follows rules hardware-verified on the Switch 2 side by
mac2jb and pico-keyboard, re-using this repo's probe for the USB mechanics:

- standard 8-byte HID keyboard reports, one key-down plus one all-zero release
  per stroke, with queue-drain waits and release-on-exit;
- **auto-caps inversion** — bare letter keys land UPPERCASE in the SmileBASIC
  editor and Shift+letter lands lowercase, so `a` is sent as Shift+A and `A`
  as a bare key;
- **auto-indent reconciliation** — after every Enter the editor inherits the
  previous line's indent, so at each line start the plan emits Backspace or
  Space strokes to reach the indent the source needs (0 adjustments for this
  bootstrap, since every line starts in column 1);
- conservative pacing: 25 ms hold, 35 ms gap, 250 ms after Enter — about 9.1
  minutes for the 8263 strokes.

The `bootstrap.bas` this repo expects is byte-exact from the upstream ns2jb
repository (sha256 `36bb765e53bb7b761b7e5ff6256283a019e34e96381ccb17685dd99aa64e8140`;
download it as shown in Install above — it is not committed here). For that
verified copy, the plan must reproduce RESEARCH.md's dry-run numbers exactly —
8263 bytes, 240 lines, 8263 strokes — or the script aborts; a different file
loads with a warning. Untypeable bytes (for example a carriage return from CRLF
line endings) abort before anything is typed.

## Verification log

- **2026-12-23, Switch 2:** the 240-line Deck-to-Switch RPC `bootstrap.bas`
  (sha256 `36bb765e53bb7b761b7e5ff6256283a019e34e96381ccb17685dd99aa64e8140`)
  was typed with `type_bootstrap.py --send` and used successfully on the
  console. Dry run validates 8263 bytes, 240 lines, 8263 strokes (8024 keys, 239
  Enters, 0 indent adjustments); all 38 tests pass with `bootstrap.bas` present
  (3 local-bootstrap checks skip without it).
- **2026-11-19, Switch 2 (handheld, direct USB-C):** correct power direction
  (Deck charging) → the console enumerates the gadget; with the boot-protocol
  fix the probe's four lines type into the SmileBASIC editor and match the
  expected sample exactly. Before the fix: device configured and visible in
  System Settings, but no report ever drained.
- **2026-11-19, laptop, Notepad:** the full 7846-stroke
  plan for the previous 229-line bootstrap typed end to end. After stripping
  Notepad's CRLF, the capture is
  byte-for-byte identical to the plan replayed through a plain-editor model —
  zero drops, duplicates, or reorders; an exact case-inverse of the source.
  The 23 line joins and delta-only indents are the SmileBASIC indent
  reconciliation meeting an editor without auto-indent, exactly as designed.
- **2026-11-19, laptop, suggestion-enabled editor:** same clean transport for
  the previous bootstrap, plus editor interference — 49 Enters consumed by
  autocomplete popups, six stale buffer words auto-committed, five characters
  eaten by dedent Backspaces. SmileBASIC has no autocomplete, so none of this
  can happen on the console.

## Troubleshooting

- **Switch shows charging** — roles are backwards. Unplug at the Switch, wait
  ~1 s, replug until the Deck charges instead.
- **After a wrong-role grab, the gadget is torn down** (`/sys/class/udc`
  empty, `/dev/hidg0` gone, `enable` fails on the stale function). Reset
  cleanly: `systemctl stop gadget-deck@keyboard gadget-deck-base && systemctl
  start gadget-deck-base gadget-deck@keyboard`. The `ExecStop` hooks remove the
  stale state — this also clears a stuck undrained report, which otherwise
  pins the gadget (`write error: Device or resource busy` on the UDC file).
- **`Probe stopped: HID report did not drain`** while the keyboard shows in
  System Settings — the boot-protocol fix above is missing.
- **Nothing types although everything looks healthy** — keep the console's
  text field focused while typing, and keep the GadgetDeck UI closed (two
  writers on one hidg node corrupt the stream).

## Credits

- [so1anum/ns2jb](https://gitlab.com/so1anum/ns2jb) — exploit host and the
  240-line Deck-to-Switch RPC `bootstrap.bas`.
- [pepsipu/ns2jb](https://gitlab.com/pepsipu/ns2jb) — original ns2jb
  project.
- [kurumuz/ns2jb](https://gitlab.com/kurumuz/ns2jb) — ns2jb host and
  five-argument bootstrap lineage.
- [GadgetDeck](https://github.com/Frederic98/GadgetDeck) — Steam Deck USB HID
  gadget used for the keyboard.
- [mac2jb](https://github.com/cpypwn/mac2jb) — verified Switch 2 typing protocol
  and command flow.
- [NiftyNova/GPUBrewLauncher](https://github.com/NiftyNova/GPUBrewLauncher) —
  `smilebasic/pico-keyboard` timing defaults.
- [mhzsajan/ns2jb](https://github.com/mhzsajan/ns2jb) — Linux/Windows ns2jb
  route reference.

Run the offline tests with Python 3.10 or newer using
`python3 -m unittest discover -s tests -v`.

Licensed under the MIT License — see [LICENSE](LICENSE).
