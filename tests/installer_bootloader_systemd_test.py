import pathlib
import tempfile
from unittest.mock import patch

from sonic_installer.bootloader import systemd_boot
from sonic_sdboot_utils import sdboot_config


def create_sdboot_config(version: str, image_dir: str):
    return sdboot_config.SdbootConfig(
        title="ignored title",
        version=version,
        sort_key=((1 << 64) - 1),
        linux=pathlib.Path("dev/null"),
        initrd=pathlib.Path("dev/null"),
        options=["rw"],
        image_dir=pathlib.Path(image_dir),
    )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_one_entry(fc_mock):
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    bootloader = systemd_boot.SystemdBootBootloader()
    assert bootloader.get_image_path("cool-version") == pathlib.Path(
        "/host/image-A"
    )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_one_entry_with_prefix(fc_mock):
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    bootloader = systemd_boot.SystemdBootBootloader()
    assert bootloader.get_image_path("SONiC-OS-cool-version") == pathlib.Path(
        "/host/image-A"
    )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.get_image_path("lame-version") == pathlib.Path(
            "/host/image-B"
        )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries_no_ble(fc_mock):
    # Test that we don't even call find_configs if the boot loader entries dir
    # doesn't exist
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.get_image_path("lame-version") == pathlib.Path(
            "/host/image-A"
        )
    assert fc_mock.not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries_with_prefix(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.get_image_path("SONiC-OS-lame-version") == pathlib.Path(
            "/host/image-B"
        )


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_image_path_happy_path_two_entries_with_prefix_no_ble(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.get_image_path("SONiC-OS-lame-version") == pathlib.Path(
            "/host/image-A"
        )
    assert fc_mock.not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_installed_images(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.get_installed_images() == [
                "SONiC-OS-cool-version",
                "SONiC-OS-lame-version",
        ]


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_get_installed_images_no_ble(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.get_installed_images() == []
    assert fc_mock.not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_current_image(gcb_mock, fc_mock):
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.get_current_image() == "SONiC-OS-cool-version"


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
@patch("sonic_sdboot_utils.sdboot_config.get_cur_boot")
def test_get_current_image_no_ble(gcb_mock, fc_mock):
    gcb_mock.return_value = sdboot_config.SdbootEntry("sonic_a", None)
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.get_current_image() is None
    assert fc_mock.not_called()


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_conf_from_image(fc_mock):
    fc_mock.return_value = {"sonic_a": create_sdboot_config("cool-version", "image-A")}
    bootloader = systemd_boot.SystemdBootBootloader()
    # Test with prefix
    assert bootloader._conf_from_image("SONiC-OS-cool-version") == "sonic_a"
    # Test without prefix
    assert bootloader._conf_from_image("cool-version") == "sonic_a"


@patch("sonic_sdboot_utils.sdboot_config.find_configs")
def test_set_default_image(fc_mock):
    fc_mock.return_value = {
        "sonic_a": create_sdboot_config("cool-version", "image-A"),
        "sonic_b": create_sdboot_config("lame-version", "image-B"),
    }
    with tempfile.TemporaryDirectory() as td:
        bootloader = systemd_boot.SystemdBootBootloader()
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
        bootloader = systemd_boot.SystemdBootBootloader()
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td)
        assert bootloader.set_next_image("SONiC-OS-cool-version") is True
        snb_mock.assert_called_once()
        assert bootloader.set_next_image("SONiC-OS-nonexistent") is False
        bootloader.BOOT_LOADER_ENTRIES = pathlib.Path(td) / "nodir"
        assert bootloader.set_next_image("SONiC-OS-cool-version") is False


