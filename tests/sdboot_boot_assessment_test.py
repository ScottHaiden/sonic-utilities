#!/usr/bin/env python3

import argparse
import contextlib
import pathlib
import tempfile
import unittest
from unittest import mock

from sonic_sdboot_utils import boot_assessment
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
            version="dummy-ver",
            sort_key=sort_key,
            linux=pathlib.Path("dev/null"),
            initrd=pathlib.Path("dev/null"),
            options=["rw"],
            image_dir=pathlib.Path("image-A"),
        )

    def test_find_sonics_nonexistent_dir(self):
        self.maxDiff = None
        with self.tempdir() as epath:
            confs = boot_assessment._find_sonics(epath / "dir/that/doesn't/exist")
            self.assertEqual(confs, [])

    def test_find_sonics_filters_and_orders_ba(self):
        self.maxDiff = None
        with self.tempdir() as epath:
            self.make_sdboot_conf(0x1001).write_file(epath / "sonic_x+1-1.conf")
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a+1-1.conf")
            self.make_sdboot_conf(0x0FFF).write_file(epath / "sonic_b+1-1.conf")
            self.make_sdboot_conf(0x0FFE).write_file(epath / "sonic_c+1-1.conf")

            confs = boot_assessment._find_sonics(epath)
            self.assertListEqual(
                confs,
                [
                    (
                        "sonic_b+1-1.conf",
                        self.make_sdboot_conf(0x0FFF),
                    ),
                    (
                        "sonic_a+1-1.conf",
                        self.make_sdboot_conf(0x1000),
                    ),
                ],
            )

    def test_find_sonics_filters_and_orders_ab(self):
        self.maxDiff = None
        with self.tempdir() as epath:
            self.make_sdboot_conf(0x1001).write_file(epath / "sonic_x+1-1.conf")
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b+1-1.conf")
            self.make_sdboot_conf(0x0FFF).write_file(epath / "sonic_a+1-1.conf")
            self.make_sdboot_conf(0x0FFE).write_file(epath / "sonic_c+1-1.conf")

            confs = boot_assessment._find_sonics(epath)
            self.assertListEqual(
                confs,
                [
                    (
                        "sonic_a+1-1.conf",
                        self.make_sdboot_conf(0x0FFF),
                    ),
                    (
                        "sonic_b+1-1.conf",
                        self.make_sdboot_conf(0x1000),
                    ),
                ],
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_empty_boot(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (boot, ns):
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_not_called()
        attempt_dhcp.assert_called_with(
            boot_assessment.DHCPLength.LONG,
            dry_run=False,
        )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_no_entries_dir(self, reboot, attempt_dhcp, set_os):
        with self.tempdir() as tdpath:
            boot_assessment.main(
                argparse.Namespace(
                    boot_mountpoint=tdpath,
                    dry_run=False,
                    include_bootcount_in_oneshot=True,
                    reboot=True,
                )
            )
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_not_called()
        attempt_dhcp.assert_called_with(
            boot_assessment.DHCPLength.LONG,
            dry_run=False,
        )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_one_good(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+1-0.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_called_once_with(
            sdboot_config.SdbootEntry("sonic_a", (1, 0)),
            include_bootcount=True,
            dry_run=False,
        )
        attempt_dhcp.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_one_bad(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+0-1.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_not_called()
        attempt_dhcp.assert_called_with(
            boot_assessment.DHCPLength.SHORT, dry_run=False
        )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_two_confs_none_bad(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            # sonic_b is 'primary' since it has the lower sort key.
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+1-0.conf")
            self.make_sdboot_conf(0x0FFF).write_file(entries / "sonic_b+1-0.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_called_once_with(
            sdboot_config.SdbootEntry("sonic_b", (1, 0)),
            include_bootcount=True,
            dry_run=False,
        )
        attempt_dhcp.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_two_confs_pri_bad(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            # sonic_b is 'primary' since it has the lower sort key.
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+1-0.conf")
            self.make_sdboot_conf(0x0FFF).write_file(entries / "sonic_b+0-1.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_called_once_with(
            sdboot_config.SdbootEntry("sonic_a", (1, 0)),
            include_bootcount=True,
            dry_run=False,
        )
        attempt_dhcp.assert_not_called()

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_two_confs_alt_bad(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            # sonic_b is 'primary' since it has the lower sort key.
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+0-1.conf")
            self.make_sdboot_conf(0x0FFF).write_file(entries / "sonic_b+1-0.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_not_called()
        attempt_dhcp.assert_called_with(
            boot_assessment.DHCPLength.SHORT, dry_run=False
        )

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_two_confs_both_bad(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            # sonic_b is 'primary' since it has the lower sort key.
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+0-1.conf")
            self.make_sdboot_conf(0x0FFF).write_file(entries / "sonic_b+0-1.conf")
            boot_assessment.main(ns)
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_not_called()
        attempt_dhcp.assert_called_with(
            boot_assessment.DHCPLength.SHORT, dry_run=False
        )

    def test_reset_sonies_resets_only_sonie(self):
        with self.tempdir() as epath:
            (epath / "sonie+0-1.conf").write_text(
                "title SONIE\nsort-key 0\nlinux /sonie-broadcom.efi\n"
            )
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a+0-1.conf")

            boot_assessment._reset_sonies(epath, dry_run=False)

            self.assertTrue((epath / "sonie+1-0.conf").exists())
            self.assertFalse((epath / "sonie+0-1.conf").exists())
            self.assertTrue((epath / "sonic_a+0-1.conf").exists())

    @mock.patch("sonic_sdboot_utils.sdboot_config.set_oneshot")
    @mock.patch("sonic_sdboot_utils.boot_assessment.attempt_dhcp")
    @mock.patch("sonic_sdboot_utils.boot_assessment.reboot")
    def test_main_resets_sonie_bootcount(self, reboot, attempt_dhcp, set_os):
        with self.make_namespace() as (entries, ns):
            (entries / "sonie+0-1.conf").write_text(
                "title SONIE\nsort-key 0\nlinux /sonie-broadcom.efi\n"
            )
            self.make_sdboot_conf(0x1000).write_file(entries / "sonic_a+1-0.conf")
            boot_assessment.main(ns)

            self.assertTrue((entries / "sonie+1-0.conf").exists())
            self.assertFalse((entries / "sonie+0-1.conf").exists())
        reboot.assert_called_once_with(dry_run=False)
        set_os.assert_called_once_with(
            sdboot_config.SdbootEntry("sonic_a", (1, 0)),
            include_bootcount=True,
            dry_run=False,
        )
        attempt_dhcp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
