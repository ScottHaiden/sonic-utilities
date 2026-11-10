#!/usr/bin/env python3

import argparse
import collections
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from sonic_sdboot_utils import install_main
from sonic_sdboot_utils import sdboot_config
from sonic_sdboot_utils import utils

_UINT64_MAX = (1 << 64) - 1


def _is_mount_override(mounts):
    """Returns an is_mount that returns true only for the paths in mounts"""
    paths = set(pathlib.Path(path) for path in mounts)
    return lambda path: path in paths


def _mount_override(valids):
    """Returns an "is_mount" override that just checks for specific arguments."""

    def inner(*args, **kwargs):
        if (args, kwargs) in valids:
            return
        raise utils.MountError()

    return inner


class MainTest(unittest.TestCase):
    """Unit tests for the install functions."""

    def make_sdboot_conf(self, sort_key):
        """Create a dummy sd-boot config with the given sort key."""
        return sdboot_config.SdbootConfig(
            title="dummy",
            version="DummyVersion",
            sort_key=sort_key,
            linux=pathlib.Path("dev/null"),
            initrd=pathlib.Path("dev/null"),
            options=["rw"],
            image_dir=pathlib.Path("DummyImageName"),
        )

    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_unmounted_boot(self, is_mount, udie):
        is_mount.side_effect = _is_mount_override([])
        udie.return_value = utils.InstallEnvironment.SONIE

        with self.assertRaisesRegex(
            install_main.InstallError, "/boot is not mounted"
        ):
            install_main.ensure_mountpoints_sonie(pathlib.Path("/tmp/something"))

    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.utils.run_cmd")
    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_unmounted_success(
        self, is_mount, udie, uumt, run_cmd, mount
    ):
        uumt.return_value = None
        udie.return_value = utils.InstallEnvironment.SONIE

        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])

            def mock_run_cmd(args):
                valids = {
                    ("mount", "--move", dpath, hpath),
                    ("mount", "--make-rprivate", "/"),
                }
                return 0 if tuple(args) in valids else 1

            run_cmd.side_effect = mock_run_cmd
            mount.return_value = None

            install_main.ensure_mountpoints_sonie(
                pathlib.Path(demo), pathlib.Path(boot), pathlib.Path(host)
            )

            mount.assert_has_calls(
                [mock.call(bpath, hpath / "boot", options=["bind"])]
            )

    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.utils.run_cmd")
    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_unmounted_move_fails(
        self, is_mount, udie, uumt, run_cmd, mount
    ):
        uumt.return_value = None
        udie.return_value = utils.InstallEnvironment.SONIE

        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])

            def mock_run_cmd(args):
                valids = {
                    ("mount", "--make-rprivate", "/"),
                }
                return 0 if tuple(args) in valids else 1

            run_cmd.side_effect = mock_run_cmd
            mount.return_value = None

            with self.assertRaisesRegex(install_main.InstallError, ""):
                install_main.ensure_mountpoints_sonie(
                    pathlib.Path(demo), pathlib.Path(boot), pathlib.Path(host)
                )

    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.utils.run_cmd")
    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_bind_fails(
        self, is_mount, udie, uumt, run_cmd, mount
    ):
        uumt.return_value = None
        udie.return_value = utils.InstallEnvironment.SONIE

        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            def mock_run_cmd(args):
                valids = {
                    ("mount", "--move", dpath, hpath),
                    ("mount", "--make-rprivate", "/"),
                }
                return 0 if tuple(args) in valids else 1

            run_cmd.side_effect = mock_run_cmd
            mount.return_value = None

            install_main.ensure_mountpoints_sonie(dpath, bpath, hpath)

            mount.assert_has_calls(
                [mock.call(bpath, hpath / "boot", options=["bind"])]
            )

    @mock.patch("sonic_sdboot_utils.utils.umount")
    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonic_happy_path(self, is_mount, mount, umount):
        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath, hpath])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            install_main.ensure_mountpoints_sonic(dpath, bpath, hpath)

            umount.assert_not_called()
            mount.assert_called_once()

    @mock.patch("sonic_sdboot_utils.utils.umount")
    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonic_happy_path_host_boot_mounted(
        self, is_mount, mount, umount
    ):
        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath, hpath, hpath / "boot"])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            install_main.ensure_mountpoints_sonic(dpath, bpath, hpath)

            umount.assert_called_once_with(hpath / "boot")
            mount.assert_called_once()

    @mock.patch("sonic_sdboot_utils.utils.umount")
    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonic_missing_boot_mount(
        self, is_mount, mount, umount
    ):
        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([hpath])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            with self.assertRaisesRegex(
                install_main.InstallError,
                re.escape(f"Missing mountpoints: {[bpath]}"),
            ):
                install_main.ensure_mountpoints_sonic(dpath, bpath, hpath)

            umount.assert_not_called()
            mount.assert_not_called()

    @mock.patch("sonic_sdboot_utils.utils.umount")
    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonic_missing_host_mount(
        self, is_mount, mount, umount
    ):
        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            with self.assertRaisesRegex(
                install_main.InstallError,
                re.escape(f"Missing mountpoints: {[hpath]}"),
            ):
                install_main.ensure_mountpoints_sonic(dpath, bpath, hpath)

            umount.assert_not_called()
            mount.assert_not_called()

    @mock.patch("sonic_sdboot_utils.utils.umount")
    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonic_missing_all_mounts(
        self, is_mount, mount, umount
    ):
        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([])
            mount.side_effect = _mount_override(
                [((bpath, hpath / "boot"), {"options": ["bind"]})]
            )

            with self.assertRaisesRegex(
                install_main.InstallError,
                re.escape(f"Missing mountpoints: {sorted([hpath, bpath])}"),
            ):
                install_main.ensure_mountpoints_sonic(dpath, bpath, hpath)

            umount.assert_not_called()
            mount.assert_not_called()

    @mock.patch(
        "sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None
    )
    def test_get_new_id_empty_dir(self, gcb):
        with tempfile.TemporaryDirectory() as entries:
            self.assertEqual(
                install_main._get_new_id(pathlib.Path(entries)),
                ("sonic_a", _UINT64_MAX),
            )
            gcb.assert_called_once_with(install_main._EFIVARS_PATH)

    @mock.patch(
        "sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None
    )
    def test_get_new_id_nonexistent_dir(self, gcb):
        with tempfile.TemporaryDirectory() as entries:
            self.assertEqual(
                install_main._get_new_id(pathlib.Path(entries) / "nonexistent"),
                ("sonic_a", _UINT64_MAX)
            )
            gcb.assert_called_once_with(install_main._EFIVARS_PATH)

    @mock.patch(
        "sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None
    )
    def test_get_new_id_one_conf_returns_other(self, _gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(_UINT64_MAX).write_file(epath / "sonic_a.conf")
            self.assertEqual(
                install_main._get_new_id(epath), ("sonic_b", _UINT64_MAX - 1)
            )

        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0xFFFF).write_file(epath / "sonic_b.conf")
            self.assertEqual(install_main._get_new_id(epath), ("sonic_a", 0xFFFE))

    @mock.patch(
        "sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None
    )
    def test_get_new_id_irrelevant_ignored(self, _gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0).write_file(epath / "sonic_c.conf")
            self.make_sdboot_conf(1).write_file(epath / "sonic_d.conf")
            self.make_sdboot_conf(2).write_file(epath / "sonic_e.conf")
            self.make_sdboot_conf(3).write_file(epath / "Garbage.conf")
            self.assertEqual(
                install_main._get_new_id(epath), ("sonic_a", _UINT64_MAX)
            )

    @mock.patch(
        "sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None
    )
    def test_get_new_id_return_highest_if_two(self, _gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_b.conf")
            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_b", 0xFFF),
            )

        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b.conf")
            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_a", 0xFFF),
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_get_new_id_from_cur_boot_blessed(self, gcb):
        efivars = pathlib.Path("/some/efivars")
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            # Even though sonic_a has the higher sort key, if sonic_a is the current
            # boot, _get_new_id must return sonic_b and sonic_a's sort_key - 1.
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b.conf")
            gcb.return_value = sdboot_config.SdbootEntry("sonic_a", None)

            self.assertEqual(
                install_main._get_new_id(epath, efivars_path=efivars),
                ("sonic_b", 0x1FFF),
            )
            gcb.assert_called_once_with(efivars)

        gcb.reset_mock()
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            # Conversely, if sonic_b is the current boot, return sonic_a and
            # sonic_b's sort_key - 1.
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_b.conf")
            gcb.return_value = sdboot_config.SdbootEntry("sonic_b", None)

            self.assertEqual(
                install_main._get_new_id(epath, efivars_path=efivars),
                ("sonic_a", 0x1FFF),
            )
            gcb.assert_called_once_with(efivars)

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_get_new_id_from_cur_boot_bootcounted(self, gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_a+1-0.conf")
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b+1-0.conf")
            gcb.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))

            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_b", 0x1FFF),
            )

        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a+1-0.conf")
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_b+1-0.conf")
            gcb.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))

            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_a", 0x1FFF),
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_get_new_id_cur_boot_conf_missing_falls_back(self, gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_b.conf")
            # Current boot entry config does not exist in loader_entries (e.g. SONiE).
            gcb.return_value = sdboot_config.SdbootEntry("sonie", None)

            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_b", 0xFFF),
            )

    @mock.patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
    def test_get_new_id_cur_boot_sonie_in_loader_entries_ignored(self, gcb):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            (epath / "sonie+1-0.conf").write_text(
                "title SONIE\nsort-key 0\nlinux /sonie-broadcom.efi\n"
            )
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_a.conf")
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_b.conf")
            gcb.return_value = sdboot_config.SdbootEntry("sonie", (1, 0))

            self.assertEqual(
                install_main._get_new_id(epath),
                ("sonic_b", 0xFFF),
            )

    def test_get_sort_key_for_slot_a_empty_dir(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_a", epath),
                _UINT64_MAX,
            )

    def test_get_sort_key_for_slot_b_empty_dir(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_b", epath),
                _UINT64_MAX,
            )

    def test_get_sort_key_for_slot_a_when_only_a_exists(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_a+1-0.conf")
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_a", epath),
                _UINT64_MAX,
            )

    def test_get_sort_key_for_slot_b_when_a_exists(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x2000).write_file(epath / "sonic_a+1-0.conf")
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_b", epath),
                0x1FFF,
            )

    def test_get_sort_key_for_slot_a_when_b_exists(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b+1-0.conf")
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_a", epath),
                0xFFF,
            )

    def test_get_sort_key_for_slot_b_when_only_b_exists(self):
        with tempfile.TemporaryDirectory() as entries:
            epath = pathlib.Path(entries)
            self.make_sdboot_conf(0x1000).write_file(epath / "sonic_b+1-0.conf")
            self.assertEqual(
                install_main._get_sort_key_for_slot("sonic_b", epath),
                _UINT64_MAX,
            )

    @mock.patch("os.getenv")
    def test_bootloader_menu_config_happy_path(self, getenv):
        self.maxDiff = None
        env = {}
        # Override new id finder to return an otherwise impossible ID.
        getenv.side_effect = env.get

        uuid = "011e416c-2289-4e4e-ac7e-a9ad5766edb9"

        with tempfile.TemporaryDirectory() as boot:
            bootpath = pathlib.Path(boot)
            ble = bootpath / "loader/entries"
            ble.mkdir(parents=True)

            sonie = bootpath / "SONIE"
            sonie.mkdir()

            linux = sonie / "linux-1.2.3"
            initrd = sonie / "initrd-1.2.3"

            for artifact in [linux, initrd]:
                with open(artifact, "w"):
                    pass

            install_main.bootloader_menu_config(
                linux=linux.relative_to(bootpath),
                version="DummyVersion",
                initrd=initrd.relative_to(bootpath),
                root_arg=f"UUID={uuid}",
                fs_squashfs="image-A/fs.squashfs",
                boot_path=bootpath,
                conf_id="sonic_x",
                sort_key=42,
                extra_kernel_args=[],
                image_name="DummyImageName",
            )

            conf = sdboot_config.SdbootConfig.from_file(
                ble / "sonic_x+1-0.conf"
            ).to_dict()

            self.assertDictEqual(
                conf,
                {
                    "initrd": initrd.relative_to(bootpath),
                    "linux": linux.relative_to(bootpath),
                    "options": [
                        f"root=UUID={uuid}",
                        "rw",
                        "net.ifnames=0",
                        "biosdevname=0",
                        "loop=/image-A/fs.squashfs",
                        "loopfstype=squashfs",
                        "systemd.unified_cgroup_hierarchy=0",
                        "apparmor=1",
                        "security=apparmor",
                        "usbcore.autosuspend=-1",
                    ],
                    "sort-key": "0x000000000000002a",
                    "title": "sonic_x",
                    "version": "DummyVersion",
                    "image-dir": pathlib.Path("DummyImageName"),
                },
            )

    @mock.patch("os.getenv")
    def test_bootloader_menu_config_happy_path_with_envs(self, getenv):
        env = {"VAR_LOG_SIZE": "1024"}
        # Override new id finder to return an otherwise impossible ID.
        getenv.side_effect = env.get

        uuid = "011e416c-2289-4e4e-ac7e-a9ad5766edb9"

        with tempfile.TemporaryDirectory() as boot:
            bootpath = pathlib.Path(boot)
            ble = bootpath / "loader/entries"
            ble.mkdir(parents=True)

            sonie = bootpath / "SONIE"
            sonie.mkdir()

            linux = sonie / "linux-1.2.3"
            initrd = sonie / "initrd-1.2.3"

            for artifact in [linux, initrd]:
                with open(artifact, "w"):
                    pass

            install_main.bootloader_menu_config(
                linux=linux.relative_to(bootpath),
                version="DummyVersion",
                initrd=initrd.relative_to(bootpath),
                root_arg=f"UUID={uuid}",
                fs_squashfs="image-A/fs.squashfs",
                boot_path=bootpath,
                conf_id="sonic_x",
                sort_key=42,
                extra_kernel_args=["here", "is", "some", "more", "stuff"],
                image_name="DummyImageName",
            )

            conf = sdboot_config.SdbootConfig.from_file(
                ble / "sonic_x+1-0.conf"
            ).to_dict()

            self.assertDictEqual(
                conf,
                {
                    "initrd": initrd.relative_to(bootpath),
                    "linux": linux.relative_to(bootpath),
                    "options": [
                        f"root=UUID={uuid}",
                        "rw",
                        "net.ifnames=0",
                        "biosdevname=0",
                        "loop=/image-A/fs.squashfs",
                        "loopfstype=squashfs",
                        "systemd.unified_cgroup_hierarchy=0",
                        "apparmor=1",
                        "security=apparmor",
                        "varlog_size=1024",
                        "usbcore.autosuspend=-1",
                        "here",
                        "is",
                        "some",
                        "more",
                        "stuff",
                    ],
                    "sort-key": "0x000000000000002a",
                    "title": "sonic_x",
                    "version": "DummyVersion",
                    "image-dir": pathlib.Path("DummyImageName"),
                },
            )

    def test_bootloader_menu_config_missing_linux(self):
        uuid = "011e416c-2289-4e4e-ac7e-a9ad5766edb9"

        with tempfile.TemporaryDirectory() as boot:
            bootpath = pathlib.Path(boot)
            ble = bootpath / "loader/entries"
            ble.mkdir(parents=True)

            sonie = bootpath / "SONIE"
            sonie.mkdir()

            linux = sonie / "linux-1.2.3"
            initrd = sonie / "initrd-1.2.3"

            with open(initrd, "w") as f:
                pass

            with self.assertRaisesRegex(
                FileNotFoundError,
                "Could not find linux artifact SONIE/linux-1.2.3 within .*",
            ):
                install_main.bootloader_menu_config(
                    linux=linux.relative_to(bootpath),
                    initrd=initrd.relative_to(bootpath),
                    version="DummyVersion",
                    root_arg=f"UUID={uuid}",
                    fs_squashfs="image-A/fs.squashfs",
                    boot_path=bootpath,
                    conf_id="sonic_x",
                    sort_key=42,
                    extra_kernel_args=[],
                    image_name="DummyImage",
                )

    def test_bootloader_menu_config_missing_initrd(self):
        uuid = "011e416c-2289-4e4e-ac7e-a9ad5766edb9"

        with tempfile.TemporaryDirectory() as boot:
            bootpath = pathlib.Path(boot)
            ble = bootpath / "loader/entries"
            ble.mkdir(parents=True)

            sonie = bootpath / "SONIE"
            sonie.mkdir()

            linux = sonie / "linux-1.2.3"
            initrd = sonie / "initrd-1.2.3"

            with open(linux, "w") as f:
                pass

            with self.assertRaisesRegex(
                FileNotFoundError,
                "Could not find initrd artifact SONIE/initrd-1.2.3 within .*",
            ):
                install_main.bootloader_menu_config(
                    linux=linux.relative_to(bootpath),
                    initrd=initrd.relative_to(bootpath),
                    version="DummyVersion",
                    root_arg=f"UUID={uuid}",
                    fs_squashfs="image-A/fs.squashfs",
                    boot_path=bootpath,
                    conf_id="sonic_x",
                    sort_key=42,
                    extra_kernel_args=[],
                    image_name="DummyImageName",
                )

    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_unmount_tree_fails(
        self, is_mount, udie, uumt
    ):
        is_mount.side_effect = _is_mount_override([pathlib.Path("/boot")])
        udie.return_value = utils.InstallEnvironment.SONIE
        uumt.side_effect = utils.UnmountError("unmount failure")

        with self.assertRaisesRegex(install_main.InstallError, "unmount failure"):
            install_main.ensure_mountpoints_sonie(
                pathlib.Path("/demo"), pathlib.Path("/boot"), pathlib.Path("/host")
            )

    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.utils.run_cmd")
    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_make_rprivate_warning(
        self, is_mount, udie, uumt, run_cmd, mount
    ):
        uumt.return_value = None
        udie.return_value = utils.InstallEnvironment.SONIE

        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])

            def mock_run_cmd(args):
                if tuple(args) == ("mount", "--make-rprivate", "/"):
                    return 1
                if tuple(args) == ("mount", "--move", dpath, hpath):
                    return 0
                return 1

            run_cmd.side_effect = mock_run_cmd
            mount.return_value = None

            install_main.ensure_mountpoints_sonie(dpath, bpath, hpath)
            mount.assert_has_calls(
                [mock.call(bpath, hpath / "boot", options=["bind"])]
            )

    @mock.patch("sonic_sdboot_utils.utils.mount")
    @mock.patch("sonic_sdboot_utils.utils.run_cmd")
    @mock.patch("sonic_sdboot_utils.utils.unmount_tree")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    @mock.patch("sonic_sdboot_utils.install_main._is_mount")
    def test_ensure_mountpoints_sonie_bind_mount_error(
        self, is_mount, udie, uumt, run_cmd, mount
    ):
        uumt.return_value = None
        udie.return_value = utils.InstallEnvironment.SONIE

        with (
            tempfile.TemporaryDirectory() as demo,
            tempfile.TemporaryDirectory() as boot,
            tempfile.TemporaryDirectory() as host,
        ):
            dpath = pathlib.Path(demo)
            bpath = pathlib.Path(boot)
            hpath = pathlib.Path(host)
            is_mount.side_effect = _is_mount_override([bpath])

            def mock_run_cmd(args):
                valids = {
                    ("mount", "--move", dpath, hpath),
                    ("mount", "--make-rprivate", "/"),
                }
                return 0 if tuple(args) in valids else 1

            run_cmd.side_effect = mock_run_cmd
            mount.side_effect = utils.MountError("bind mount failed")

            with self.assertRaisesRegex(install_main.InstallError, "bind mount failed"):
                install_main.ensure_mountpoints_sonie(dpath, bpath, hpath)

    def test_install_boot_artifacts_dest_not_dir(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tpath = pathlib.Path(temp_dir)
            dest_file = tpath / "not_a_dir"
            dest_file.write_text("file")
            src_dir = tpath / "src"
            src_dir.mkdir()

            with self.assertRaisesRegex(install_main.InstallError, "not a directory"):
                install_main._install_boot_artifacts(dest_file, src_dir)

    def test_install_boot_artifacts_success(self):
        with (
            tempfile.TemporaryDirectory() as dest_dir,
            tempfile.TemporaryDirectory() as src_dir,
        ):
            dest = pathlib.Path(dest_dir)
            src = pathlib.Path(src_dir)

            linux_file = src / "vmlinuz-6.1.0"
            initrd_file = src / "initrd.img-6.1.0"
            linux_file.write_text("kernel_image")
            initrd_file.write_text("initrd_image")

            linux_dst, initrd_dst = install_main._install_boot_artifacts(dest, src)

            self.assertEqual(linux_dst, dest / "vmlinuz-6.1.0")
            self.assertEqual(initrd_dst, dest / "initrd.img-6.1.0")
            self.assertEqual((dest / "vmlinuz-6.1.0").read_text(), "kernel_image")
            self.assertEqual((dest / "initrd.img-6.1.0").read_text(), "initrd_image")

    def test_install_boot_artifacts_missing_linux(self):
        with (
            tempfile.TemporaryDirectory() as dest_dir,
            tempfile.TemporaryDirectory() as src_dir,
        ):
            dest = pathlib.Path(dest_dir)
            src = pathlib.Path(src_dir)
            (src / "initrd.img-6.1.0").write_text("initrd_image")

            with self.assertRaisesRegex(
                ValueError,
                re.escape("Expected one file to match vmlinuz-* but got []."),
            ):
                install_main._install_boot_artifacts(dest, src)

    def test_install_boot_artifacts_multiple_linux(self):
        with (
            tempfile.TemporaryDirectory() as dest_dir,
            tempfile.TemporaryDirectory() as src_dir,
        ):
            dest = pathlib.Path(dest_dir)
            src = pathlib.Path(src_dir)
            (src / "vmlinuz-1").write_text("k1")
            (src / "vmlinuz-2").write_text("k2")
            (src / "initrd.img").write_text("initrd")

            with self.assertRaisesRegex(
                ValueError, r"Expected one file to match vmlinuz-\*"
            ):
                install_main._install_boot_artifacts(dest, src)

    def test_install_boot_artifacts_missing_initrd(self):
        with (
            tempfile.TemporaryDirectory() as dest_dir,
            tempfile.TemporaryDirectory() as src_dir,
        ):
            dest = pathlib.Path(dest_dir)
            src = pathlib.Path(src_dir)
            (src / "vmlinuz-6.1.0").write_text("kernel_image")

            with self.assertRaisesRegex(
                ValueError,
                re.escape("Expected one file to match initrd.* but got []."),
            ):
                install_main._install_boot_artifacts(dest, src)

    def test_install_boot_artifacts_multiple_initrd(self):
        with (
            tempfile.TemporaryDirectory() as dest_dir,
            tempfile.TemporaryDirectory() as src_dir,
        ):
            dest = pathlib.Path(dest_dir)
            src = pathlib.Path(src_dir)
            (src / "vmlinuz-6.1.0").write_text("kernel_image")
            (src / "initrd.img-1").write_text("initrd1")
            (src / "initrd.img-2").write_text("initrd2")

            with self.assertRaisesRegex(
                ValueError, r"Expected one file to match initrd\.\*"
            ):
                install_main._install_boot_artifacts(dest, src)

    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    def test_main_unsupported_environment(self, mock_detect_env):
        mock_detect_env.return_value = utils.InstallEnvironment.ONIE
        dummy_args = argparse.Namespace(
            demo_dev=pathlib.Path("/dev/sda3"),
        )
        with self.assertRaisesRegex(SystemExit, "Unsupported install environment"):
            install_main.main(dummy_args)

    @mock.patch("sonic_sdboot_utils.install_main.bootloader_menu_config")
    @mock.patch("sonic_sdboot_utils.install_main._install_boot_artifacts")
    @mock.patch("sonic_sdboot_utils.install_main._get_new_id")
    @mock.patch("sonic_sdboot_utils.install_main.ensure_mountpoints_sonic")
    @mock.patch("sonic_sdboot_utils.utils.get_dev_uuid")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    def test_main_sonic_environment(
        self,
        mock_detect_env,
        mock_get_dev_uuid,
        mock_ensure_sonic,
        mock_get_new_id,
        mock_install_artifacts,
        mock_menu_config,
    ):
        mock_detect_env.return_value = utils.InstallEnvironment.SONIC
        mock_get_dev_uuid.return_value = "dummy-uuid-123"
        mock_get_new_id.return_value = ("sonic_a", 100)

        with tempfile.TemporaryDirectory() as temp_dir:
            tpath = pathlib.Path(temp_dir)
            host_dir = tpath / "host"
            boot_dir = tpath / "boot"
            demo_dir = tpath / "demo"

            host_boot = host_dir / "boot"
            artifacts_dir = host_boot / "SONIC" / "sonic_a"

            mock_install_artifacts.return_value = (
                artifacts_dir / "vmlinuz-1.0",
                artifacts_dir / "initrd-1.0",
            )

            args = argparse.Namespace(
                boot_dir=boot_dir,
                host_dir=host_dir,
                demo_dir=demo_dir,
                image_name="image-sonic",
                image_version="202311.0",
                loop_squash_file=pathlib.Path("image-sonic/fs.squashfs"),
                demo_dev=pathlib.Path("/dev/sda3"),
                extra_kernel_args="quiet splash",
                target_slot=None,
            )

            install_main.main(args)

            mock_ensure_sonic.assert_called_once_with(demo_dir, boot_dir, host_dir)
            mock_get_new_id.assert_called_once_with(host_boot / "loader/entries")
            mock_install_artifacts.assert_called_once_with(
                artifacts_dir, host_dir / "image-sonic" / "boot"
            )
            mock_menu_config.assert_called_once_with(
                linux=pathlib.Path("SONIC/sonic_a/vmlinuz-1.0"),
                version="202311.0",
                initrd=pathlib.Path("SONIC/sonic_a/initrd-1.0"),
                root_arg="UUID=dummy-uuid-123",
                fs_squashfs=pathlib.Path("image-sonic/fs.squashfs"),
                boot_path=host_boot,
                conf_id="sonic_a",
                sort_key=100,
                extra_kernel_args=["quiet", "splash"],
                image_name="image-sonic",
            )
            self.assertTrue(artifacts_dir.is_dir())

    @mock.patch("sonic_sdboot_utils.install_main.bootloader_menu_config")
    @mock.patch("sonic_sdboot_utils.install_main._install_boot_artifacts")
    @mock.patch("sonic_sdboot_utils.install_main._get_new_id")
    @mock.patch("sonic_sdboot_utils.install_main.ensure_mountpoints_sonie")
    @mock.patch("sonic_sdboot_utils.utils.get_dev_uuid")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    def test_main_sonie_environment_artifacts_dir_already_exists(
        self,
        mock_detect_env,
        mock_get_dev_uuid,
        mock_ensure_sonie,
        mock_get_new_id,
        mock_install_artifacts,
        mock_menu_config,
    ):
        mock_detect_env.return_value = utils.InstallEnvironment.SONIE
        mock_get_dev_uuid.return_value = "dummy-uuid-456"
        mock_get_new_id.return_value = ("sonic_b", 200)

        with tempfile.TemporaryDirectory() as temp_dir:
            tpath = pathlib.Path(temp_dir)
            host_dir = tpath / "host"
            boot_dir = tpath / "boot"
            demo_dir = tpath / "demo"

            host_boot = host_dir / "boot"
            artifacts_dir = host_boot / "SONIC" / "sonic_b"
            artifacts_dir.mkdir(parents=True)
            stale_file = artifacts_dir / "stale.txt"
            stale_file.write_text("old")

            mock_install_artifacts.return_value = (
                artifacts_dir / "vmlinuz-2.0",
                artifacts_dir / "initrd-2.0",
            )

            args = argparse.Namespace(
                boot_dir=boot_dir,
                host_dir=host_dir,
                demo_dir=demo_dir,
                image_name="image-sonie",
                image_version="202311.1",
                loop_squash_file=pathlib.Path("image-sonie/fs.squashfs"),
                demo_dev=pathlib.Path("/dev/sda4"),
                extra_kernel_args="",
                target_slot=None,
            )

            install_main.main(args)

            mock_ensure_sonie.assert_called_once_with(demo_dir, boot_dir, host_dir)
            self.assertFalse(stale_file.exists())
            self.assertTrue(artifacts_dir.is_dir())
            mock_menu_config.assert_called_once_with(
                linux=pathlib.Path("SONIC/sonic_b/vmlinuz-2.0"),
                version="202311.1",
                initrd=pathlib.Path("SONIC/sonic_b/initrd-2.0"),
                root_arg="UUID=dummy-uuid-456",
                fs_squashfs=pathlib.Path("image-sonie/fs.squashfs"),
                boot_path=host_boot,
                conf_id="sonic_b",
                sort_key=200,
                extra_kernel_args=[],
                image_name="image-sonie",
            )

    @mock.patch("sonic_sdboot_utils.install_main.bootloader_menu_config")
    @mock.patch("sonic_sdboot_utils.install_main._install_boot_artifacts")
    @mock.patch("sonic_sdboot_utils.install_main._get_sort_key_for_slot")
    @mock.patch("sonic_sdboot_utils.install_main._get_new_id")
    @mock.patch("sonic_sdboot_utils.install_main.ensure_mountpoints_sonie")
    @mock.patch("sonic_sdboot_utils.utils.get_dev_uuid")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    def test_main_with_target_slot_a(
        self,
        mock_detect_env,
        mock_get_dev_uuid,
        mock_ensure_sonie,
        mock_get_new_id,
        mock_get_sort_key,
        mock_install_artifacts,
        mock_menu_config,
    ):
        mock_detect_env.return_value = utils.InstallEnvironment.SONIE
        mock_get_dev_uuid.return_value = "dummy-uuid-789"
        mock_get_sort_key.return_value = 300

        with tempfile.TemporaryDirectory() as temp_dir:
            tpath = pathlib.Path(temp_dir)
            host_dir = tpath / "host"
            boot_dir = tpath / "boot"
            demo_dir = tpath / "demo"

            host_boot = host_dir / "boot"
            artifacts_dir = host_boot / "SONIC" / "sonic_a"

            mock_install_artifacts.return_value = (
                artifacts_dir / "vmlinuz-2.0",
                artifacts_dir / "initrd-2.0",
            )

            args = argparse.Namespace(
                boot_dir=boot_dir,
                host_dir=host_dir,
                demo_dir=demo_dir,
                image_name="image-A",
                image_version="202311.1",
                loop_squash_file=pathlib.Path("image-A/fs.squashfs"),
                demo_dev=pathlib.Path("/dev/sda3"),
                extra_kernel_args="",
                target_slot="A",
            )

            install_main.main(args)

            mock_get_new_id.assert_not_called()
            mock_get_sort_key.assert_called_once_with(
                "sonic_a", host_boot / "loader/entries"
            )
            mock_menu_config.assert_called_once_with(
                linux=pathlib.Path("SONIC/sonic_a/vmlinuz-2.0"),
                version="202311.1",
                initrd=pathlib.Path("SONIC/sonic_a/initrd-2.0"),
                root_arg="UUID=dummy-uuid-789",
                fs_squashfs=pathlib.Path("image-A/fs.squashfs"),
                boot_path=host_boot,
                conf_id="sonic_a",
                sort_key=300,
                extra_kernel_args=[],
                image_name="image-A",
            )

    @mock.patch("sonic_sdboot_utils.install_main.bootloader_menu_config")
    @mock.patch("sonic_sdboot_utils.install_main._install_boot_artifacts")
    @mock.patch("sonic_sdboot_utils.install_main._get_sort_key_for_slot")
    @mock.patch("sonic_sdboot_utils.install_main._get_new_id")
    @mock.patch("sonic_sdboot_utils.install_main.ensure_mountpoints_sonie")
    @mock.patch("sonic_sdboot_utils.utils.get_dev_uuid")
    @mock.patch("sonic_sdboot_utils.utils.detect_install_environment")
    def test_main_with_target_slot_b(
        self,
        mock_detect_env,
        mock_get_dev_uuid,
        mock_ensure_sonie,
        mock_get_new_id,
        mock_get_sort_key,
        mock_install_artifacts,
        mock_menu_config,
    ):
        mock_detect_env.return_value = utils.InstallEnvironment.SONIE
        mock_get_dev_uuid.return_value = "dummy-uuid-789"
        mock_get_sort_key.return_value = 300

        with tempfile.TemporaryDirectory() as temp_dir:
            tpath = pathlib.Path(temp_dir)
            host_dir = tpath / "host"
            boot_dir = tpath / "boot"
            demo_dir = tpath / "demo"

            host_boot = host_dir / "boot"
            artifacts_dir = host_boot / "SONIC" / "sonic_b"

            mock_install_artifacts.return_value = (
                artifacts_dir / "vmlinuz-2.0",
                artifacts_dir / "initrd-2.0",
            )

            args = argparse.Namespace(
                boot_dir=boot_dir,
                host_dir=host_dir,
                demo_dir=demo_dir,
                image_name="image-B",
                image_version="202311.1",
                loop_squash_file=pathlib.Path("image-B/fs.squashfs"),
                demo_dev=pathlib.Path("/dev/sda4"),
                extra_kernel_args="",
                target_slot="B",
            )

            install_main.main(args)

            mock_get_new_id.assert_not_called()
            mock_get_sort_key.assert_called_once_with(
                "sonic_b", host_boot / "loader/entries"
            )
            mock_menu_config.assert_called_once_with(
                linux=pathlib.Path("SONIC/sonic_b/vmlinuz-2.0"),
                version="202311.1",
                initrd=pathlib.Path("SONIC/sonic_b/initrd-2.0"),
                root_arg="UUID=dummy-uuid-789",
                fs_squashfs=pathlib.Path("image-B/fs.squashfs"),
                boot_path=host_boot,
                conf_id="sonic_b",
                sort_key=300,
                extra_kernel_args=[],
                image_name="image-B",
            )


if __name__ == "__main__":
    unittest.main()
