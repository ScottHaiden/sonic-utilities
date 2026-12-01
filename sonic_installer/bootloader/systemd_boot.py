"""Implementation of SystemdBoot class"""

from contextlib import contextmanager
from collections.abc import Iterable
from functools import cached_property
import logging
from os import path
import os
import pathlib
import re
import subprocess
import tarfile
import yaml
import shutil

logger = logging.getLogger(__name__)

from sonic_sdboot_utils import sdboot_config
from sonic_sdboot_utils import boot_control_main

from .bootloader import Bootloader
from ..common import (
    HOST_PATH,
    OTHER_HOST_PATH,
    IMAGE_DIR_PREFIX,
    IMAGE_PREFIX,
    ROOTFS_NAME,
    run_command,
)

_SONICS = {"sonic_a", "sonic_b"}


class NotUnique(Exception):
    pass


class SystemdBootBootloader(Bootloader):

    NAME = None
    DEFAULT_IMAGE_PATH = "/tmp/sonic-image.bin"
    BOOT_LOADER_ENTRIES = pathlib.Path("/boot/loader/entries")

    def __init__(self, *, allow_duplicate_versions: bool | None = None):
        super().__init__(allow_duplicate_versions=allow_duplicate_versions)

        self._allow_duplicate_versions = (
            allow_duplicate_versions
            if allow_duplicate_versions is not None
            else True
        )

    def can_install_twice(self) -> bool:
        return self._allow_duplicate_versions

    def _entries(
        self
    ) -> Iterable[tuple[sdboot_config.SdbootEntry, sdboot_config.SdbootConfig]]:
        if not self.BOOT_LOADER_ENTRIES.is_dir():
            return

        confs = sdboot_config.find_configs(self.BOOT_LOADER_ENTRIES)
        for fname, conf in confs.items():
            entry = sdboot_config.SdbootEntry.from_filename(fname)
            yield entry, conf

    # TODO do we really need both _entires and _sonic_entries?
    # (consider using _sonic_entries everywhere)
    def _sonic_entries(self):
        return (ec for ec in self._entries() if ec[0].identifier in _SONICS)

    def _make_image_name(self, version, conf_id) -> str:
        result = f"{IMAGE_PREFIX}{version}"
        if self.can_install_twice():
            result = f"{result}@{conf_id}"
        return result

    @staticmethod
    def _parse_image_name(image_str: str) -> tuple[str, str]:
        if image_str.startswith(IMAGE_PREFIX):
            image_str = image_str[len(IMAGE_PREFIX):]
        vc = image_str.rsplit('@', 1) + [""]
        return (vc[0], vc[1])

    def _config_by_image(
        self, image: str
    ) -> tuple[sdboot_config.SdbootEntry | None, sdboot_config.SdbootConfig | None]:
        version, conf_id = self._parse_image_name(image)

        found = []
        for entry, conf in self._sonic_entries():
            if conf.version == version:
                if not conf_id:
                    found.append((entry, conf))
                elif entry.identifier == conf_id:
                    return entry, conf

        if not found:
            return None, None

        if len(found) > 1:
            example = found[0][0].identifier
            raise NotUnique(
                f"Ambiguous image name. Plase, specifiy site (e.g. ...@{example})"
            )
        return found[0]

    def _image_from_conf_id(self, conf_id: str) -> str | None:
        """Given a 'conf_id' (eg, sonic_a from sonic_a.conf), find the image str.

    Image str consists of the IMAGE_PREFIX and the version from the associated
    config.
    """
        for entry, conf in self._sonic_entries():
            if entry.identifier == conf_id:
                return self._make_image_name(conf.version, entry.identifier)
        return None

    def _current_boot(self) -> sdboot_config.SdbootEntry | None:
        # If BOOT_LOADER_ENTRIES dir doesn't exist, then we must be in SONIE (or the
        # system is messed up). In either case, there's no meaningful 'current'
        # image.
        if not self.BOOT_LOADER_ENTRIES.is_dir():
            return None

        return sdboot_config.get_cur_boot()

    def get_current_image(self):
        """Returns name of the current image"""
        if not (cur_boot := self._current_boot()):
            return None

        return self._image_from_conf_id(cur_boot.identifier)

    def get_next_image(self):
        """returns name of the next image"""
        if not self.BOOT_LOADER_ENTRIES.is_dir():
            return None

        # Look at the efivar first.
        if (efivar := sdboot_config.get_oneshot()) is not None:
            if efivar.identifier not in _SONICS:
                return None
            if (image := self._image_from_conf_id(efivar.identifier)) is not None:
                return image

        # Next check if there's a next-boot set.
        if (flagfile := boot_control_main.get_next_boot()) is not None:
            if flagfile.identifier not in _SONICS:
                return None
            if (image := self._image_from_conf_id(flagfile.identifier)) is not None:
                return image

        # If those both failed, try returning the default from sort-keys.
        default = boot_control_main.find_default_sonic(self.BOOT_LOADER_ENTRIES)
        if default is not None:
            return self._image_from_conf_id(default.identifier)

        return self.get_current_image()

    def find_image(self, version_prefixed: str, /) -> str:
        """Find image (str) matching a prefixed version."""
        for img in self.get_installed_images():
            if img.startswith(version_prefixed):
                return img
        return ""

    def get_installed_images(self) -> list[str]:
        """Returns list of installed images."""
        return [
            self._make_image_name(conf.version, entry.identifier)
            for entry, conf in self._sonic_entries()
        ]

    def set_default_image(self, image) -> bool:
        """set default image to boot from"""

        entry, conf = self._config_by_image(image)
        if not (entry and conf): # not installed
            return False

        other_keys = (
            c.sort_key for e, c in self._sonic_entries()
            if e.identifier != entry.identifier
        )

        conf.sort_key = min(other_keys, default=1 << 64) - 1

        new_conf_entry = sdboot_config.SdbootEntry(entry.identifier, (1, 0))

        temp = self.BOOT_LOADER_ENTRIES / f"{new_conf_entry.to_stem()}.temp"
        live = self.BOOT_LOADER_ENTRIES / f"{new_conf_entry.to_stem()}.conf"

        conf.write_file(temp)
        temp.rename(live)
        return True

    def set_next_image(self, image: str) -> bool:
        """set next image to boot from"""
        parsed_entry, _ = self._config_by_image(image)
        if not parsed_entry:
            return False
        boot_control_main.set_next_boot(parsed_entry, True)
        return True

    def install_image(self, image_path, target_slot: str | None = None):
        """install new image"""
        env = os.environ.copy()
        if target_slot is not None:
            env["TARGET_SLOT"] = target_slot
        run_command(["bash", image_path], env=env)

    def remove_image(self, image):
        """remove existing image"""
        parsed_entry, parsed_config = self._config_by_image(image)
        if not (parsed_entry and parsed_config):
            return

        config_path = self.BOOT_LOADER_ENTRIES / f"{parsed_entry.to_stem()}.conf"
        print(f"Removing boot loader config {config_path}...")
        config_path.unlink()

        image_path = self._hostpath(parsed_config) / parsed_config.image_dir
        if image_path.is_dir():
            print(f"Removing image directory from filesystem ({image_path})...")
            shutil.rmtree(image_path)
        else:
            print(f"Not removing image directory {image_path}: It doesn't exist.")

    def _get_binary_re_matches(
        self,
        image_path: str,
        pattern: re.Pattern,
    ) -> Iterable[re.Match]:
        if not path.isfile(image_path):
            return
        with open(image_path, "rb") as f:
            for line in f:
                if match := pattern.fullmatch(line.rstrip(b"\r\n")):
                    yield match

    def get_binary_image_version(self, image_path):
        """Returns the version of the binary image."""
        if not path.isfile(image_path):
            return None

        version_re = re.compile(b'^image_version="(.*)"$')
        for match in self._get_binary_re_matches(image_path, version_re):
            try:
                version = match.group(1).rstrip().decode("utf-8")
            except (UnicodeDecodeError, TypeError):
                # Ignore errors since the image contains binary data.
                continue
            return f"{IMAGE_PREFIX}{version}"

        return None

    def binary_image_supports_slotwise_install(self, image_path) -> bool:
        """Check if the installer claims it supports slotwise install."""
        supported_re = re.compile(b"^slotwise_install=supported$")
        # If we find any matches of this regex in the file, it is supported.
        return any(self._get_binary_re_matches(image_path, supported_re))

    def verify_image_platform(self, image_path):
        """Verify image is of the same platform as the running platform"""
        return True

    def verify_secureboot_image(self, image_path):
        """verify that the image is secure running image"""
        # TODO(b/483382803): For now, return true. We're not using secure-boot yet,
        # so it's "verified" to the extent that anything is fine. Without this,
        # install will fail.
        return True

    def set_fips(self, image, enable):
        """set fips"""
        raise NotImplementedError

    def get_fips(self, image):
        """returns true if fips set"""
        raise NotImplementedError

    def verify_next_image(self):
        """verify the next image for reboot"""
        image = self.get_next_image()
        if image is None:
            return True
        image_path = self.get_image_path(image)
        return image_path is not None and path.exists(image_path)

    def supports_package_migration(self, image):
        """tells if the image supports package migration"""
        return False

    def verify_image_sign(self, image_path):
        """verify image signature is valid"""
        return True

    def is_secure_upgrade_image_verification_supported(self):
        return False

    @classmethod
    def detect(cls):
        """returns True if the bootloader is in use"""
        return path.isfile("/efi/EFI/systemd/systemd-bootx64.efi")

    def _hostpath(self, conf: sdboot_config.SdbootConfig) -> pathlib.Path:
        """Find hostpath for the given config."""
        # Compare conf root=UUID= with current host UUID:
        # HOST_PATH if they match, OTHER_HOST_PATH if they don't.

        uuid = self._hostinfo['UUID']
        if conf.option_getkey("root") == f"UUID={uuid}":
            return pathlib.Path(HOST_PATH)

        other_host = pathlib.Path(OTHER_HOST_PATH)
        # It's also possible that a leftover conf points to a wiped or non-existent
        # partition. Still, we let the caller deal with the bad path.

        if not other_host.is_mount():
            current_label = (
                self._hostinfo.get("LABEL") or self._hostinfo.get("PARTLABEL")
            )
            other_label = "ROOT_B" if current_label == "ROOT_A" else "ROOT_A"
            # Best effort to have the other host mounted
            if mount_L(other_label, other_host, mkdir=True) != 0:
                print(f"Failed to mount {other_label} at {other_host}.")
        return other_host

    @cached_property
    def _hostinfo(self):
        """A _devinfo on the current /host."""
        in_sonie = not self.get_current_image()
        host = pathlib.Path(HOST_PATH)
        if in_sonie and not host.is_mount():
            # In SONiE, the /host may not be mounted but if it is,
            # it should've been mounted by the SONiC installer.
            # But then, in sonie, the installer always targets site A:
            mount_L("ROOT_A", HOST_PATH)
        # TODO Consider asserting that, in_sonie, hostinfo.label is ROOT_A
        return _devinfo(host)

    def _target_site(self, target_slot: str | None = None) -> str:
        """The site (A or B) for (de)installation, i.e. not the current one"""
        # if target slot is passed, look it up directly
        if (slot := {"A": "sonic_a", "B": "sonic_b"}.get(target_slot)) is not None:
            return slot
    
        # Otherwise try to figure it out from the current boot...
        if cur_boot := self._current_boot():
            return "sonic_b" if cur_boot.identifier == "sonic_a" else "sonic_a"

        # We're in SONiE and SONIE defaults to installing to site A
        return "sonic_a"

    def get_image_path(self, image, target_slot: str | None = None) -> pathlib.Path | None:
        """Returns the image path."""

        try:
            _, conf = self._config_by_image(image)
        except NotUnique:
            version, conf_id = self._parse_image_name(image)
            if not conf_id and self.can_install_twice():
                # If conf_id is not given, prefer the target site, as get_image_path
                # is apparently used to find the newly installed image
                target_site = self._target_site(target_slot)
                image = self._make_image_name(version, target_site)
                _, conf = self._config_by_image(image)

        if conf:
            return self._hostpath(conf) / conf.image_dir

    @contextmanager
    def get_rootfs_path(self, image_path):
        """returns the path to the squashfs"""
        yield path.join(image_path, ROOTFS_NAME)


def _devinfo(path: pathlib.Path) -> dict[str, str]:
    """Info on a device mounted at the given path.

  Returns:
    A dict of device attributes as reported by `blkid`
    (e.g. `{"LABEL": "EFI", "UUID": "123-...", ...}`).
  """
    def fail(msg):
        raise RuntimeError(f"Cannot obtain host info for {path}: {msg}.")

    if not path.is_mount():
        fail("not mounted")

    findmnt = f"findmnt -f --noheadings -o SOURCE {path} || echo {path}"
    # || echo {path} ensures the output is not empty; if it was blkid
    # would print info on all devices. If the path is bad, we'd rather
    # have it fail.
    cmd = f"blkid -o export $({findmnt})"
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if res.returncode != 0:
        fail(f"error {res.returncode}")
    result = {}
    for line in res.stdout.splitlines():
        k, v = line.split("=", 1)
        result[k] = v

    return result


def mount_L(label: str, path: str, mkdir: bool = False):
    cmd = f"mount -L {label} {path}"
    if mkdir:
        cmd = f"mkdir -p {path} && {cmd}"
    return subprocess.run(cmd, shell=True).returncode
