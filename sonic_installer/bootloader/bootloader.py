"""
Abstract Bootloader class
"""

import abc
from contextlib import contextmanager
from os import path
import yaml
import logging

logger = logging.getLogger(__name__)

from ..common import (
    HOST_PATH,
    IMAGE_DIR_PREFIX,
    IMAGE_PREFIX,
    ROOTFS_NAME,
)

class UnsupportedBootloaderSetting(Exception):
    """Raised when a requested feature is unsupported by a bootloader class."""
    pass

class Bootloader(abc.ABC):

    NAME = None
    DEFAULT_IMAGE_PATH = None

    @abc.abstractmethod
    def __init__(self, *, allow_duplicate_versions: bool | None = None):
        """A noop constructor that nevertheless enforces an API.

        By requiring that all bootloader classes implement this constructor and
        call super(), passing along their arguments, we can enforce that new
        arguments added to one instance of bootloader do not get forgotten in
        others.

        Args:
          allow_duplicate_versions: bool or None.
            If true, allow installing the same version of SONiC twice. If false,
            an attempt to install a version of sonic that is already installed
            will skip the install and instead simply set that version as the
            default. If None, use a default value for the flag depending on the
            current bootloader.

        Raises:
          UnsupportedBootloaderSetting.
            Raised if a setting is requested that is not supported by the
            bootloader class implementation.
        """
        pass

    def can_install_twice(self) -> bool:
        return False

    @abc.abstractmethod
    def get_current_image(self):
        """returns name of the current image"""
        raise NotImplementedError

    @abc.abstractmethod
    def get_next_image(self):
        """returns name of the next image"""
        raise NotImplementedError

    @abc.abstractmethod
    def get_installed_images(self):
        """returns list of installed images"""
        raise NotImplementedError

    @abc.abstractmethod
    def set_default_image(self, image: str) -> bool:
        """Sets default image to boot from. Returns True on success, False otherwise."""
        raise NotImplementedError

    @abc.abstractmethod
    def set_next_image(self, image: str) -> bool:
        """Sets next image to boot from. Returns True on success, False otherwise."""
        raise NotImplementedError

    @abc.abstractmethod
    def install_image(self, image_path, target_slot: str | None = None):
        """install new image"""
        raise NotImplementedError

    @abc.abstractmethod
    def remove_image(self, image):
        """remove existing image"""
        raise NotImplementedError

    @abc.abstractmethod
    def get_binary_image_version(self, image_path):
        """returns the version of the image"""
        raise NotImplementedError

    def binary_image_supports_slotwise_install(self, image_path) -> bool:
        """Returns whether slotwise install is supported for an image.

        By default, slotwise install is not supported."""
        return False

    @abc.abstractmethod
    def verify_image_platform(self, image_path):
        """Verify image is of the same platform as the running platform"""
        raise NotImplementedError

    @abc.abstractmethod
    def verify_secureboot_image(self, image_path):
        """verify that the image is secure running image"""
        raise NotImplementedError

    @abc.abstractmethod
    def set_fips(self, image, enable):
        """set fips"""
        raise NotImplementedError

    @abc.abstractmethod
    def get_fips(self, image):
        """returns true if fips set"""
        raise NotImplementedError

    def verify_next_image(self):
        """verify the next image for reboot"""
        image = self.get_next_image()
        image_path = self.get_image_path(image)
        return path.exists(image_path)

    def supports_package_migration(self, image):
        """tells if the image supports package migration"""
        return True

    @abc.abstractmethod
    def verify_image_sign(self, image_path):
        """verify image signature is valid"""
        raise NotImplementedError

    def enroll_image_secure_boot_keys(self, image_path):
        """enroll Secure Boot keys bundled in the image before signature verification"""
        return True

    def is_secure_upgrade_image_verification_supported(self):
        return False

    @classmethod
    def detect(cls):
        """returns True if the bootloader is in use"""
        return False

    @classmethod
    def get_image_path(cls, image, target_slot: str | None = None):
        """Returns the image path."""
        if target_slot is not None:
            raise UnsupportedBootloaderSetting(
                f"target_slot is not supported for {cls.NAME}"
            )
        # 1. Try to find the image by version in SONiC A/B slots
        slot_names = ["image-A", "image-B"]
        paths = [path.join(HOST_PATH, s) for s in slot_names]
        candidates = [p for p in paths if path.exists(p)]

        clean_version = image
        if clean_version.startswith(IMAGE_PREFIX):
            clean_version = clean_version.replace(IMAGE_PREFIX, "", 1)

        fallback_slot_path = None
        for cand in candidates:
            config_path = path.join(cand, "sonic-config")
            if path.isfile(config_path):
                try:
                    with open(config_path, "r") as f:
                        data = yaml.safe_load(f)
                        if data and data.get("build_version") == clean_version:
                            return cand
                except AttributeError:
                    logger.error(f"Failed to get build version from {config_path}")
                except (OSError, yaml.YAMLError):
                    pass

            # Track a slot with a valid SONiC ROOTFS as a potential fallback
            if not fallback_slot_path and path.isfile(path.join(cand, ROOTFS_NAME)):
                fallback_slot_path = cand

        # 2. If it's a direct version directory check, e.g. /host/image-A/SONiC-OS-20260311.0
        # NOTE: This provides backwards compatibility for the non A/B slot SONiC distributions.
        prefix = path.join(HOST_PATH, IMAGE_DIR_PREFIX)
        default_path = image.replace(IMAGE_PREFIX, prefix, 1)
        if path.exists(default_path) and path.isfile(path.join(default_path, ROOTFS_NAME)):
            return default_path

        # 3. Use the fallback slot if found during search
        if fallback_slot_path:
            return fallback_slot_path

        # 4. Fallback: If the version is not found, it might be an installation
        # onto the "other" slot based on current running environment.
        try:
            # Detect which slot we should be targeting based on current running slot in cmdline.
            # Running in A targets B, otherwise default to A.
            with open('/proc/cmdline', 'r') as f:
                cmdline = f.read()

            slot = 'B' if 'image-A' in cmdline else 'A'
            target = path.join(HOST_PATH, f'image-{slot}')

            if path.isdir(target):
                return target
        except OSError:
            pass

        return default_path

    @contextmanager
    def get_rootfs_path(self, image_path):
        """returns the path to the squashfs"""
        yield path.join(image_path, ROOTFS_NAME)
