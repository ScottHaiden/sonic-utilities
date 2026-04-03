#!/usr/bin/env python3

import argparse
import enum
import pathlib
import shlex
import sys

# Try to load them from path, or try to load them locally if running in a test.
try:
    from sonic_sdboot_utils import sdboot_config
    from sonic_sdboot_utils import utils
except ModuleNotFoundError:
    import sdboot_config
    import utils

_BOOT_MOUNTPOINT = pathlib.Path("/boot")
_WANTED_IDS = {"sonic_a", "sonic_b"}
_SONIE_DISCOVERY_SCRIPT = pathlib.Path("/usr/bin/sonie-discovery.sh")


class DHCPLength(enum.Enum):
    """Lenght of time in seconds for a DHCP attempt."""

    SHORT = 60
    LONG = 600


def _to_entry(name: str) -> sdboot_config.SdbootEntry:
    return sdboot_config.SdbootEntry.from_stem(pathlib.Path(name).stem)


def _find_sonics(
    boot_loader_entries_dir: pathlib.Path,
) -> list[tuple[str, sdboot_config.SdbootConfig]]:
    if not boot_loader_entries_dir.is_dir():
        return []
    all_configs = sdboot_config.find_configs(boot_loader_entries_dir)

    def yield_entries():
        for name, val in all_configs.items():
            if _to_entry(name).identifier not in _WANTED_IDS:
                continue
            yield name, val

    def sort_key(kv) -> int:
        key, val = kv
        return val.sort_key

    return sorted(yield_entries(), key=sort_key)


def involuntary_reset():
    """Returns whether the reboot reason was involuntary_reset."""
    # TODO(b/502963587) -- implement this when we have the ability to detect
    # involuntary resets. We return true here by default to cause faster reboots.
    return True


def set_oneshot(
    entry: sdboot_config.SdbootEntry,
    include_bootcount: bool,
    dry_run: bool,
):
    """Sets the boot oneshot to the given entry."""
    if include_bootcount:
        ident = f"{entry.to_stem()}.conf"
    else:
        ident = f"{entry.identifier}.conf"
    print(f"Setting oneshot to {ident}")
    utils.run_cmd(["bootctl", "set-oneshot", ident], dry_run=dry_run)


def attempt_dhcp(attempt_type: DHCPLength, dry_run: bool):
    """Calls the DHCP discovery script with the specified length in seconds."""
    ec = utils.run_cmd(
        [_SONIE_DISCOVERY_SCRIPT, "-t", attempt_type.value], dry_run=dry_run
    )
    print(f"{attempt_type.name} DHCP attempt returned {ec}")


def reboot(dry_run: bool):
    """Reboots the system."""
    utils.run_cmd(["reboot"], dry_run=dry_run)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()

    def add_bool(flag: str, default: bool, help: str):
        parser.add_argument(
            f"--{flag}",
            default=default,
            action="store_true",
            help=help,
        )
        parser.add_argument(
            f"--no-{flag}",
            action="store_false",
            dest=flag.replace("-", "_"),
        )

    parser.add_argument(
        "-b",
        "--boot-mountpoint",
        type=pathlib.Path,
        default=_BOOT_MOUNTPOINT,
    )
    add_bool("dry-run", False, "Print commands only, don't actually run them.")
    add_bool("reboot", True, "Reboot when assessment is done.")
    add_bool(
        "include-bootcount-in-oneshot",
        True,
        "If true, then when running bootctl set-oneshot, include the bootcount"
        " for compatability.",
    )

    return parser.parse_args()


def main(args: argparse.Namespace | None = None) -> None:
    args = args if args is not None else _parse_args()

    boot_loader_entries = args.boot_mountpoint / "loader/entries"
    all_sonics = _find_sonics(boot_loader_entries)
    match all_sonics:
        case []:
            # Long DHCP (10 minutes).
            attempt_dhcp(DHCPLength.LONG, dry_run=args.dry_run)
        case [primary]:
            name, config = primary
            entry = _to_entry(name)
            is_bad = entry.is_bad()
            sdboot_config.reset_bootcount(
                boot_loader_entries / name, dry_run=args.dry_run
            )

            if is_bad:
                attempt_dhcp(DHCPLength.SHORT, dry_run=args.dry_run)
            elif involuntary_reset():
                set_oneshot(
                    entry,
                    include_bootcount=args.include_bootcount_in_oneshot,
                    dry_run=args.dry_run,
                )
            else:
                attempt_dhcp(DHCPLength.SHORT, dry_run=args.dry_run)
        case [primary, alternate]:
            # Check the state of both.
            pri_name, pri_conf = primary
            alt_name, alt_conf = alternate
            pri_entry, alt_entry = map(_to_entry, [pri_name, alt_name])
            pri_bad, alt_bad = pri_entry.is_bad(), alt_entry.is_bad()

            # Reset both.
            sdboot_config.reset_bootcount(
                boot_loader_entries / pri_name, dry_run=args.dry_run
            )
            sdboot_config.reset_bootcount(
                boot_loader_entries / alt_name, dry_run=args.dry_run
            )

            if alt_bad:
                attempt_dhcp(DHCPLength.SHORT, dry_run=args.dry_run)
            elif pri_bad:
                set_oneshot(
                    alt_entry,
                    include_bootcount=args.include_bootcount_in_oneshot,
                    dry_run=args.dry_run,
                )
            # If we get here, neither pri nor alt were bad.
            elif involuntary_reset():
                set_oneshot(
                    pri_entry,
                    include_bootcount=args.include_bootcount_in_oneshot,
                    dry_run=args.dry_run,
                )
            else:
                attempt_dhcp(DHCPLength.SHORT, dry_run=args.dry_run)

    if args.reboot:
        reboot(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
