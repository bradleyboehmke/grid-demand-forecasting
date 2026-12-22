"""Precomputed artifacts: what each stage would otherwise have to produce first, committed so
that any lesson or lab can start cold. artifacts/README.md says which stage uses which.

    python -m grid_forecast.artifacts restore [--force]   copy the committed state into the state folder
    python -m grid_forecast.artifacts build               make them all again from the snapshot

- artifacts/state/ is a state folder as the training pipeline and four weeks of the daily
  batch job leave it: the registry with a champion, Data Docs, the prediction log and the
  latest reports. restore copies it to where every command looks (the repository, or the
  folder GRID_FORECAST_STATE names), so nothing committed changes when they write to it.
- artifacts/data/ holds the demand that passed raw validation and the feature table built
  from it, which passed feature validation.

build runs when the snapshot is re-cut each term. It builds in a temporary folder, then
removes what would say whose machine built it: MLflow records the user and absolute paths.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from grid_forecast import batch, data, features, pipeline, snapshot, validation

FOLDER = pipeline.ROOT / "artifacts"
STATE = "state"                                 # under FOLDER: the state folder
VALIDATED_DEMAND = Path("data") / "validated_demand.parquet"  # under FOLDER
FEATURE_TABLE = Path("data") / "feature_table.parquet"        # under FOLDER
# The daily batch job's issue dates: four weeks, the last forecasting the snapshot's last day
REPLAY = (snapshot.END - timedelta(days=28), snapshot.END - timedelta(days=1))
BUILT_BY = "grid-forecast"  # the MLflow user the artifacts record, in place of whoever built them
# Where MLflow's database says the state folder is, in place of the build's temporary folder.
# restore() replaces it with the folder it restores to, so new runs log their files there.
STATE_PLACEHOLDER = "/precomputed-artifacts/state"
BUILD_PREFIX = "grid-forecast-artifacts-"  # the temporary folder build() works in


def build(folder: Path = FOLDER) -> None:
    """Make every artifact again from the snapshot, into folder (state/ and data/), replacing what's there."""
    with tempfile.TemporaryDirectory(prefix=BUILD_PREFIX) as tmp:
        state = Path(tmp) / STATE
        pipeline.run(state=state)
        batch.backfill(*REPLAY, state=state)
        _anonymize(state / "mlflow.db", state)
        for mlmodel in (state / "mlartifacts").rglob("MLmodel"):  # it records where the model was logged
            text = mlmodel.read_text()
            for old in [str(state.resolve()), str(state)]:
                text = text.replace(old, STATE_PLACEHOLDER)
            mlmodel.write_text(text)
        (state / "gx" / ".gitignore").unlink()  # it ignores gx/uncommitted/, where Data Docs live

        demand, weather = data.load()
        validator = validation.Validator(Path(tmp) / "validation")  # its Data Docs repeat the pipeline's
        kept = validation.raw(demand, weather, validator).kept
        feature_table = features.table(kept, weather)
        validation.feature_table(feature_table, validator)

        shutil.rmtree(folder / STATE, ignore_errors=True)
        shutil.copytree(state, folder / STATE)
        (folder / VALIDATED_DEMAND).parent.mkdir(parents=True, exist_ok=True)
        kept.to_parquet(folder / VALIDATED_DEMAND, index=False)
        feature_table.to_parquet(folder / FEATURE_TABLE, index=False)


def _anonymize(db: Path, state: Path) -> None:
    """Replace the user and absolute paths MLflow recorded (state's, the repository's and the home
    folder's), then rewrite the file so no old value lingers."""
    _replace_paths(db, [(str(state.resolve()), STATE_PLACEHOLDER), (str(state), STATE_PLACEHOLDER),
                        (str(pipeline.ROOT), "."), (str(Path.home()), "~")])
    with closing(sqlite3.connect(db)) as con:
        with con:
            con.execute("update runs set user_id = ?", (BUILT_BY,))
            con.execute("update model_versions set user_id = ? where user_id is not null and user_id != ''", (BUILT_BY,))
            con.execute("update tags set value = ? where key = 'mlflow.user'", (BUILT_BY,))
            con.execute("update logged_model_tags set tag_value = ? where tag_key = 'mlflow.user'", (BUILT_BY,))
        con.execute("vacuum")  # outside the transaction


def _replace_paths(db: Path, replacements: list[tuple[str, str]]) -> None:
    """In every text value of every table of the SQLite file db, replace each old with its new."""
    def quoted(name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    with closing(sqlite3.connect(db)) as con:
        with con:  # one transaction
            tables = [row[0] for row in con.execute("select name from sqlite_master where type = 'table'")]
            for table in map(quoted, tables):
                for column in [quoted(row[1]) for row in con.execute(f"pragma table_info({table})")]:
                    for old, new in replacements:
                        con.execute(f"update {table} set {column} = replace({column}, ?, ?) "
                                    f"where typeof({column}) = 'text' and instr({column}, ?) > 0", (old, new, old))


def restore(state: Path | None = None, force: bool = False, folder: Path = FOLDER) -> list[Path]:
    """Copy the committed state folder into state (the state folder every command uses by default).
    Refuses, changing nothing, if any of it is there already (registry, Data Docs, log or reports),
    unless force. Returns what it wrote."""
    state = state or pipeline.state_dir()
    items = sorted((folder / STATE).iterdir())
    targets = [state / item.name for item in items]
    existing = [t for t in targets if t.exists() or t.is_symlink()]
    if existing and not force:
        raise FileExistsError(f"{', '.join(str(p) for p in existing)} already exist. Pass --force to replace them.")
    state.mkdir(parents=True, exist_ok=True)
    for item, target in zip(items, targets):
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)
    _replace_paths(state / "mlflow.db", [(STATE_PLACEHOLDER, str(state.resolve()))])
    return targets


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    restore_parser = commands.add_parser("restore", help="copy the committed state into the state folder")
    restore_parser.add_argument("--force", action="store_true", help="replace any state already there")
    commands.add_parser("build", help="make every artifact again from the snapshot")
    args = parser.parse_args(argv)
    if args.command == "build":
        build()
        print(f"Built {FOLDER}. Update {FOLDER / 'README.md'} if what they show has changed.")
        return
    try:
        written = restore(force=args.force)
    except FileExistsError as e:
        parser.exit(1, f"{e}\n")
    print("Restored:\n" + "\n".join(f"  {p}" for p in written))


if __name__ == "__main__":
    main()
