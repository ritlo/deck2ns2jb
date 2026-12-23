import contextlib
import hashlib
import io
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import keyboard_probe as probe
import type_bootstrap as typer


class EncodeTests(unittest.TestCase):
    def test_letters_invert_case_for_smilebasic_autocaps(self):
        self.assertEqual(typer.encode(ord("a")), (probe.SHIFT, 0x04))
        self.assertEqual(typer.encode(ord("z")), (probe.SHIFT, 0x1D))
        self.assertEqual(typer.encode(ord("A")), (0, 0x04))
        self.assertEqual(typer.encode(ord("Z")), (0, 0x1D))

    def test_digits_use_the_number_row(self):
        for char, usage in zip("123456789", range(0x1E, 0x27)):
            self.assertEqual(typer.encode(ord(char)), (0, usage))
        self.assertEqual(typer.encode(ord("0")), (0, 0x27))

    def test_shifted_number_row(self):
        for index, char in enumerate("!@#$%^&*("):
            self.assertEqual(typer.encode(ord(char)), (probe.SHIFT, 0x1E + index))
        self.assertEqual(typer.encode(ord(")")), (probe.SHIFT, 0x27))

    def test_plain_and_shifted_punctuation_share_key_codes(self):
        pairs = [
            ("-", "_", 0x2D), ("=", "+", 0x2E), ("[", "{", 0x2F), ("]", "}", 0x30),
            ("\\", "|", 0x31), (";", ":", 0x33), ("'", '"', 0x34), ("`", "~", 0x35),
            (",", "<", 0x36), (".", ">", 0x37), ("/", "?", 0x38),
        ]
        for plain, shifted, code in pairs:
            with self.subTest(plain=plain):
                self.assertEqual(typer.encode(ord(plain)), (0, code))
                self.assertEqual(typer.encode(ord(shifted)), (probe.SHIFT, code))

    def test_control_characters(self):
        self.assertEqual(typer.encode(0x0A), (0, typer.ENTER))
        self.assertEqual(typer.encode(0x09), (0, typer.TAB))
        self.assertEqual(typer.encode(0x20), (0, typer.SPACE))

    def test_every_printable_ascii_byte_is_typeable(self):
        for byte in range(0x20, 0x7F):
            typer.encode(byte)

    def test_untypeable_bytes_are_rejected(self):
        for byte in (0x00, 0x01, 0x0D, 0x1B, 0x7F, 0x80, 0xFF):
            with self.subTest(byte=byte):
                with self.assertRaisesRegex(ValueError, f"0x{byte:02X}"):
                    typer.encode(byte)


