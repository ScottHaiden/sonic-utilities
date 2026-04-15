"""Class that encapsulates encoding and decoding Systemd Boot config files."""

import json
import pathlib
import subprocess
import sys
import typing as t

from . import utils


class SdbootEntry:
    """Represents the boot entry itself (irrespective of file contents)."""

    def __init__(self, identifier: str, bootcount: tuple[int, int] | None):
        self.identifier = identifier
        self.bootcount = bootcount

    def to_stem(self) -> str:
        if self.bootcount is None:
            return f"{self.identifier}"
        ndigits = len(str(self.attempts_done))
        rem = f"{self.attempts_left:>0{ndigits}}"
        tot = f"{self.attempts_done:>0{ndigits}}"
        return f"{self.identifier}+{rem}-{tot}"

    @property
    def attempts_left(self) -> int | None:
        return None if self.bootcount is None else self.bootcount[0]

    @property
    def attempts_done(self) -> int | None:
        return None if self.bootcount is None else self.bootcount[1]

    def is_bad(self) -> bool:
        if (attempts := self.attempts_left) is None:
            return False
        else:
            return attempts == 0

    @classmethod
    def from_stem(cls, stem: str) -> t.Self:
        if "." in stem:
            raise ValueError(f"{stem} contains a '.'")

        if "+" not in stem:
            return cls(identifier=stem, bootcount=None)
        ident, bootcount = stem.split("+", maxsplit=1)
        countsplit = bootcount.split("-", maxsplit=1)

        if len(countsplit) != 2:
            raise ValueError(f"Invalid boot count '{bootcount}'")

        def checkparse(n, name):
            if not n.isdigit():
                raise ValueError(f"Invalid value for {name}: {n}")
            return int(n)

        rem = checkparse(countsplit[0], "remaining")
        tot = checkparse(countsplit[1], "total")

        return cls(identifier=ident, bootcount=(rem, tot))

    def __repr__(self):
        return (
            "SdbootEntry("
            f"identifier={repr(self.identifier)}, "
            f"bootcount={repr(self.bootcount)}"
            ")"
        )

    def __eq__(self, other: t.Self) -> bool:
        def inner():
            yield self.identifier == other.identifier
            yield self.bootcount == other.bootcount

        return all(inner())

    def __hash__(self):
        return hash((self.identifier, self.bootcount))


def set_oneshot(
    entry: SdbootEntry,
    include_bootcount: bool,
    dry_run: bool,
):
    """Sets the boot oneshot to the given entry."""
    ident = "{}.conf".format(
        entry.to_stem() if include_bootcount else entry.identifier
    )
    print(f"Setting oneshot to {ident}")
    utils.run_cmd(["bootctl", "set-oneshot", ident], dry_run=dry_run)


def reset_bootcount(
    bootconf_path: pathlib.Path,
    dry_run: bool,
):
    ok_bootcounts = {None, (1, 0)}
    entry = SdbootEntry.from_stem(bootconf_path.stem)
    if entry.bootcount in ok_bootcounts:
        print(
            f"Not resetting boot count for {bootconf_path}: No need.",
            file=sys.stderr,
        )
        return

    reset_count = None if entry.bootcount is None else (1, 0)
    new_entry = SdbootEntry(entry.identifier, reset_count)
    new_path = bootconf_path.parent / f"{new_entry.to_stem()}.conf"
    print(
        "Reset bootcount: {}->{}".format(bootconf_path, new_path, file=sys.stderr)
    )
    if dry_run:
        return
    bootconf_path.rename(new_path)


