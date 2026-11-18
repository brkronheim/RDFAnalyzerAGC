#!/usr/bin/env python3
"""Build the pinned ColumnFlow runtime using verified local source artifacts."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import venv

COFFEA_COMMIT = "5f7651aff69cf4fb19e5c7cbcb18be5fe9c89a91"
COFFEA_SHA256 = "678c73b4e91b00ee48941da9dc6c9adf6d45b2b5f912472cd488900f6fcbd74b"
COFFEA_VERSION = "2023.10.0rc1"
BUILD_TOOLS = (
    "setuptools==80.9.0", "wheel==0.45.1", "hatchling==1.29.0",
    "hatch-vcs==0.5.0", "setuptools-scm==9.2.2",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, required=True, help="five pinned source archives and manifest")
    parser.add_argument("--coffea-archive", type=Path, required=True,
                        help=f"GitHub source tarball for Coffea {COFFEA_COMMIT}")
    parser.add_argument("--output", type=Path, required=True, help="fresh Python 3.11 venv")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        parser.error("use Python 3.11 to create this environment")
    if hashlib.sha256(args.coffea_archive.read_bytes()).hexdigest() != COFFEA_SHA256:
        parser.error("Coffea archive does not match the pinned SHA-256")

    # Reserve the final pathname before building. Venv entry points embed it.
    output = args.output.absolute()
    try:
        output.mkdir(parents=True)
    except FileExistsError:
        parser.error("choose a fresh output directory")
    owned = output.lstat()
    try:
        here = Path(__file__).resolve().parent
        with TemporaryDirectory(prefix="agc-columnflow-setup-") as temporary:
            work = Path(temporary)
            reference = work / "reference"
            subprocess.run([sys.executable, str(here / "restore_reference.py"),
                            "--lock", str(args.lock.resolve()), "--output", str(reference)], check=True)
            builder = work / "builder"
            venv.create(builder, with_pip=True, symlinks=True)
            # Keep build requirements out of the benchmark interpreter. Build only
            # from private source copies, since setuptools may write into its cwd.
            env = dict(os.environ, PYTHONNOUSERSITE="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
            env.pop("PYTHONPATH", None)
            env.pop("SETUPTOOLS_SCM_PRETEND_VERSION", None)
            build_pip = [str(builder / "bin/python"), "-m", "pip"]
            subprocess.run([*build_pip, "install", *BUILD_TOOLS], check=True, env=env)
            modules = reference / "modules/columnflow/modules"
            wheels = work / "wheels"
            wheel_command = [*build_pip, "wheel", "--no-deps", "--no-build-isolation",
                             "--wheel-dir", str(wheels)]
            subprocess.run([*wheel_command, str(modules / "law"), str(modules / "order")],
                           check=True, env=env)
            # hatch-vcs calls setuptools-scm without a distribution name for this
            # archive, so scope the version override to the Coffea build process.
            subprocess.run([*wheel_command, str(args.coffea_archive.resolve())],
                           check=True, env=dict(env, SETUPTOOLS_SCM_PRETEND_VERSION=COFFEA_VERSION))
            if not list(wheels.glob(f"coffea-{COFFEA_VERSION}-*.whl")):
                raise RuntimeError("built Coffea wheel version differs from the pin")
            venv.create(output, with_pip=True, symlinks=True)
            pip = [str(output / "bin/python"), "-m", "pip"]
            subprocess.run([*pip, "install", "-r", str(here / "requirements-py311.lock"),
                            *map(str, sorted(wheels.glob("*.whl")))], check=True, env=env)
            subprocess.run([*pip, "check"], check=True, env=env)
            shutil.copy2(args.lock / "manifest.json", output / "columnflow-source-lock.json")
    except BaseException as error:
        try:
            current = output.lstat()
            if (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
                shutil.rmtree(output)
        except FileNotFoundError:
            pass
        except OSError as cleanup_error:
            error.add_note(f"Could not remove the partial environment at {output}: {cleanup_error}")
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