class PlanTests(unittest.TestCase):
    def test_indents_are_reconciled_with_backspaces_and_spaces(self):
        strokes, stats = typer.build_plan(b"  A\nB\n")
        self.assertEqual(strokes, [
            (0, typer.SPACE), (0, typer.SPACE),      # grow the indent to 2
            (0, 0x04),                               # A lands uppercase
            (0, typer.ENTER),                        # the editor inherits indent 2
            (0, typer.BACKSPACE), (0, typer.BACKSPACE),
            (0, 0x05),                               # B lands uppercase
            (0, typer.ENTER),
        ])
        self.assertEqual(stats, {
            "bytes": 6, "lines": 3, "keys": 2, "enters": 2,
            "adjustments": 4, "strokes": 8,
        })

    def test_case_inversion_appears_in_the_plan(self):
        strokes, _ = typer.build_plan(b"aB\n")
        self.assertEqual(strokes, [(probe.SHIFT, 0x04), (0, 0x05), (0, typer.ENTER)])

    def test_trailing_newline_types_a_final_enter(self):
        strokes, stats = typer.build_plan(b"END\n")
        self.assertEqual(strokes, [(0, 0x08), (0, 0x11), (0, 0x07), (0, typer.ENTER)])
        self.assertEqual(stats["enters"], 1)

    def test_empty_file_is_refused(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            typer.build_plan(b"")

    def test_unsupported_byte_error_names_line_and_column(self):
        with self.assertRaisesRegex(ValueError, r"line 2, column 1: byte 0x0D.*CRLF"):
            typer.build_plan(b"'ok\n\r\n")


class ReplayTests(unittest.TestCase):
    """Replay plans through a SmileBASIC editor model and rebuild the text."""

    def setUp(self):
        self.reverse = {}
        for byte in range(0x20, 0x7F):
            pair = typer.encode(byte)
            self.assertNotIn(pair, self.reverse, f"encode collision at 0x{byte:02X}")
            self.reverse[pair] = chr(byte)

    def replay(self, strokes):
        lines = [""]
        for modifier, key in strokes:
            if key == typer.ENTER:
                inherited = len(lines[-1]) - len(lines[-1].lstrip(" "))
                lines.append(" " * inherited)
            elif key == typer.BACKSPACE:
                self.assertTrue(lines[-1].endswith(" "),
                                "Backspace used outside indent reconciliation")
                lines[-1] = lines[-1][:-1]
            elif key == typer.SPACE:
                lines[-1] += " "
            else:
                self.assertIn((modifier, key), self.reverse)
                lines[-1] += self.reverse[modifier, key]
        return "\n".join(lines)

    def test_plans_round_trip_through_the_editor_model(self):
        samples = [
            b"' Ab!\n  'Cd_\nEf\n",
            b"X\nY\nZ",
            b"  a\n\nb\n",
            b"'One line",
            b"  A\n    B\n C\nD\n",
            b"FOR I=0 TO 9\n  PRINT I;\nNEXT\n",
        ]
        for text in samples:
            with self.subTest(text=text):
                strokes, _ = typer.build_plan(text)
                self.assertEqual(self.replay(strokes), text.decode("ascii"))


class ResearchReportTests(unittest.TestCase):
    def setUp(self):
        self.data = b"'demo\n"
        self.stats = typer.build_plan(self.data)[1]

    def test_verified_copy_is_silent(self):
        matching = {name: self.stats[name] for name in typer.RESEARCH_STATS}
        with patch.object(typer, "RESEARCH_SHA256", hashlib.sha256(self.data).hexdigest()):
            with patch.object(typer, "RESEARCH_STATS", matching):
                digest, warnings = typer.research_report(self.data, self.stats)
        self.assertEqual(warnings, [])

    def test_changed_file_only_warns(self):
        with patch.object(typer, "RESEARCH_SHA256", "0" * 64):
            digest, warnings = typer.research_report(self.data, self.stats)
        self.assertEqual(len(warnings), 1)
        self.assertIn("differs", warnings[0])

    def test_verified_hash_with_wrong_plan_is_a_bug(self):
        matching = {name: self.stats[name] for name in typer.RESEARCH_STATS}
        matching["strokes"] += 1
        with patch.object(typer, "RESEARCH_SHA256", hashlib.sha256(self.data).hexdigest()):
            with patch.object(typer, "RESEARCH_STATS", matching):
                with self.assertRaisesRegex(RuntimeError, "RESEARCH.md"):
                    typer.research_report(self.data, self.stats)


class LocalBootstrapTests(unittest.TestCase):
    """The locally downloaded bootstrap.bas is the copy RESEARCH.md verified."""

    @unittest.skipUnless(typer.BOOTSTRAP.exists(), "bootstrap.bas not downloaded from upstream")
    def test_local_bootstrap_reproduces_the_research_numbers(self):
        data = typer.BOOTSTRAP.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), typer.RESEARCH_SHA256)
        strokes, stats = typer.build_plan(data)
        self.assertEqual(stats, {
            "bytes": 8263, "lines": 240, "keys": 8024, "enters": 239,
            "adjustments": 0, "strokes": 8263,
        })
        digest, warnings = typer.research_report(data, stats)
        self.assertEqual(warnings, [])


