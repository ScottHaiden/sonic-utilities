
from .bmc_uboot import BmcUbootBootloader
from .aboot import AbootBootloader
from .grub import GrubBootloader
from .uboot import UbootBootloader
from .sonie import SonieGrubBootloader
from .null import NullBootloader

# Probe BMC first so a stray /host/grub/grub.cfg can't preempt it; detect() is
# is_bmc(), which is False on non-BMC platforms, so this is safe elsewhere.
BOOTLOADERS = [
    BmcUbootBootloader,
    SonieGrubBootloader,
    AbootBootloader,
    GrubBootloader,
    UbootBootloader,
]

def get_bootloader():
    for bootloaderCls in BOOTLOADERS:
        if bootloaderCls.detect():
            return bootloaderCls()
    return NullBootloader()