class SdbootConfig:
    """Class that encapsulates encoding and decoding Systemd Boot config files."""

    def __init__(
        self,
        *,
        title: str,
        sort_key: int,
        linux: pathlib.Path,
        initrd: pathlib.Path,
        options: list[str],
    ):
        def check_rel(path: pathlib.Path) -> pathlib.Path:
            if path.is_absolute():
                raise ValueError(f"{path} is absolute when it should be relative.")
            return path

        self.title = title
        self.sort_key = sort_key
        self.linux = check_rel(linux)
        self.initrd = check_rel(initrd)
        self.options = options

    @classmethod
    def find_configs(cls, entries_dir: pathlib.Path) -> t.Dict[str, t.Self]:
        if not entries_dir.is_dir():
            raise FileNotFoundError(f"{entries_dir} is not a directory")

        def get_id(conf: pathlib.Path):
            name = conf.name
            if not name.endswith(".conf"):
                raise ValueError(f"{conf} is not a '.conf' file.")
            return name[:-5]

        confs = entries_dir.glob("*.conf")
        return {get_id(conf): SdbootConfig.from_file(conf) for conf in confs}

    @classmethod
    def from_file(cls, path: pathlib.Path) -> t.Self:
        with open(path) as f:
            lines = map(str.strip, f)
            lines = (line.split(maxsplit=1) for line in lines)
            lines = {key: val for key, val in lines}

        RType = t.TypeVar("RType")

        def get(key: str, rtype: type[RType] = str) -> RType:
            val = lines.get(key)
            if val is None:
                raise ValueError(f"Missing key {key}")
            return rtype(val)

        return cls(
            title=get("title"),
            sort_key=int(get("sort-key"), 0),
            linux=get("linux", pathlib.Path).relative_to("/"),
            initrd=get("initrd", pathlib.Path).relative_to("/"),
            options=get("options").split(),
        )

    @classmethod
    def from_dict(cls, mapping: t.Dict[str, t.Any]) -> t.Self:
        """Parse an SdbootConfig from a dictionary."""
        return SdbootConfig(
            title=mapping["title"],
            sort_key=int(mapping["sort-key"], 0),
            linux=mapping["linux"],
            initrd=mapping["initrd"],
            options=mapping["options"],
        )

    def to_dict(self) -> t.Dict[str, t.Any]:
        """Serialize the config to a dict."""
        return {
            "title": self.title,
            "sort-key": self.key_str(),
            "linux": self.linux,
            "initrd": self.initrd,
            "options": self.options,
        }

    def key_str(self):
        # TODO(scotthaiden): make this work as a tuple.
        return f"0x{self.sort_key:016x}"

    def write_file(self, path: pathlib.Path) -> t.Self:
        options = " ".join(self.options)
        with open(path, "wt") as f:
            f.write(f"title    {self.title}\n")
            f.write(f"sort-key {self.key_str()}\n")
            f.write(f"linux    /{self.linux}\n")
            f.write(f"initrd   /{self.initrd}\n")
            f.write(f"options  {options}\n")

    def __eq__(self, other) -> bool:
        def inner():
            yield self.title == other.title
            yield self.sort_key == other.sort_key
            yield self.linux == other.linux
            yield self.initrd == other.initrd
            yield self.options == other.options

        return all(inner())


def find_configs(path: pathlib.Path) -> dict[str, SdbootConfig]:
    """Returns a dict of all SONIC configs in the directory.

  Returns:
    Dict with keys corresponding to the conf file name (including boot count and
    '.conf'), and values containing the parsed sdboot config.
  """
    if not path.is_dir():
        raise FileNotFoundError(f"{path} is not a directory.")

    ret = {}

    confs = path.glob("*.conf")
    for conf in confs:
        try:
            entry = SdbootEntry.from_stem(conf.stem)
        except ValueError as x:
            print(
                f"Failed to parse boot entry metadata from {conf}; skipping. error"
                f" = {x}",
                file=sys.stderr,
            )
            continue

        try:
            config = SdbootConfig.from_file(conf)
        except ValueError as x:
            print(
                f"Failed to parse config file {conf}; skipping. error = {x}",
                file=sys.stderr,
            )
            continue

        ret[conf.name] = config

    return ret


def _run_bootctl() -> dict[str, t.Any]:
    """Runs bootctl list --json=short and parses the json.

  This is for mockability.
  """
    return json.loads(
        subprocess.check_output(["bootctl", "list", "--json=short"])
    )


def get_cur_boot() -> str | None:
    """Uses bootctl to determine the currently booted boot entry.

  Returns:
    The ID of the current boot.
  """
    bootlist = _run_bootctl()
    selected = [conf for conf in bootlist if conf.get("isSelected")]
    if (l := len(selected)) == 0:
        return None
    elif l > 1:
        raise ValueError(f"got more than one 'selected' entry: {selected}")

    entry = selected[0]
    selected_stem = pathlib.Path(entry["id"]).stem
    parsed_id = SdbootEntry.from_stem(selected_stem)
    stripped_id = SdbootEntry(identifier=parsed_id.identifier, bootcount=None)
    return f"{stripped_id.to_stem()}.conf"
