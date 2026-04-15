#!/usr/bin/env python3

import argparse
import contextlib
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from sonic_sdboot_utils import boot_control_main
from sonic_sdboot_utils import sdboot_config


class BootAssessmentTest(unittest.TestCase):

    @contextlib.contextmanager
    def tempdir(self):
        try:
            tempdir = tempfile.TemporaryDirectory()
            yield pathlib.Path(tempdir.name)
        finally:
            tempdir.cleanup()

    def make_sdboot_conf(self, sort_key) -> sdboot_config.SdbootConfig:
        """Create a dummy sd-boot config with the given sort key."""
        return sdboot_config.SdbootConfig(
            title="dummy",
            sort_key=sort_key,
            linux=pathlib.Path("dev/null"),
            initrd=pathlib.Path("dev/null"),
            options=["rw"],
        )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_main_set_next_boot_happy_path(
        self, gcb: mock.MagicMock, so: mock.MagicMock
    ):
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            boot_control_main.main(
                argparse.Namespace(
                    action="set-next-boot",
                    include_bootcount_in_oneshot=True,
                    boot_loader_entries_dir=td,
                    efivars_path=td,
                    dry_run=False,
                )
            )
            so.assert_called_once_with(
                sdboot_config.SdbootEntry("sonic_a", None),
                include_bootcount=True,
                dry_run=False,
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_main_set_next_boot_happy_path_oneshot_already_set(
        self, gcb: mock.MagicMock, so: mock.MagicMock
    ):
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            with open(
                td / "LoaderEntryOneShot-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f", "w"
            ):
                pass
            boot_control_main.main(
                argparse.Namespace(
                    action="set-next-boot",
                    include_bootcount_in_oneshot=True,
                    boot_loader_entries_dir=td,
                    efivars_path=td,
                    dry_run=False,
                )
            )
            so.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_main_set_next_reported_config_missing(
        self, gcb: mock.MagicMock, so: mock.MagicMock
    ):
        gcb.side_effect = ["sonic_b.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            with self.assertRaisesRegex(
                SystemExit,
                "Selected boot is sonic_b.conf but found no matching confs.",
            ):
                boot_control_main.main(
                    argparse.Namespace(
                        action="set-next-boot",
                        include_bootcount_in_oneshot=True,
                        boot_loader_entries_dir=td,
                        efivars_path=td,
                        dry_run=False,
                    )
                )
            so.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_main_set_next_boot_happy_path_bootcount(
        self, gcb: mock.MagicMock, so: mock.MagicMock
    ):
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a+1-0.conf")
            boot_control_main.main(
                argparse.Namespace(
                    action="set-next-boot",
                    include_bootcount_in_oneshot=True,
                    boot_loader_entries_dir=td,
                    efivars_path=td,
                    dry_run=False,
                )
            )
            so.assert_called_once_with(
                sdboot_config.SdbootEntry("sonic_a", (1, 0)),
                include_bootcount=True,
                dry_run=False,
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_reset_bootcount_happy_path_one_blessed_config(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            boot_control_main.main(
                argparse.Namespace(
                    action="reset-bootcount",
                    boot_loader_entries_dir=td,
                    dry_run=False,
                )
            )
            rb.assert_called_once_with(td / "sonic_a.conf", dry_run=False)

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_reset_bootcount_happy_path_one_counted_config(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        # Get current boot should return 'sonic_a'; there should only exist a
        # bootcounted version. It should be reset.
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a+0-1.conf")
            boot_control_main.main(
                argparse.Namespace(
                    action="reset-bootcount",
                    boot_loader_entries_dir=td,
                    dry_run=False,
                )
            )
            rb.assert_called_once_with(td / "sonic_a+0-1.conf", dry_run=False)

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_reset_bootcount_one_missing_config(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        # Get current boot should return 'sonic_a'; there should only exist a
        # bootcounted version. It should be reset.
        gcb.side_effect = ["sonic_b.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a+0-1.conf")
            with self.assertRaisesRegex(
                SystemExit,
                "Selected boot is sonic_b.conf but found no matching confs",
            ):
                boot_control_main.main(
                    argparse.Namespace(
                        action="reset-bootcount",
                        boot_loader_entries_dir=td,
                        dry_run=False,
                    )
                )
            rb.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_reset_bootcount_two_matching_configs(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        # Get current boot should return 'sonic_a'; there should only exist a
        # bootcounted version. It should be reset.
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a+0-1.conf")
            with self.assertRaisesRegex(
                SystemExit,
                r"Found multiple confs matching sonic_a.conf: \['sonic_a\+0-1.conf',"
                r" 'sonic_a.conf'\]",
            ):
                boot_control_main.main(
                    argparse.Namespace(
                        action="reset-bootcount",
                        boot_loader_entries_dir=td,
                        dry_run=False,
                    )
                )
            rb.assert_not_called()

    def test_parse_args_defaults(self):
        for action in ["set-next-boot", "reset-bootcount"]:
            with mock.patch("sys.argv", ["main", action]):
                ns = boot_control_main._parse_args()
                expected = argparse.Namespace(
                    dry_run=True,
                    include_bootcount_in_oneshot=True,
                    boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                    efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                    action=action,
                )
                self.assertEqual(ns, expected)

    def test_parse_args_invalid_or_missing_action(self):
        with mock.patch("sys.argv", ["main"]):
            with self.assertRaises(SystemExit, msg=2):
                boot_control_main._parse_args()

        with mock.patch("sys.argv", ["main", "unknown-job"]):
            with self.assertRaises(SystemExit, msg=2):
                boot_control_main._parse_args()

    def test_parse_args_boot_loader_entries_dir(self):
        with mock.patch(
            "sys.argv",
            ["main", "set-next-boot", "--boot-loader-entries-dir=/something/cool"],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=True,
                include_bootcount_in_oneshot=True,
                boot_loader_entries_dir=pathlib.Path("/something/cool"),
                efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)

    def test_parse_args_efivars_path(self):
        with mock.patch(
            "sys.argv",
            ["main", "set-next-boot", "--efivars-path=/something/cool"],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=True,
                include_bootcount_in_oneshot=True,
                boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                efivars_path=pathlib.Path("/something/cool"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)

    def test_parse_args_dryrun(self):
        with mock.patch(
            "sys.argv",
            ["main", "set-next-boot", "--no-dry-run"],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=False,
                include_bootcount_in_oneshot=True,
                boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)

        with mock.patch(
            "sys.argv",
            ["main", "set-next-boot", "--no-dry-run", "--dry-run"],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=True,
                include_bootcount_in_oneshot=True,
                boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)

    def test_parse_args_include_bootcount_in_oneshot(self):
        with mock.patch(
            "sys.argv",
            ["main", "set-next-boot", "--no-include-bootcount-in-oneshot"],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=True,
                include_bootcount_in_oneshot=False,
                boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)

        with mock.patch(
            "sys.argv",
            [
                "main",
                "set-next-boot",
                "--no-include-bootcount-in-oneshot",
                "--include-bootcount-in-oneshot",
            ],
        ):
            ns = boot_control_main._parse_args()
            expected = argparse.Namespace(
                dry_run=True,
                include_bootcount_in_oneshot=True,
                boot_loader_entries_dir=pathlib.Path("/boot/loader/entries"),
                efivars_path=pathlib.Path("/sys/firmware/efi/efivars"),
                action="set-next-boot",
            )
            self.assertEqual(ns, expected)


if __name__ == "__main__":
    unittest.main()
