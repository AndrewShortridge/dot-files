#!/usr/bin/env python3
"""Write the picker sizes and preview layouts into Zed's database.

Zed keeps the size and the preview layout of each picker in its own database,
not in settings.json: table scoped_kv_store, namespace pickers_v2
(crates/picker/src/persistence.rs). A machine that only has this directory
opens every picker at Zed's defaults; this writes the rows of ROWS, so the
pickers open there as they were set here:

- outline, project symbols, file finder: 80% x 80% of the window, preview on
  the right taking 50%.
- command palette: 80% x 80%. It has no preview and cannot be dragged.
- tab switcher: 80% high. Its outer box is a fixed 28rem wide, so a wider
  picker would spill off-centre; width 0 clamps to that 28rem.

Zed must have run once: it creates the database and the table, and this
script creates neither. Zed reads a row each time a picker opens, so a running
Zed needs no restart. Dragging a picker's edge or changing its preview layout
overwrites its rows; run this again to put them back.

Prints one line per row written. Exit status: 0 every row is as listed, 2 the
database cannot be opened or written, or has no scoped_kv_store table.

usage: set-picker-shapes.py [--db FILE]
"""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

NAMESPACE = "pickers_v2"

# Only rows whose value differs are written, so RETURNING names exactly those.
UPSERT = """
  insert into scoped_kv_store (namespace, key, value) values (?, ?, ?)
  on conflict (namespace, key) do update set value = excluded.value
  where value <> excluded.value
  returning key
"""


def shape(width: float, height: float, preview: float) -> str:
  """Zed's PickerConfig as it serialises it: fractions of the window."""
  config = {"width": width, "height": height, "preview_size": preview}
  return json.dumps(config, separators=(",", ":"))


# Key: `<picker>/<preview layout>` holds the shape used with that layout
# (`none` for a picker without a preview), `<picker>/LAST_PREVIEW_LAYOUT` the
# layout the picker opens with.
ROWS: dict[str, str] = {
  "outline view/right": shape(0.8, 0.8, 0.5),
  "outline view/LAST_PREVIEW_LAYOUT": "right",
  "project symbols/right": shape(0.8, 0.8, 0.5),
  "project symbols/LAST_PREVIEW_LAYOUT": "right",
  "file finder/right": shape(0.8, 0.8, 0.5),
  "file finder/LAST_PREVIEW_LAYOUT": "right",
  "command palette/none": shape(0.8, 0.8, 0.0),
  "tab switcher/none": shape(0.0, 0.8, 0.0),
}


def default_database() -> Path:
  """The stable channel's database; other channels are 0-preview, 0-nightly, 0-dev."""
  data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
  return Path(data_home) / "zed/db/0-stable/db.sqlite"


def write_rows(database: Path) -> list[str]:
  """Set every row of ROWS in one transaction; return the keys it wrote."""
  # mode=rw: a missing database is an error, not an empty file Zed then opens.
  uri = f"{database.resolve().as_uri()}?mode=rw"
  with closing(sqlite3.connect(uri, uri=True)) as connection, connection:
    return [
      key
      for key, value in ROWS.items()
      if connection.execute(UPSERT, (NAMESPACE, key, value)).fetchone() is not None
    ]


class Arguments(argparse.Namespace):
  """The parsed command line; argparse sets each attribute from its option."""

  db: Path = default_database()


def main() -> int:
  parser = argparse.ArgumentParser(
    description="Write the picker sizes into Zed's database."
  )
  parser.add_argument(
    "--db",
    type=Path,
    default=Arguments.db,
    help="Zed's db.sqlite (default: %(default)s)",
  )
  database = parser.parse_args(namespace=Arguments()).db
  try:
    written = write_rows(database)
  except sqlite3.Error as error:
    print(
      f"{database}: {error} (start Zed once so that it creates its database)",
      file=sys.stderr,
    )
    return 2
  for key in written:
    print(f"{NAMESPACE} {key} = {ROWS[key]}")
  if not written:
    print(f"{database}: all {len(ROWS)} rows already set")
  return 0


if __name__ == "__main__":
  sys.exit(main())
