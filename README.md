# Steam Deck USB keyboard probe

`keyboard_probe.py` checks whether GadgetDeck can type into the SmileBASIC 4 editor
on a Switch 2. It sends four fixed comment lines that exercise letter case,
punctuation, Enter, and the editor's automatic indentation.

Run the preview with Python 3. It prints the expected text without accessing USB.

```sh
python3 keyboard_probe.py
```

For a hardware test, enable USB Dual Role Device (DRD) in the Steam Deck BIOS and
install GadgetDeck. Close the GadgetDeck UI and stop any other GadgetDeck
functions before starting the keyboard. [GadgetDeck setup](https://github.com/Frederic98/GadgetDeck#how-to-use)

```sh
sudo systemctl start gadget-deck-base.service
sudo systemctl start gadget-deck@keyboard.service
```

After a reboot the units are inactive — start them again before any hardware
test; the *Steam Deck setup* section below has the per-boot start instructions
(the polkit rule makes sudo unnecessary), the health checks, and the full manual
install record.

Connect the Deck with a USB data cable to a USB-A port on the Switch 2 dock in
TV mode. Set the USB keyboard language to US English under **System Settings →
Controllers & Accessories**. Open a blank SmileBASIC 4 editor with the cursor at
column one and the editor's normal auto-caps and auto-indent behavior enabled.
[Nintendo dock instructions](https://support-jp.nintendo.com/app/answers/detail/a_id/35025)
· [Nintendo settings](https://en-americas-support.nintendo.com/app/answers/detail/a_id/68229/~/nintendo-switch%2526nbsp%253B2-system-settings-overview)
· [SmileBASIC keyboard reference](https://sup4.smilebasic.com/en/doku.php?id=reference%3AUSB_Keyboard_Function_Assignment)

```sh
python3 keyboard_probe.py --send
```

Compare the four lines in the editor with the preview, including the two spaces
on lines two and three. A successful run means the gadget's write queue drained.
The on-screen comparison is the check that the editor accepted the keys.

The probe uses GadgetDeck's configfs keyboard function to find the associated
`/dev/hidg*` device. It waits up to 15 seconds for the USB controller to report
`configured` and sends an all-zero report before the sample. It uses a 25 ms
key hold, a 35 ms gap, and a 250 ms gap after Enter. Ctrl-C stops the probe and
attempts to release held keys. If a transfer stops partway through, clear the
test editor before retrying.

GadgetDeck's descriptor defines eight-byte keyboard input reports. Its
`subclass` and `protocol` fields are both zero, so the interface does not
advertise USB boot-keyboard mode. A laptop host accepts this interface and
receives the whole typing plan cleanly (see *Steam Deck setup* below); whether
the Switch 2 accepts it is the remaining hardware question.
[GadgetDeck manager](https://github.com/Frederic98/GadgetDeck/blob/160fb3f74add3833ae96afe7f2e198246b9aa51e/gadget-deck-manager.py)
· [Linux HID gadget documentation](https://docs.kernel.org/usb/gadget_hid.html)
· [Linux HID write implementation](https://github.com/torvalds/linux/blob/v6.12/drivers/usb/gadget/function/f_hid.c)

## Typing the ns2jb bootstrap

`type_bootstrap.py` types the `bootstrap.bas` checked into this repository —
kurumuz/ns2jb's bootstrap, copied byte-for-byte from
[GitLab](https://gitlab.com/kurumuz/ns2jb/-/raw/main/bootstrap.bas?ref_type=heads)
— into the SmileBASIC 4 editor through GadgetDeck's keyboard, replacing the
"type 229 lines by hand" step. The default run validates the bundled copy and
prints the plan; nothing is fetched, so no network is needed.

```sh
python3 type_bootstrap.py                            # validate + show the plan (offline)
python3 type_bootstrap.py --send                     # type it into the editor
python3 type_bootstrap.py --file other.bas --send     # a different local copy
```

The typer follows the rules verified in RESEARCH.md:

- one 8-byte key-down report plus one all-zero release per stroke, reusing the
  probe's queue-drain and release-on-exit handling;
- SmileBASIC auto-caps inversion — bare letter keys land UPPERCASE and
  Shift+letter lands lowercase, so `a` is sent as Shift+A and `A` as a bare key;
- auto-indent reconciliation — after every Enter the editor inherits the
  previous line's indent, so at each line start the plan emits Backspace or
  Space strokes to reach the indent the source needs (46 adjustments for the
  verified bootstrap);
- conservative pacing: 25 ms hold, 35 ms gap, 250 ms after Enter — about 8.7 min
  for the 7846 strokes.

The bundled file must hash to the RESEARCH.md sha256
(`dca34ac7977cfd3f7cb657a79da925450472b6527ea83d022a9aa25510b168d5`); a
different file — say, a refreshed upstream copy — types on, with a loud warning
that the RESEARCH.md numbers no longer apply. When the hash does match, the
plan must reproduce RESEARCH.md's dry-run numbers exactly (8029 bytes, 229
lines, 7846 strokes, 46 adjustments) or the script refuses to run; the tests
run the same check against the checked-in file. Untypeable bytes (for example a
carriage return from CRLF line endings) stop the run before anything is typed.
`.gitattributes` keeps `bootstrap.bas` byte-exact by excluding it from
line-ending conversion. The Switch keyboard language must be English (US).

After a `--send` run: check the editor line count — missed keys are a documented
failure mode — then press X → Direct mode and type `SAVE "NS2"` (or the demo
`SAVEV` variant) by hand; the Direct-mode command typer is future work per
RESEARCH.md. Leave the GadgetDeck UI closed while the typer runs, since two
writers on one hidg node corrupt the stream.

## Steam Deck setup (installed and verified 2026-11-19)

The Deck for this project is installed through the gadget layer, and its
keyboard transport to a USB host is laptop-verified; the remaining hardware
question is the Switch 2 itself — enumerating the gadget and SmileBASIC's
editor behavior. Everything below was performed over SSH and re-verified after
the Deck's reboot on 2026-11-19.

### Start the keyboard gadget after every reboot

The gadget services are not enabled at boot — after a reboot both units are
`inactive` and the USB-C port behaves normally. Start them as the `deck` user;
GadgetDeck's polkit rule makes this work without sudo (`sudo systemctl start …`
also works):

```sh
systemctl start gadget-deck-base
systemctl start gadget-deck@keyboard
```

Health checks for a running gadget:

```sh
systemctl is-active gadget-deck-base gadget-deck@keyboard        # active, active
cat /sys/kernel/config/usb_gadget/gadget-deck/functions/hid.keyboard/report_length   # 8
cat /sys/kernel/config/usb_gadget/gadget-deck/UDC                # dwc3.1.auto
ls -l /dev/hidg0                                                 # crw-rw-rw- (0666)
```

The manager chmods the hidg node to 0666, so the probe and the typer run without
root. If `ls /sys/class/udc` comes back empty, the BIOS setting is still XHCI:
boot holding `VOLUME UP` + `POWER` → `setup utility` → `Advanced` →
`USB Configuration` → `USB Dual Role Device` → `DRD`, then save and exit.

### Why the official installer did not work

GadgetDeck's documented install is
`curl -s https://raw.githubusercontent.com/Frederic98/GadgetDeck/main/setup | sudo bash`.
On this Deck it fails inside `make install`: the Makefile runs
`pip install -r requirements.txt` before copying the service units, and this
SteamOS has no pip at all — no `pip` command, no `pip` module, no `python-pip`
package — so the script dies and the units and the polkit rule are never
installed. The release itself is fine (its files are byte-identical to the
main-branch copies RESEARCH.md references), so the install was done by hand,
repeating `make install`'s steps with the two Python dependencies unpacked
instead of pip-installed.

### The manual install that was followed

One-time prerequisites were already in place on this Deck: a password for the
`deck` user, SSH, BIOS `USB Dual Role Device` = `DRD` (see above), and
`sudo steamos-readonly disable` — `make install` writes to `/usr/share`,
`/etc/systemd/system`, and `/etc/polkit-1/rules.d`, which the read-only root
blocks. The GadgetDeck UI bundle (the Steam library item) was already sitting in
`/usr/share/gadget-deck` from an earlier partial install, so the steps below
install the parts the probe and the typer actually need: the manager, the
descriptors, the units, the polkit rule, and the Python dependencies.

Run as `deck`:

```sh
mkdir -p ~/gadgetdeck-setup && cd ~/gadgetdeck-setup
wget https://github.com/Frederic98/GadgetDeck/releases/download/V0.1/GadgetDeck.zip
unzip GadgetDeck.zip

# `make setup`: the Steam controller config
mkdir -p ~/.steam/steam/controller_config
cp util/game_actions_480.vdf ~/.steam/steam/controller_config/

# stage the two Python dependencies without pip
mkdir -p pypkgs && cd pypkgs
wget https://files.pythonhosted.org/packages/17/37/55c0cd4cc0d6ff5365f211e0d538b64ab9b7fb85c16abb92251138d5e730/usb_gadget-0.2-py3-none-any.whl
mkdir wheel && cd wheel && unzip ../usb_gadget-0.2-py3-none-any.whl && cd ..
git clone https://github.com/Frederic98/python-hid-parser.git
PYTHONPATH=$PWD/wheel:$PWD/python-hid-parser python3 -c "import usb_gadget, hid_parser"

# what `make install` would have installed (needs sudo)
site=$(python3 -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
sudo install -d /usr/share/gadget-deck
sudo install -m755 ../gadget-deck-manager.py /usr/share/gadget-deck/
sudo cp -r "../HID Descriptors" /usr/share/gadget-deck/
sudo cp -r wheel/usb_gadget python-hid-parser/hid_parser "$site/"
sudo cp ../util/gadget-deck-base.service ../util/gadget-deck@.service \
     ../util/gadget-deck@mtp.service ../util/gadget-deck@shell.service /etc/systemd/system/
sudo cp ../util/99-gadget-deck.rules /etc/polkit-1/rules.d/
sudo systemctl daemon-reload
```

Copying the two package directories into the interpreter's `purelib`
(`/usr/lib/python3.13/site-packages` here) is equivalent to the `pip install`
the Makefile wanted: `hid_parser` needs only the standard library, and the
`usb_gadget` wheel unpacks into a plain `usb_gadget/` package. Both imports were
smoke-tested on the Deck's own Python 3.13 before anything was installed. The
staging tree stays in `~/gadgetdeck-setup` if it is ever needed again.

This repository's tools live on the Deck at `~/switch2deckjb` (probe, typer,
`bootstrap.bas`, tests); the offline suite passes there on Python 3.13.

### Transport verification against a laptop (2026-11-19)

The whole bootstrap was typed from the Deck into laptop editors over USB, twice:

- `gadgetdecktest2.txt` — typed into Notepad. After stripping the CRLF that
  Notepad saves, this capture is **byte-for-byte identical** to the plan
  replayed through a plain-editor model (no auto-caps, no auto-indent): all
  7846 strokes arrived, in order, with zero drops, duplicates, or reorders at
  the conservative pacing. The capture is an exact case-inverse of
  `bootstrap.bas` (bare letter keys landed lowercase, Shift+letter landed
  uppercase), proving every modifier and usage correct. The only structural
  differences from the source — 23 joined lines and delta-only indents — are
  the SmileBASIC auto-indent reconciliation strokes meeting an editor that has
  no auto-indent, exactly as designed.
- `gadgetdecktest.txt` — typed first into a suggestion-enabled editor. The same
  clean transport, plus editor interference: 49 Enters were consumed by
  autocomplete popups committing suggestions (creating line glues), six stale
  buffer words were auto-committed (`next` five times — no `NEXT` exists
  anywhere in the source's tail — and `ddresse`, the tail of line 2's
  `aDDRESSES`), and the five dedent Backspaces that followed swallowed Enters
  ate the last character of the previous line (`$`, `#`, `#`, `t`, `$`).

Verdict: the Deck's f_hid keyboard to a USB host is hardware-verified end to
end — every keystroke delivered, twice. What remains untested for the Switch 2
run is only the console side: the Switch 2 enumerating the deck's keyboard, and
SmileBASIC's auto-caps/auto-indent behavior on hardware (independently verified
on Switch 2 by mac2jb and pico-keyboard).

Run the offline tests with Python 3.10 or newer using
`python3 -m unittest discover -s tests -v`.
