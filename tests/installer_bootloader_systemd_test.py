from contextlib import contextmanager
import pathlib
import subprocess
import tempfile
from unittest.mock import Mock, mock_open, patch

import pytest
from sonic_installer.bootloader import systemd_boot
from sonic_sdboot_utils import sdboot_config


def create_sdboot_config(version: str, image_dir: str, root_uuid: str = "1"):
    return sdboot_config.SdbootConfig(
        title="ignored title",
        version=version,
        sort_key=((1 << 64) - 1),
        linux=pathlib.Path("dev/null"),
        initrd=pathlib.Path("dev/null"),
        options=["rw", f"root=UUID={root_uuid}"],
        image_dir=pathlib.Path(image_dir),
    )


@contextmanager
def _subject(entries_dir=True, allow_duplicate_versions: bool | None = False):
    result = systemd_boot.SystemdBootBootloader(
        allow_duplicate_versions=allow_duplicate_versions
    )

    # mock hostinfo resolution
    result._hostinfo = {'UUID': '1', 'LABEL': 'ROOT_A'}

    path = Mock()
    path.is_dir.return_value = entries_dir
    result.BOOT_LOADER_ENTRIES = path
    yield result


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_one_entry(fc_mock):
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    expected = pathlib.Path("/host/image-A")
    with _subject() as bootloader:
        assert bootloader.get_image_path("cool-version") == expected
        assert bootloader.get_image_path("SONiC-OS-cool-version") == expected
        assert bootloader.get_image_path("cool-version") == expected
        assert not bootloader.get_image_path("lame-version")


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with _subject() as bootloader:
        assert bootloader.get_image_path("lame-version") == pathlib.Path(
            "/host/image-B"
        )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_does_not_exist(fc_mock):
    # Test that we don't even call find_configs if the boot loader entries dir
    # doesn't exist
    fc_mock.return_value = {}
    with _subject(entries_dir=False) as bootloader:
        assert not bootloader.get_image_path("lame-version")
    fc_mock.assert_not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries_with_prefix(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with _subject() as bootloader:
        assert bootloader.get_image_path("SONiC-OS-lame-version") == pathlib.Path(
            "/host/image-B"
        )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries_with_prefix_no_ble(fc_mock):
    fc_mock.return_value = {}
    with _subject(entries_dir=False) as bootloader:
        assert not bootloader.get_image_path("SONiC-OS-cool-version")
    fc_mock.assert_not_called()


@patch("pathlib.Path.is_mount", return_value=True)  # for /mnt/other_host
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_image_path_on_other_root(gcb_mock, fc_mock, _):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B", root_uuid="2"),
    }
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    with _subject(allow_duplicate_versions=True) as bootloader:
        image_B = pathlib.Path("/mnt/other_host/image-B")
        # default
        assert bootloader.get_image_path("SONiC-OS-lame-version") == image_B
        # with explicit @conf_id
        assert bootloader.get_image_path("SONiC-OS-lame-version@sonic_b") == image_B
        # with wrong @conf_id
        assert not bootloader.get_image_path("SONiC-OS-lame-version@sonic_a")


@patch("pathlib.Path.is_mount", return_value=True)  # for /mnt/other_host
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_image_path_on_other_root_same_version(gcb_mock, fc_mock, _):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("cool-version", "image-B", root_uuid="2"),
    }
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    with _subject(allow_duplicate_versions=True) as bootloader:
        image_B = pathlib.Path("/mnt/other_host/image-B")
        assert bootloader.get_image_path("SONiC-OS-cool-version") == image_B
        assert bootloader.get_image_path("SONiC-OS-cool-version@sonic_b") == image_B
        assert bootloader.get_image_path("SONiC-OS-cool-version@sonic_a") == (
            pathlib.Path("/host/image-A")
        )