class SenderTests(unittest.TestCase):
    def make_state(self):
        state = Mock()
        state.read_text.return_value = "configured\n"
        return state

    def test_sends_neutral_then_every_stroke_with_its_release(self):
        strokes = [(0, 0x04), (probe.SHIFT, 0x2E), (0, typer.ENTER)]
        reports = []
        state = self.make_state()
        poller = Mock()
        poller.poll.return_value = [(7, select.POLLOUT)]
        sleeps = []

        def write(fd, report):
            self.assertEqual(fd, 7)
            reports.append(report)
            return len(report)

        with patch.object(probe.os, "write", side_effect=write):
            with patch.object(typer.time, "sleep", side_effect=sleeps.append):
                typer.send_strokes(7, poller, state, strokes, lines=3)

        self.assertEqual(reports[0], bytes(8))
        self.assertEqual(reports[1::2], [
            bytes((modifier, 0, key, 0, 0, 0, 0, 0)) for modifier, key in strokes
        ])
        self.assertTrue(all(release == bytes(8) for release in reports[2::2]))
        self.assertEqual(sleeps, [
            probe.KEY_HOLD, probe.KEY_GAP,
            probe.KEY_HOLD, probe.KEY_GAP,
            probe.KEY_HOLD, probe.ENTER_GAP,
        ])
        self.assertEqual(state.read_text.call_count, 2)

    def test_interrupt_releases_keys_and_reraises(self):
        state = self.make_state()
        poller = Mock()
        poller.poll.return_value = [(9, select.POLLOUT)]
        with patch.object(probe.os, "write", return_value=8) as write:
            with patch.object(typer.time, "sleep", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    typer.send_strokes(9, poller, state, [(0, 0x04)], lines=1)
        self.assertEqual(write.call_count, 3)
        self.assertEqual(write.call_args_list[0].args[1], bytes(8))
        self.assertNotEqual(write.call_args_list[1].args[1], bytes(8))
        self.assertEqual(write.call_args_list[-1].args[1], bytes(8))

    def test_progress_reports_strokes_and_line_numbers(self):
        strokes = [(0, typer.ENTER)] * typer.PROGRESS_EVERY
        state = self.make_state()
        poller = Mock()
        poller.poll.return_value = [(9, select.POLLOUT)]
        errors = io.StringIO()
        with patch.object(probe.os, "write", return_value=8):
            with patch.object(typer.time, "sleep"):
                with contextlib.redirect_stderr(errors):
                    typer.send_strokes(9, poller, state, strokes, lines=typer.PROGRESS_EVERY + 1)
        self.assertIn(f"typed {typer.PROGRESS_EVERY}/{typer.PROGRESS_EVERY} strokes", errors.getvalue())
        self.assertIn(
            f"line {typer.PROGRESS_EVERY + 1}/{typer.PROGRESS_EVERY + 1}", errors.getvalue()
        )
        self.assertEqual(state.read_text.call_count, 3)


class MainTests(unittest.TestCase):
    def write_fixture(self, data):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "bootstrap.bas"
        path.write_bytes(data)
        return path

    @unittest.skipUnless(typer.BOOTSTRAP.exists(), "bootstrap.bas not downloaded from upstream")
    def test_default_run_plans_the_local_file(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(typer.main([]), 0)
        self.assertIn("8263 bytes", out.getvalue())
        self.assertIn("8263 HID strokes — 8024 keys, 239 Enters, 0 indent adjustments",
                      out.getvalue())
        self.assertIn("matches the RESEARCH.md copy", out.getvalue())
        self.assertIn("Dry run only", out.getvalue())
        self.assertEqual(err.getvalue(), "")

    def test_missing_default_file_is_a_clean_error(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(typer, "BOOTSTRAP", Path("/nonexistent/bootstrap.bas")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(typer.main([]), 1)
        self.assertIn("No such file or directory", err.getvalue())

    def test_dry_run_prints_the_plan_without_usb(self):
        path = self.write_fixture(b"'demo line\n")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(typer.main(["--file", str(path)]), 0)
        self.assertIn("11 bytes", out.getvalue())
        self.assertIn("11 HID strokes — 10 keys, 1 Enter, 0 indent adjustments", out.getvalue())
        self.assertIn("Dry run only", out.getvalue())
        self.assertIn("does not match", err.getvalue())

    def test_send_passes_the_plan_to_the_sender(self):
        data = b"'demo\n"
        path = self.write_fixture(data)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(typer, "run_sender") as run_sender:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(typer.main(["--send", "--file", str(path)]), 0)
        strokes, stats = typer.build_plan(data)
        run_sender.assert_called_once_with(strokes, stats["lines"])

    def test_send_failure_names_the_gadgetdeck_services(self):
        path = self.write_fixture(b"'demo\n")
        missing = FileNotFoundError(2, "No such file or directory", "/sys/kernel/config/usb_gadget")
        out, err = io.StringIO(), io.StringIO()
        with patch.object(typer, "run_sender", side_effect=missing):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(typer.main(["--send", "--file", str(path)]), 1)
        self.assertIn("GadgetDeck base and keyboard services", err.getvalue())

    def test_interrupt_while_typing_returns_130(self):
        path = self.write_fixture(b"'demo\n")
        out, err = io.StringIO(), io.StringIO()
        with patch.object(typer, "run_sender", side_effect=KeyboardInterrupt):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(typer.main(["--send", "--file", str(path)]), 130)
        self.assertIn("clear the partial program", err.getvalue())

    def test_untypeable_byte_stops_before_any_typing(self):
        path = self.write_fixture(b"'demo\r\n")
        out, err = io.StringIO(), io.StringIO()
        with patch.object(typer, "run_sender") as run_sender:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(typer.main(["--send", "--file", str(path)]), 1)
        run_sender.assert_not_called()
        self.assertIn("CRLF", err.getvalue())

    def test_missing_local_file_is_a_clean_error(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(typer.main(["--file", "/nonexistent/bootstrap.bas"]), 1)
        self.assertIn("No such file or directory", err.getvalue())


class ScriptTests(unittest.TestCase):
    @unittest.skipUnless(typer.BOOTSTRAP.exists(), "bootstrap.bas not downloaded from upstream")
    def test_script_dry_runs_the_local_file_from_any_directory(self):
        script = Path(typer.__file__).resolve()
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=directory,
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 0)
        self.assertIn("8263 HID strokes — 8024 keys, 239 Enters, 0 indent adjustments",
                      result.stdout)
        self.assertIn("matches the RESEARCH.md copy", result.stdout)
        self.assertIn("Dry run only", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_script_accepts_a_local_override(self):
        script = Path(typer.__file__).resolve()
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "bootstrap.bas"
            fixture.write_bytes(b"' probe\n")
            result = subprocess.run(
                [sys.executable, str(script), "--file", str(fixture)],
                cwd=directory, capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 0)
        self.assertIn("8 HID strokes — 7 keys, 1 Enter, 0 indent adjustments", result.stdout)
        self.assertIn("does not match", result.stderr)


if __name__ == "__main__":
    unittest.main()
