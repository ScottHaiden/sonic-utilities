from unittest.mock import Mock, patch
import pytest

# Import test module
import sonic_installer.bootloader.onie as onie
from sonic_installer.bootloader.bootloader import UnsupportedBootloaderSetting


@patch.multiple(onie.OnieInstallerBootloader, __abstractmethods__=set())
@patch("sonic_installer.bootloader.onie.re.search")
def test_get_current_image(re_search):
    # Constants
    image = f'{onie.IMAGE_DIR_PREFIX}expeliarmus-{onie.IMAGE_DIR_PREFIX}abcde'
    exp_image = f'{onie.IMAGE_PREFIX}expeliarmus-{onie.IMAGE_DIR_PREFIX}abcde'

    bootloader = onie.OnieInstallerBootloader(allow_duplicate_versions=False)

    # Test image dir conversion
    onie.re.search().group = Mock(return_value=image)
    assert bootloader.get_current_image() == exp_image

@patch.multiple(onie.OnieInstallerBootloader, __abstractmethods__=set())
def test_verify_image_sign():
    bootloader = onie.OnieInstallerBootloader(allow_duplicate_versions=False)
    is_supported = bootloader.is_secure_upgrade_image_verification_supported()
    assert not is_supported
    assert not bootloader.verify_image_sign('some_path.path')

@patch.multiple(onie.OnieInstallerBootloader, __abstractmethods__=set())
def test_allow_duplicate_versions_raises():
    with pytest.raises(UnsupportedBootloaderSetting):
        onie.OnieInstallerBootloader(allow_duplicate_versions=True)

@patch.multiple(onie.OnieInstallerBootloader, __abstractmethods__=set())
def test_allow_duplicate_versions_default():
    bootloader = onie.OnieInstallerBootloader(allow_duplicate_versions=None)
    assert not bootloader.can_install_twice()
