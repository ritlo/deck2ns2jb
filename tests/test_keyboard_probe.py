import errno
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import keyboard_probe as probe


class PreviewTests(unittest.TestCase):
    def test_default_cli_previews_without_gadgetdeck(self):
        script = Path(probe.__file__).resolve()
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(script)], cwd=directory,
                capture_output=True, text=True, check=True,
            )
        self.assertEqual(result.stdout, "'Ab1!?\n  'Cd2+-\n  'Ef3_=\n'Gh4/#\n")


class GadgetTests(unittest.TestCase):
    def test_maps_keyboard_to_its_sysfs_device_and_rejects_extra_functions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gadget = root / "gadget-deck"
            config = gadget / "configs" / "c.1"
            config.mkdir(parents=True)
            function = gadget / "functions" / "hid.keyboard"
            function.mkdir(parents=True)
            (config / "hid.keyboard").symlink_to(function, target_is_directory=True)
            (function / "report_length").write_text("8\n")
            (function / "report_desc").write_bytes(bytes.fromhex("05 01 09 06 A1 01"))
            (function / "dev").write_text("240:3\n")
            (gadget / "UDC").write_text("test-controller\n")

            sys_root = root / "sys"
            sys_device = sys_root / "class" / "hidg" / "hidg3"
            sys_device.mkdir(parents=True)
            char_devices = sys_root / "dev" / "char"
            char_devices.mkdir(parents=True)
            (char_devices / "240:3").symlink_to(sys_device, target_is_directory=True)
            dev_root = root / "dev"

            self.assertEqual(
                probe.find_keyboard(gadget, sys_root, dev_root),
                (dev_root / "hidg3", os.makedev(240, 3),
                 sys_root / "class" / "udc" / "test-controller" / "state"),
            )
            (config / "hid.mouse").symlink_to(function, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "keyboard only"):
                probe.find_keyboard(gadget, sys_root, dev_root)


class TransferTests(unittest.TestCase):
    def test_configuration_wait_times_out_without_a_host(self):
        state = Mock()
        state.read_text.return_value = "not attached\n"
        with patch.object(probe.time, "monotonic", side_effect=[0, 15]):
            with self.assertRaisesRegex(TimeoutError, "did not configure"):
                probe.wait_for_configuration(state)

    def test_sample_matches_preview_with_smilebasic_case_and_auto_indent(self):
        reports = []
        state = Mock()
        state.read_text.return_value = "configured\n"
        poller = Mock()
        poller.poll.return_value = [(11, select.POLLOUT)]

        def write(fd, report):
            self.assertEqual(fd, 11)
            reports.append(report)
            return len(report)

        with patch.object(probe.os, "write", side_effect=write), patch.object(probe.time, "sleep"):
            probe.send_sample(11, poller, state)

        self.assertEqual(reports[0], bytes(8))
        letters = "ABCDEFGH"
        symbols = {
            (0, 30): "1", (0, 31): "2", (0, 32): "3", (0, 33): "4",
            (2, 30): "!", (2, 32): "#", (2, 56): "?", (0, 56): "/",
            (0, 52): "'", (0, 45): "-", (2, 45): "_", (2, 46): "+", (0, 46): "=",
            (0, 44): " ",
        }
        lines = [""]
        for down, up in zip(reports[1::2], reports[2::2], strict=True):
            mods, padding, key, *rest = down
            self.assertEqual([padding, *rest], [0] * 6)
            self.assertEqual(up, bytes(8))
            if key == 40:
                previous_line = lines[-1]
                lines.append(" " * (len(previous_line) - len(previous_line.lstrip(" "))))
            elif key == 42:
                self.assertTrue(lines[-1].endswith(" "))
                lines[-1] = lines[-1][:-1]
            elif 4 <= key <= 11:
                self.assertIn(mods, (0, 2))
                letter = letters[key - 4]
                lines[-1] += letter.lower() if mods else letter
            else:
                lines[-1] += symbols[mods, key]
        self.assertEqual("\n".join(lines), probe.SAMPLE)

    def test_host_that_never_drains_neutral_report_gets_no_keys(self):
        state = Mock()
        state.read_text.return_value = "configured\n"
        poller = Mock()
        poller.poll.return_value = []
        with patch.object(probe.os, "write", return_value=8) as write:
            with self.assertRaises(TimeoutError):
                probe.send_sample(11, poller, state)
        write.assert_called_once_with(11, bytes(8))

    def test_interrupt_after_key_down_attempts_release(self):
        state = Mock()
        state.read_text.return_value = "configured\n"
        poller = Mock()
        poller.poll.return_value = [(11, select.POLLOUT)]
        with patch.object(probe.os, "write", return_value=8) as write:
            with patch.object(probe.time, "sleep", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    probe.send_sample(11, poller, state)
        self.assertEqual(write.call_count, 3)
        self.assertNotEqual(write.call_args_list[1].args[1], bytes(8))
        self.assertEqual(write.call_args_list[-1].args[1], bytes(8))

    def test_retries_busy_queue_with_the_whole_report(self):
        poller = Mock()
        poller.poll.return_value = [(11, select.POLLOUT)]
        report = bytes((2, 0, 4, 0, 0, 0, 0, 0))
        with patch.object(
            probe.os, "write", side_effect=[BlockingIOError(errno.EAGAIN, "busy"), 8],
        ) as write:
            probe.write_report(11, poller, report)
        self.assertEqual([entry.args for entry in write.call_args_list], [(11, report)] * 2)

    def test_short_report_is_not_retried_as_a_fragment(self):
        poller = Mock()
        with patch.object(probe.os, "write", return_value=4) as write:
            with self.assertRaisesRegex(OSError, "Short HID write"):
                probe.write_report(11, poller, bytes(8))
        write.assert_called_once()


if __name__ == "__main__":
    unittest.main()
