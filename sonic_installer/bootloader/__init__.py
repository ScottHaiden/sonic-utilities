
from .bootloader import (
    Bootloader,
    UnsupportedBootloaderSetting,
)
from .bmc_uboot import BmcUbootBootloader
from .aboot import AbootBootloader
from .grub import GrubBootloader
from .uboot import UbootBootloader
from .sonie import SonieGrubBootloader
from .systemd_boot import SystemdBootBootloader
from .null import NullBootloader

# Probe BMC first so a stray /host/grub/grub.cfg can't preempt it; detect() is
# is_bmc(), which is False on non-BMC platforms, so this is safe elsewhere.
BOOTLOADERS = [
    BmcUbootBootloader,
    SonieGrubBootloader,
    AbootBootloader,
    GrubBootloader,
    UbootBootloader,
    SystemdBootBootloader,
]

def _instantiate_or_die(cls, *args, **kwargs) -> Bootloader:
    try:
        return cls(*args, **kwargs)
    except UnsupportedBootloaderSetting as x:
        raise SystemExit(f"{x}")

def get_bootloader(*args, **kwargs):
    """Detect the current bootloader and return an instance thereof.

    Passes all arguments along to the bootloader's constructor.
    """
    for bootloaderCls in BOOTLOADERS:
        if bootloaderCls.detect():
            return _instantiate_or_die(bootloaderCls, *args, **kwargs)
    return _instantiate_or_die(NullBootloader, *args, **kwargs)