@pytest.mark.parametrize(
    "target_slot,expected_path",
    [
        ("A", pathlib.Path("/host/image-A")),
        ("B", pathlib.Path("/mnt/other_host/image-B")),
    ],
)
@patch("pathlib.Path.is_mount", return_value=True)  # for /mnt/other_host
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None)
def test_get_image_path_same_version_with_target_slot(
    _gcb_mock, fc_mock, _, target_slot, expected_path
):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("cool-version", "image-B", root_uuid="2"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert (
            bootloader.get_image_path("SONiC-OS-cool-version", target_slot=target_slot)
            == expected_path
        )


@patch("sonic_installer.bootloader.systemd_boot.run_command")
def test_install_image_no_target_slot(run_cmd_mock):
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    bootloader.install_image("/tmp/sonic.bin")
    assert run_cmd_mock.call_args[0][0] == ["bash", "/tmp/sonic.bin"]
    assert "TARGET_SLOT" not in run_cmd_mock.call_args[1]["env"]


@pytest.mark.parametrize("target_slot", ["A", "B"])
@patch("sonic_installer.bootloader.systemd_boot.run_command")
def test_install_image_with_target_slot(run_cmd_mock, target_slot):
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    bootloader.install_image("/tmp/sonic.bin", target_slot=target_slot)
    assert run_cmd_mock.call_args[0][0] == ["bash", "/tmp/sonic.bin"]
    assert run_cmd_mock.call_args[1]["env"]["TARGET_SLOT"] == target_slot


def test_can_install_twice():
    assert systemd_boot.SystemdBootBootloader(
        allow_duplicate_versions=False
    ).can_install_twice() is False
    assert systemd_boot.SystemdBootBootloader(
        allow_duplicate_versions=True
    ).can_install_twice() is True
    assert systemd_boot.SystemdBootBootloader(
        allow_duplicate_versions=None
    ).can_install_twice() is True


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_installed_images(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with _subject() as bootloader:
        assert bootloader.get_installed_images() == [
                "SONiC-OS-cool-version",
                "SONiC-OS-lame-version",
        ]


@pytest.mark.parametrize("allow_duplicate_versions", [True, None])
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_installed_images_allow_duplicate_versions(
    fc_mock, allow_duplicate_versions
):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("cool-version", "image-B"),
    }
    with _subject(allow_duplicate_versions=allow_duplicate_versions) as bootloader:
        assert bootloader.get_installed_images() == [
                "SONiC-OS-cool-version@sonic_a",
                "SONiC-OS-cool-version@sonic_b",
        ]


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_installed_images_no_ble(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(entries_dir=False) as bootloader:
        assert bootloader.get_installed_images() == []
    fc_mock.assert_not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_current_image(gcb_mock, fc_mock):
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    with _subject() as bootloader:
        assert bootloader.get_current_image() == "SONiC-OS-cool-version"


@pytest.mark.parametrize("allow_duplicate_versions", [True, None])
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_current_image_allow_duplicate_versions(
    gcb_mock, fc_mock, allow_duplicate_versions
):
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    with _subject(allow_duplicate_versions=allow_duplicate_versions) as bootloader:
        assert bootloader.get_current_image() == "SONiC-OS-cool-version@sonic_a"


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_current_image_no_ble(gcb_mock, fc_mock):
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    with _subject(entries_dir=False) as bootloader:
        assert bootloader.get_current_image() is None
    fc_mock.assert_not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_allow_duplicate_versions(oneshot_mock, fc_mock):
    oneshot_mock.return_value = sdboot_config.SdbootEntry("sonic_b", None)
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("cool-version", "image-B"),
    }
    with _subject(allow_duplicate_versions=False) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version"
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version@sonic_b"
    with _subject(allow_duplicate_versions=None) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version@sonic_b"


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_no_ble(oneshot_mock, fc_mock):
    with _subject(entries_dir=False) as bootloader:
        assert bootloader.get_next_image() is None
    oneshot_mock.assert_not_called()
    fc_mock.assert_not_called()


@pytest.mark.parametrize("non_sonic_id", ["sonie", "00-golden-sonie", "onie"])
@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_oneshot_non_sonic_returns_none(
    oneshot_mock, fc_mock, flagfile_mock, non_sonic_id
):
    oneshot_mock.return_value = sdboot_config.SdbootEntry(non_sonic_id, (1, 0))
    flagfile_mock.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() is None
    flagfile_mock.assert_not_called()


@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_stale_oneshot_falls_through_to_flagfile(
    oneshot_mock, fc_mock, flagfile_mock
):
    oneshot_mock.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))
    flagfile_mock.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version@sonic_a"


