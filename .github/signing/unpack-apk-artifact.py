#!/usr/bin/env python3
"""Unpack one APK from a downloaded artifact archive, refusing anything else in it.

The jobs of release-dev.yml that read the build job's APKs (sign, publish, distribute) download its
artifacts without extracting them (download-artifact's skip-decompress) and unpack them here, so
that a crafted archive cannot write outside the target:
an entry name with a directory part, "..", an absolute path, a link, a second entry, encryption or
an unusual compression method is refused before anything is written, and an entry that fails to
read back as declared (CRC, size, local header) leaves no file behind.

Usage: unpack-apk-artifact.py ARCHIVE_DIR EXPECTED_NAME OUT_DIR
  ARCHIVE_DIR    a directory holding exactly one regular file: the artifact's zip archive
  EXPECTED_NAME  the one file name the archive may contain, e.g. app-x-unsigned.apk
  OUT_DIR        an existing directory; OUT_DIR/EXPECTED_NAME is created, never overwritten
Output: the path written, on stdout.
Exit: 0 written; 1 the archive is not exactly as expected; 64 usage.
Example: unpack-apk-artifact.py "$RUNNER_TEMP/download/gp" app-polkadot-devnet-new-estate-unsigned.apk "$RUNNER_TEMP/unsigned"
"""

import os
import re
import stat
import sys
import zipfile
import zlib

# An APK of this app is well under this; the cap bounds what a crafted archive can make us write.
MAX_BYTES = 512 * 1024 * 1024
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.apk$")


def fail(message):
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def main(argv):
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        sys.exit(64)
    archive_dir, expected, out_dir = argv[1:]
    if not NAME.match(expected) or ".." in expected:
        fail(f"{expected!r} is not a plain APK file name")
    if not os.path.isdir(out_dir) or os.path.islink(out_dir):
        fail(f"{out_dir} is not a directory")

    entries = os.listdir(archive_dir)
    if len(entries) != 1:
        fail(f"{archive_dir} holds {len(entries)} entries, expected exactly one archive")
    archive = os.path.join(archive_dir, entries[0])
    if not stat.S_ISREG(os.lstat(archive).st_mode):
        fail(f"{archive} is not a regular file")
    if not zipfile.is_zipfile(archive):
        fail(f"{archive} is not a zip archive")

    with zipfile.ZipFile(archive) as zf:
        members = zf.infolist()
        if len(members) != 1:
            fail(f"the archive has {len(members)} entries, expected only {expected}")
        member = members[0]
        if member.filename != expected or member.orig_filename != expected:
            fail(f"the archive's entry is {member.orig_filename!r}, expected {expected!r}")
        mode = member.external_attr >> 16
        if member.is_dir() or (mode and not stat.S_ISREG(mode)):
            fail(f"{expected} in the archive is not a regular file")
        if member.flag_bits & 0x1:
            fail(f"{expected} in the archive is encrypted")
        if member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            fail(f"{expected} in the archive uses compression method {member.compress_type}")
        if member.file_size > MAX_BYTES:
            fail(f"{expected} is {member.file_size} bytes, over the {MAX_BYTES} limit")

        # Opened before the target exists: a local header that disagrees with the central
        # directory is refused here, with nothing written.
        try:
            src = zf.open(member)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError) as e:
            fail(f"{expected} cannot be read from the archive: {e}")

        target = os.path.join(out_dir, expected)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        written = 0
        try:
            with os.fdopen(fd, "wb") as out, src:
                while chunk := src.read(1024 * 1024):
                    written += len(chunk)
                    if written > MAX_BYTES:
                        raise ValueError(f"unpacks to more than {MAX_BYTES} bytes")
                    out.write(chunk)
            if written != member.file_size:
                raise ValueError(f"unpacked to {written} bytes, the archive says {member.file_size}")
        except (zipfile.BadZipFile, ValueError, RuntimeError, OSError, EOFError, zlib.error) as e:
            os.unlink(target)
            fail(f"{expected}: {e}; nothing kept")
    print(target)


if __name__ == "__main__":
    main(sys.argv)
