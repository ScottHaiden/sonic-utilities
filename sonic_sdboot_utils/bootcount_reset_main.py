#!/usr/bin/env python3

import argparse
import json
import pathlib
import subprocess
import sys
import typing as t

# Try to load them from path, or try to load them locally if running in a test.
try:
    from sonic_sdboot_utils import sdboot_config
    from sonic_sdboot_utils import utils
except ModuleNotFoundError:
    import utils
    import sdboot_config


def _run_bootctl() -> dict[str, t.Any]:
    """Runs bootctl list --json=short and parses the json.

  This is for mockability.
  """
    return json.loads(subprocess.check_output(["bootctl", "list", "--json=short"]))


def _get_cur_boot() -> str:
    bootlist = _run_bootctl()
    selected = [conf for conf in bootlist if conf.get("isSelected")]
    if (l := len(selected)) == 0:
        return None
    elif l > 1:
        raise ValueError(f"got more than one 'selected' entry: {selected}")

    entry = selected[0]
    selected_stem = pathlib.Path(entry["id"]).stem
    parsed_id = sdboot_config.SdbootEntry.from_stem(selected_stem)
    stripped_id = sdboot_config.SdbootEntry(
        identifier=parsed_id.identifier, bootcount=None
    )
    return f"{stripped_id.to_stem()}.conf"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()

    def add_bool(name: str, default: bool):
        parser.add_argument(f"--{name}", action="store_true", default=default)
        parser.add_argument(
            f"--no-{name}", action="store_false", dest=name.replace("-", "_")
        )

    parser.add_argument(
        "--boot-loader-entries-dir",
        type=pathlib.Path,
        default=pathlib.Path("/boot/loader/entries"),
    )
    add_bool("dry-run", True)

    return parser.parse_args()


def main(args: argparse.Namespace | None = None) -> None:
    args = args if args is not None else _parse_args()

    cur_boot_id = _get_cur_boot()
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

    sdboot_config.reset_bootcount(
        args.boot_loader_entries_dir / matching[0],
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