@patch("sonic_sdboot_utils.boot_control_main.get_next_boot", return_value=None)
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_stale_oneshot_falls_through_to_default(
    oneshot_mock, fc_mock, _flagfile_mock
):
    oneshot_mock.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version@sonic_a"


@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot", return_value=None)
def test_get_next_image_flagfile_valid(
    _oneshot_mock, fc_mock, flagfile_mock
):
    flagfile_mock.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
        "sonic_b+1-0.conf": create_sdboot_config("lame-version", "image-B"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-lame-version@sonic_b"


@pytest.mark.parametrize("non_sonic_id", ["sonie", "00-golden-sonie", "onie"])
@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot", return_value=None)
def test_get_next_image_flagfile_non_sonic_returns_none(
    _oneshot_mock, fc_mock, flagfile_mock, non_sonic_id
):
    flagfile_mock.return_value = sdboot_config.SdbootEntry(non_sonic_id, (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() is None


@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot", return_value=None)
def test_get_next_image_stale_flagfile_falls_through_to_default(
    _oneshot_mock, fc_mock, flagfile_mock
):
    flagfile_mock.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() == "SONiC-OS-cool-version@sonic_a"


@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
@patch("sonic_sdboot_utils.boot_control_main.get_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_get_next_image_no_sonic_entries_returns_none(
    oneshot_mock, fc_mock, flagfile_mock, cur_boot_mock
):
    oneshot_mock.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))
    flagfile_mock.return_value = sdboot_config.SdbootEntry("sonic_b", (1, 0))
    cur_boot_mock.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))
    fc_mock.return_value = {
        "sonie+1-0.conf": sdboot_config.SdbootConfig(
            title="SONIE",
            version="1.0",
            sort_key=0,
            linux=pathlib.Path("sonie.efi"),
        ),
    }
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.get_next_image() is None


@patch("pathlib.Path.is_dir", return_value=True)
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_config_by_image(fc_mock, _path_is_dir_mock):
    expected = create_sdboot_config("cool-version", "image-A")
    fc_mock.return_value = {"sonic_a": expected}
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
    # Test with prefix
    entry, actual = bootloader._config_by_image("SONiC-OS-cool-version")
    assert entry.identifier == "sonic_a" and actual == expected
    # Test without prefix
    entry, actual = bootloader._config_by_image("cool-version")
    assert entry.identifier == "sonic_a" and actual == expected


