#!/usr/bin/env python3
"""Generate a tiny local conda channel that reproduces the build-string-regex
parsing divergence between rattler (pixi) and libmamba/conda.

The channel contains two noarch packages:

  * ``_x86_64-microarch-level`` - the "poison" record. Its ``depends`` list
    contains a three-part match spec whose build field is an *alternation
    regex*:

        microarch-provider 1.* ^(core2|nehalem|haswell|skylake|zen5)$

    rattler parses this correctly (name / version / build-regex). libmamba
    instead glues the version and build together and tries to parse
    ``1.*^(core2|...)`` as a version, which explodes with:

        Error parsing version "1.*^". Version contains invalid characters.

  * ``microarch-provider`` - a package whose *build string* (``zen5``)
    matches that regex, so a correct parser (rattler) can satisfy the
    dependency and solve the environment.

This mirrors the real conda-forge ``_x86_64-microarch-level`` packages, whose
repodata constrains the ``__archspec`` virtual package with the same kind of
build-string regex. See ACCESS-NRI/ACCESS-Analysis-Conda#448.
"""

import bz2
import hashlib
import io
import json
import os
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
SUBDIR = os.path.join(HERE, "local-channel", "noarch")

# The malformed dependency: a build-string regex with `|` alternation.
POISON_DEP = "microarch-provider 1.* ^(core2|nehalem|haswell|skylake|zen5)$"


def make_package(name, version, build, build_number, depends):
    """Write a minimal (file-less) noarch .tar.bz2 conda package and return
    its repodata record."""
    index = {
        "name": name,
        "version": version,
        "build": build,
        "build_number": build_number,
        "depends": depends,
        "subdir": "noarch",
        "noarch": "generic",
    }

    # A conda package needs a little metadata to be *linkable* into an env,
    # even when it ships no actual files (a metapackage): index.json,
    # an empty paths.json, and an empty files list.
    members = {
        "info/index.json": json.dumps(index, indent=2).encode(),
        "info/paths.json": json.dumps({"paths": [], "paths_version": 1}).encode(),
        "info/files": b"",
    }

    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode="w") as tf:
        for path, payload in members.items():
            member = tarfile.TarInfo(path)
            member.size = len(payload)
            tf.addfile(member, io.BytesIO(payload))
    compressed = bz2.compress(tar_bytes.getvalue())

    filename = f"{name}-{version}-{build}.tar.bz2"
    with open(os.path.join(SUBDIR, filename), "wb") as fh:
        fh.write(compressed)

    record = dict(index)
    record["md5"] = hashlib.md5(compressed).hexdigest()
    record["sha256"] = hashlib.sha256(compressed).hexdigest()
    record["size"] = len(compressed)
    record["timestamp"] = 0
    return filename, record


def main():
    os.makedirs(SUBDIR, exist_ok=True)

    packages = {}
    for args in (
        # The poison record with the un-parseable build-string regex.
        ("_x86_64-microarch-level", "4", "4_level1", 4, [POISON_DEP]),
        # A provider whose build string satisfies the regex above.
        ("microarch-provider", "1.0", "zen5", 0, []),
    ):
        filename, record = make_package(*args)
        packages[filename] = record

    repodata = {
        "info": {"subdir": "noarch"},
        "packages": packages,
        "packages.conda": {},
        "repodata_version": 1,
    }
    with open(os.path.join(SUBDIR, "repodata.json"), "w") as fh:
        json.dump(repodata, fh, indent=2)

    print(f"Wrote channel: {SUBDIR}")
    for name in packages:
        print(f"  - {name}")


if __name__ == "__main__":
    main()
