#!/usr/bin/env python3

import argparse
import pathlib
import sys
import uuid

# Try to load them from path, or try to load them locally if running in a test.
try:
    from sonic_sdboot_utils import sdboot_config
    from sonic_sdboot_utils import utils
except ModuleNotFoundError:
    import utils
    import sdboot_config

_SYSTEMD_BOOT_EFIVAR_UUID = uuid.UUID("4a67b082-0a4c-41cf-b6c7-440b29bb8c4f")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()

    def add_bool(name: str, default: bool):
        parser.add_argument(f"--{name}", action="store_true", default=default)
        parser.add_argument(
            f"--no-{name}", action="store_false", dest=name.replace("-", "_")
        )

    add_bool("dry-run", True)
    add_bool("include-bootcount-in-oneshot", True)

    parser.add_argument(
        "--boot-loader-entries-dir",
        type=pathlib.Path,
        default=pathlib.Path("/boot/loader/entries"),
    )
    parser.add_argument(
        "--efivars-path",
        type=pathlib.Path,
        default=pathlib.Path("/sys/firmware/efi/efivars"),
    )

    parser.add_argument(
        "action",
        type=str,
        choices=["reset-bootcount", "set-next-boot"],
        help="Desired action to perform.",
    )

    return parser.parse_args()


def main(args: argparse.Namespace | None = None) -> None:
    args = args if args is not None else _parse_args()

    cur_boot_id = sdboot_config.get_cur_boot()
    if cur_boot_id is None:
        sys.exit("Could not find selected boot!")

    def to_entry(n: str) -> sdboot_config.SdbootEntry:
        return sdboot_config.SdbootEntry.from_stem(pathlib.Path(n).stem)

    parsed_cur_boot_id = to_entry(cur_boot_id)

    extant = sdboot_config.find_configs(args.boot_loader_entries_dir)
    matching = sorted(
        conf
        for conf in extant
        if to_entry(conf).identifier == parsed_cur_boot_id.identifier
    )

    if (l := len(matching)) == 0:
        sys.exit(f"Selected boot is {cur_boot_id} but found no matching confs.")
    elif l > 1:
        sys.exit(f"Found multiple confs matching {cur_boot_id}: {matching}")

    match args.action:
        case "reset-bootcount":
            sdboot_config.reset_bootcount(
                args.boot_loader_entries_dir / matching[0],
                dry_run=args.dry_run,
            )
        case "set-next-boot":
            oneshot_path = (
                args.efivars_path / f"LoaderEntryOneShot-{_SYSTEMD_BOOT_EFIVAR_UUID}"
            )
            if oneshot_path.exists():
                print("Not setting oneshot: Oneshot already set.", file=sys.stderr)
                return
            sdboot_config.set_oneshot(
                to_entry(matching[0]),
                include_bootcount=args.include_bootcount_in_oneshot,
                dry_run=args.dry_run,
            )
        case _:
            sys.exit(f"Unsupported action {args.action}")


if __name__ == "__main__":
    main()