@patch("pathlib.Path.is_dir", return_value=True)
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_config_by_image_duplicate_versions(fc_mock, _path_is_dir_mock):
    conf_a = create_sdboot_config("cool-version", "image-A")
    conf_b = create_sdboot_config("cool-version", "image-B")
    fc_mock.return_value = {"sonic_a": conf_a, "sonic_b": conf_b}
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)

    entry, actual = bootloader._config_by_image("SONiC-OS-cool-version@sonic_a")
    assert entry.identifier == "sonic_a" and actual == conf_a

    entry, actual = bootloader._config_by_image("SONiC-OS-cool-version@sonic_b")
    assert entry.identifier == "sonic_b" and actual == conf_b

    with pytest.raises(systemd_boot.NotUnique):
        bootloader._config_by_image("SONiC-OS-cool-version")


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_set_default_image(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.set_default_image("SONiC-OS-cool-version") is True
        assert bootloader.set_default_image("SONiC-OS-nonexistent") is False
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.set_default_image("SONiC-OS-cool-version") is False


@patch("sonic_sdboot_utils.boot_control_main.set_next_boot")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_set_next_image(fc_mock, snb_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.set_next_image("SONiC-OS-cool-version") is True
        snb_mock.assert_called_once()
        assert bootloader.set_next_image("SONiC-OS-nonexistent") is False
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.set_next_image("SONiC-OS-cool-version") is False


@patch("sonic_installer.bootloader.systemd_boot.subprocess.run")
def test_devinfo_success(run_mock):
    path = Mock(spec=pathlib.Path)
    path.__str__ = Mock(return_value="/host")
    path.is_mount.return_value = True
    run_mock.return_value = subprocess.CompletedProcess(
        args="",
        returncode=0,
        stdout="DEVNAME=/dev/sda3\nLABEL=ROOT_A\nUUID=1234-5678\n",
    )

    result = systemd_boot._devinfo(path)

    assert result == {
        "DEVNAME": "/dev/sda3",
        "LABEL": "ROOT_A",
        "UUID": "1234-5678",
    }
    run_mock.assert_called_once_with(
        "blkid -o export $(findmnt -f --noheadings -o SOURCE /host || echo /host)",
        shell=True,
        capture_output=True,
        text=True,
    )


@patch("sonic_installer.bootloader.systemd_boot.subprocess.run")
def test_devinfo_not_mounted(run_mock):
    path = Mock(spec=pathlib.Path)
    path.__str__ = Mock(return_value="/host")
    path.is_mount.return_value = False

    with pytest.raises(
        RuntimeError, match="Cannot obtain host info for /host: not mounted."
    ):
        systemd_boot._devinfo(path)

    run_mock.assert_not_called()


@patch("sonic_installer.bootloader.systemd_boot.subprocess.run")
def test_devinfo_blkid_error(run_mock):
    path = Mock(spec=pathlib.Path)
    path.__str__ = Mock(return_value="/host")
    path.is_mount.return_value = True
    run_mock.return_value = subprocess.CompletedProcess(
        args="", returncode=2, stdout=""
    )

    with pytest.raises(
        RuntimeError, match="Cannot obtain host info for /host: error 2."
    ):
        systemd_boot._devinfo(path)


@patch("sonic_installer.bootloader.systemd_boot._devinfo")
@patch("sonic_installer.bootloader.systemd_boot.mount_L")
@patch("pathlib.Path.is_mount", return_value=True)
def test_hostinfo_in_sonic(_is_mount_mock, mount_mock, devinfo_mock):
    expected = {"UUID": "1", "LABEL": "ROOT_A"}
    devinfo_mock.return_value = expected
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
    bootloader.get_current_image = Mock(return_value="SONiC-OS-cool-version")

    assert bootloader._hostinfo == expected
    assert bootloader._hostinfo == expected  # cached_property
    mount_mock.assert_not_called()
    devinfo_mock.assert_called_once_with(pathlib.Path("/host"))


@patch("sonic_installer.bootloader.systemd_boot._devinfo")
@patch("sonic_installer.bootloader.systemd_boot.mount_L")
@patch("pathlib.Path.is_mount", return_value=False)
def test_hostinfo_in_sonic_not_mounted(
    _is_mount_mock, mount_mock, devinfo_mock
):
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
    bootloader.get_current_image = Mock(return_value="SONiC-OS-cool-version")

    _ = bootloader._hostinfo
    mount_mock.assert_not_called()
    devinfo_mock.assert_called_once_with(pathlib.Path("/host"))


@patch("sonic_installer.bootloader.systemd_boot._devinfo")
@patch("sonic_installer.bootloader.systemd_boot.mount_L")
@patch("pathlib.Path.is_mount", return_value=True)
def test_hostinfo_in_sonie_already_mounted(
    _is_mount_mock, mount_mock, devinfo_mock
):
    expected = {"UUID": "1", "LABEL": "ROOT_A"}
    devinfo_mock.return_value = expected
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
    bootloader.get_current_image = Mock(return_value=None)

    assert bootloader._hostinfo == expected
    mount_mock.assert_not_called()
    devinfo_mock.assert_called_once_with(pathlib.Path("/host"))


@patch("sonic_installer.bootloader.systemd_boot._devinfo")
@patch("sonic_installer.bootloader.systemd_boot.mount_L")
@patch("pathlib.Path.is_mount", return_value=False)
def test_hostinfo_in_sonie_mounts_root_a(
    _is_mount_mock, mount_mock, devinfo_mock
):
    expected = {"UUID": "1", "LABEL": "ROOT_A"}
    devinfo_mock.return_value = expected
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=False)
    bootloader.get_current_image = Mock(return_value=None)

    assert bootloader._hostinfo == expected
    mount_mock.assert_called_once_with("ROOT_A", "/host")
    devinfo_mock.assert_called_once_with(pathlib.Path("/host"))


def test_get_binary_image_version_not_a_file():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=False):
        assert bootloader.get_binary_image_version("dummy_path.bin") is None


