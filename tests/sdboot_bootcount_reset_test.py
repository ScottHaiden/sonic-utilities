#!/usr/bin/env python3

import argparse
import contextlib
import pathlib
import tempfile
import unittest
from unittest import mock

from sonic_sdboot_utils import bootcount_reset_main
from sonic_sdboot_utils import sdboot_config


class BootAssessmentTest(unittest.TestCase):

    @contextlib.contextmanager
    def make_namespace(self, *, dry_run: bool = False, reboot: bool = True):
        try:
            td = tempfile.TemporaryDirectory()
            tdpath = pathlib.Path(td.name)
            entries = tdpath / "loader/entries"
            entries.mkdir(parents=True)
            yield entries, argparse.Namespace(
                boot_mountpoint=tdpath,
                dry_run=dry_run,
                include_bootcount_in_oneshot=True,
                reboot=reboot,
            )
        finally:
            td.cleanup()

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

    def golden_sonie_entry(self, is_default: bool = True):
        return {
            "type": "type1",
            "id": "00-golden-sonie.conf",
            "path": "/efi/loader/entries/00-golden-sonie.conf",
            "root": "/efi",
            "title": "SONIE (golden)",
            "showTitle": "SONIE (golden)",
            "sortKey": "0",
            "linux": "/sonie-vs.efi",
            "isReported": True,
            "isDefault": is_default,
            "isSelected": False,
        }

    def make_bootctl_entry(
        self,
        identifier: str,
        *,
        reported: bool = True,
        default: bool = False,
        selected: bool = False,
        title: str | None = None,
        sort_key: str = "0xffffffffffffffff",
        boot_count: tuple[int, int] | None = None,
        entry_type: str = "type1",
    ):
        title = title if title is not None else identifier.replace(".conf", "")
        ret = {
            "type": entry_type,
            "id": identifier,
            "path": "/boot/loader/entries/sonic_a.conf",
            "root": "/boot",
            "title": title,
            "showTitle": title,
            "sortKey": sort_key,
            "options": (
                "root=UUID=22faf9ef-739a-4bf6-9f56-c38f3aae2cb4 rw"
                " net.ifnames=0 biosdevname=0 loop=/image-A/fs.squashfs"
                " loopfstype=squashfs systemd.unified_cgroup_hierarchy=0"
                " apparmor=1 security=apparmor varlog_size=4096"
                " usbcore.autosuspend=-1 console=tty0 console=ttyS0,115200n8"
                " quiet processor.max_cstate=1 intel_idle.max_cstate=0"
            ),
            "linux": "/SONIC/vmlinuz-6.1.0-29-2-amd64",
            "initrd": ["/SONIC/initrd.img-6.1.0-29-2-amd64"],
            "isReported": reported,
            "isDefault": default,
            "isSelected": selected,
        }

        if boot_count is not None:
            ret["truesLeft"], ret["triesDone"] = boot_count

        return ret

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_one_entry_a_selected(self, rb: mock.MagicMock):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry("sonic_a.conf", selected=True),
        ]]
        self.assertEqual(bootcount_reset_main._get_cur_boot(), "sonic_a.conf")
        rb.assert_called_once()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_two_entries_a_selected(self, rb: mock.MagicMock):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry("sonic_a.conf", selected=True),
            self.make_bootctl_entry("sonic_b.conf", selected=False),
        ]]
        self.assertEqual(bootcount_reset_main._get_cur_boot(), "sonic_a.conf")
        rb.assert_called_once()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_two_entries_b_selected(self, rb: mock.MagicMock):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry("sonic_a.conf", selected=False),
            self.make_bootctl_entry("sonic_b.conf", selected=True),
        ]]
        self.assertEqual(bootcount_reset_main._get_cur_boot(), "sonic_b.conf")
        rb.assert_called_once()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_one_entry_none_selected(self, rb: mock.MagicMock):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry("sonic_a.conf", selected=False),
            self.make_bootctl_entry("sonic_b.conf", selected=False),
        ]]
        self.assertIsNone(bootcount_reset_main._get_cur_boot())
        rb.assert_called_once()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_one_entry_two_selected(self, rb: mock.MagicMock):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry("sonic_a.conf", selected=True),
            self.make_bootctl_entry("sonic_b.conf", selected=True),
        ]]
        with self.assertRaises(ValueError):
            bootcount_reset_main._get_cur_boot()
        rb.assert_called_once()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_bootcount_workaround_a_selected(
        self, rb: mock.MagicMock
    ):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry(
                "sonic_b.conf",
                reported=False,
                boot_count=(1, 0),
            ),
            self.make_bootctl_entry(
                "sonic_a.conf",
                reported=False,
                boot_count=(0, 1),
            ),
            self.make_bootctl_entry(
                "sonic_a+1-0.conf",
                reported=True,
                boot_count=None,
                selected=True,
                entry_type="loader",
            ),
            self.make_bootctl_entry(
                "sonic_b+1-0.conf",
                reported=True,
                boot_count=None,
                entry_type="loader",
            ),
        ]]
        self.assertEqual(bootcount_reset_main._get_cur_boot(), "sonic_a.conf")

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._run_bootctl")
    def test_get_cur_boot_bootcount_workaround_b_selected(
        self, rb: mock.MagicMock
    ):
        rb.side_effect = [[
            self.golden_sonie_entry(),
            self.make_bootctl_entry(
                "sonic_a.conf",
                reported=False,
                boot_count=(1, 0),
            ),
            self.make_bootctl_entry(
                "sonic_b.conf",
                reported=False,
                boot_count=(0, 1),
            ),
            self.make_bootctl_entry(
                "sonic_a+1-0.conf",
                reported=True,
                boot_count=None,
                entry_type="loader",
            ),
            self.make_bootctl_entry(
                "sonic_b+1-0.conf",
                reported=True,
                boot_count=None,
                selected=True,
                entry_type="loader",
            ),
        ]]
        self.assertEqual(bootcount_reset_main._get_cur_boot(), "sonic_b.conf")

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_happy_path_one_blessed_config(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a.conf")
            bootcount_reset_main.main(
                argparse.Namespace(boot_loader_entries_dir=td, dry_run=False)
            )
            rb.assert_called_once_with(td / "sonic_a.conf", dry_run=False)

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_happy_path_one_counted_config(
        self,
        rb: mock.MagicMock,
        gcb: mock.MagicMock,
    ):
        # Get current boot should return 'sonic_a'; there should only exist a
        # bootcounted version. It should be reset.
        gcb.side_effect = ["sonic_a.conf"]
        with self.tempdir() as td:
            self.make_sdboot_conf((1 << 64) - 1).write_file(td / "sonic_a+0-1.conf")
            bootcount_reset_main.main(
                argparse.Namespace(boot_loader_entries_dir=td, dry_run=False)
            )
            rb.assert_called_once_with(td / "sonic_a+0-1.conf", dry_run=False)

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_one_missing_config(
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
                bootcount_reset_main.main(
                    argparse.Namespace(boot_loader_entries_dir=td, dry_run=False)
                )
            rb.assert_not_called()

    @mock.patch("sonic_sdboot_utils.bootcount_reset_main._get_cur_boot")
    @mock.patch("sonic_sdboot_utils.sdboot_config.reset_bootcount")
    def test_main_two_matching_configs(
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
                r"Found multiple confs matching sonic_a.conf: \['sonic_a\+0-1.conf', 'sonic_a.conf'\]",
            ):
                bootcount_reset_main.main(
                    argparse.Namespace(boot_loader_entries_dir=td, dry_run=False)
                )
            rb.assert_not_called()


if __name__ == "__main__":
    unittest.main()