def test_get_binary_image_version_success():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=True):
        with patch(
            "builtins.open",
            mock_open(read_data=b'#!/bin/sh\nimage_version="202311"\n\xff\xfe\n'),
        ):
            assert (
                bootloader.get_binary_image_version("dummy_path.bin")
                == "SONiC-OS-202311"
            )


def test_get_binary_image_version_decode_error():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=True):
        with patch("builtins.open", mock_open(read_data=b'image_version="\xff"\n')):
            assert bootloader.get_binary_image_version("dummy_path.bin") is None


def test_get_binary_image_version_decode_error_then_valid():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=True):
        with patch(
            "builtins.open",
            mock_open(read_data=b'image_version="\xff"\nimage_version="202311"\n'),
        ):
            assert (
                bootloader.get_binary_image_version("dummy_path.bin")
                == "SONiC-OS-202311"
            )


def test_binary_image_supports_slotwise_install_true():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=True):
        with patch(
            "builtins.open",
            mock_open(
                read_data=b'#!/bin/sh\nimage_version="202311"\nslotwise_install=supported\n\xff\n'
            ),
        ):
            assert (
                bootloader.binary_image_supports_slotwise_install("dummy_path.bin")
                is True
            )


def test_binary_image_supports_slotwise_install_false():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=True):
        with patch(
            "builtins.open",
            mock_open(read_data=b'#!/bin/sh\nimage_version="202311"\n\xff\n'),
        ):
            assert (
                bootloader.binary_image_supports_slotwise_install("dummy_path.bin")
                is False
            )


def test_binary_image_supports_slotwise_install_not_a_file():
    bootloader = systemd_boot.SystemdBootBootloader(allow_duplicate_versions=True)
    with patch("sonic_installer.bootloader.systemd_boot.path.isfile", return_value=False):
        assert (
            bootloader.binary_image_supports_slotwise_install("dummy_path.bin")
            is False
        )


@pytest.mark.parametrize("path_exists", [True, False])
@patch("sonic_installer.bootloader.systemd_boot.path.exists")
@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot")
def test_verify_next_image_checks_image_path(
    oneshot_mock, fc_mock, exists_mock, path_exists
):
    oneshot_mock.return_value = sdboot_config.SdbootEntry("sonic_a", (1, 0))
    fc_mock.return_value = {
        "sonic_a+1-0.conf": create_sdboot_config("cool-version", "image-A"),
    }
    exists_mock.return_value = path_exists
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.verify_next_image() is path_exists
    exists_mock.assert_called_once_with(pathlib.Path("/host/image-A"))


@patch("sonic_installer.bootloader.systemd_boot.path.exists")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot", return_value=None)
@patch("sonic_sdboot_utils.boot_control_main.get_next_boot", return_value=None)
@patch("sonic_sdboot_utils.sdboot_config.find_configs", return_value={})
@patch("sonic_sdboot_utils.sdboot_config.get_oneshot", return_value=None)
def test_verify_next_image_none_returns_true(
    _oneshot_mock, _fc_mock, _flagfile_mock, _cur_boot_mock, exists_mock
):
    with _subject(allow_duplicate_versions=True) as bootloader:
        assert bootloader.verify_next_image() is True
    exists_mock.assert_not_called()


@patch("sonic_installer.bootloader.systemd_boot.path.exists")
def test_verify_next_image_none_image_path_returns_false(exists_mock):
    with _subject(allow_duplicate_versions=True) as bootloader:
        bootloader.get_next_image = Mock(return_value="SONiC-OS-cool-version@sonic_a")
        bootloader.get_image_path = Mock(return_value=None)
        assert bootloader.verify_next_image() is False
    exists_mock.assert_not_called()


