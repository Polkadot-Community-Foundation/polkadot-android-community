#!/usr/bin/env python3
"""Refuse an APK that carries a secret value, a mnemonic or a private key, without printing them.

Reads the APK as a zip (whatever bytes come before its first entry), every entry in it,
decompressed, and nested archives two levels deep; the entry names are scanned too. Each of
these is a numbered blob (the APK itself is #0). Archives are read as Python's zipfile reads them,
so one crafted to read differently elsewhere can hide its entries. An archive nested deeper fails
the scan, and so does a nested blob that holds a zip end record and cannot be opened, unless it
does not start like a zip and zipfile rejects it with BadZipFile (binary data can hold an end
record by chance); that blob, and a zip with no end record, are scanned as bytes. The scan fails
on:

- a secret's value. The secrets come as a JSON object in the SECRETS environment variable (the
  job's toJSON(secrets)). Each value is searched as UTF-8, as UTF-16LE and trimmed of surrounding
  whitespace; for a name ending in _BASE64 its decoded bytes are searched too (standard or
  URL-safe alphabet, padded or not). Names given with --public are skipped: their values are in
  the APK by design. A value that, less surrounding spaces, tabs and line breaks, is exactly a
  valid phrase of the pinned wordlist (lower case, single spaces) whose SHA-256 is given with
  --allow-mnemonic-sha256 is not searched either: that public phrase is allowed in the APK as a
  phrase. Values shorter than 8 bytes once trimmed are not searched (they would match by chance).
  For both, only a count is printed, never a name.
- a BIP39 English mnemonic: 12, 15, 18, 21 or 24 consecutive words of the pinned wordlist, in any
  letter case, separated by up to 16 spaces, newlines, commas, semicolons, quotes or brackets
  (a JSON array too), possibly glued to text before or after, whose checksum is valid, in
  single-byte or UTF-16LE text. A window whose words are in wordlist order (the wordlist
  itself), or with more than two repeated words (prose from a small vocabulary), is not a
  phrase.
  Mnemonics whose SHA-256 (lower case, single spaces) is given with --allow-mnemonic-sha256 are
  public phrases and are counted, not refused.
- a PEM or OpenSSH private key block: its BEGIN line, any Proc-Type and DEK-Info lines, a base64
  body of 64 characters or more and its END line, with line breaks raw or escaped (\\n, \\r,
  \\t, as in a JSON or .properties value; \\/ and \\u003d too). Keys whose body's SHA-256 (its
  base64 characters, escapes undone) is given with --allow-key-sha256 are public test keys and
  are counted, not refused. A header on its own, as parsers carry it, is not a key.

It finds values, not intent: a secret transformed in any other way (encrypted, split, re-encoded)
is not found. Findings name the secret (so that it can be rotated) and the blob's number, never
a value, an entry name or the bytes around it; --show-paths prints entry names instead of
numbers, for local use. Any error (an unreadable APK, a malformed SECRETS, a wordlist that does
not match its pin, a decompressed size over the cap) fails the scan.

Usage: scan-apk-secrets.py --wordlist FILE --wordlist-sha256 HEX [--public NAME]...
                           [--allow-mnemonic-sha256 HEX]... [--allow-key-sha256 HEX]...
                           [--show-paths] APK
Exit: 0 clean; 1 a finding; 2 the scan could not run. Side effects: none.
Example: SECRETS="$(...)" scan-apk-secrets.py --wordlist bip39-english-wordlist.txt \\
             --wordlist-sha256 2f5e... --public GOOGLE_OAUTH_ID app.apk
"""

import argparse
import base64
import binascii
import hashlib
import io
import json
import os
import re
import sys
import zipfile

MIN_LEN = 8
MAX_TOTAL = 2 * 1024 ** 3  # decompressed bytes over all entries
MAX_DEPTH = 2  # archives inside the APK, and archives inside those
LENGTHS = (12, 15, 18, 21, 24)


class ScanError(Exception):
    pass


def blobs(data, path, depth, budget):
    """Yield (path, bytes) for data, then each entry's name and contents, recursively."""
    yield path, data
    if depth > 0 and not zipfile.is_zipfile(io.BytesIO(data)):
        return
    # Bytes that only end like an archive (an end record by chance) are scanned as bytes, above; a
    # blob that also starts like one must open.
    strict = depth == 0 or data.startswith(b"PK\x03\x04")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except Exception as e:  # noqa: BLE001 - an archive that cannot be read fails the scan
        if not strict and isinstance(e, zipfile.BadZipFile):
            return
        what = "the APK" if depth == 0 else "a nested archive"
        raise ScanError(f"{what} is not a readable zip ({type(e).__name__})") from e
    if depth > MAX_DEPTH:
        raise ScanError("an archive is nested deeper than the scan reads")
    if depth == 0 and not infos:
        raise ScanError("the APK has no entries")
    for info in infos:
        yield f"{path}!name:{info.filename}", info.filename.encode("utf-8", "surrogateescape")
        if info.is_dir() and info.file_size == 0:
            continue
        budget[0] -= info.file_size
        if budget[0] < 0:
            raise ScanError("the APK decompresses to more than the scan allows")
        try:
            inner = archive.read(info)
        except Exception as e:  # noqa: BLE001 - any failure to read an entry fails the scan
            raise ScanError(f"an entry cannot be read ({type(e).__name__})") from e
        yield from blobs(inner, f"{path}!{info.filename}", depth + 1, budget)


def b64_variants(value):
    compact = "".join(value.split())
    padded = compact + "=" * (-len(compact) % 4)
    out = []
    for decode in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            strict = decode is base64.b64decode
            out.append(decode(padded, validate=True) if strict else decode(padded))
        except (binascii.Error, ValueError):
            pass
    return [d for d in out if len(d) >= MIN_LEN]


def allowed_phrase(value, index, allowed_phrases):
    """Whether value, less surrounding ASCII whitespace, is exactly an allowlisted BIP39 phrase."""
    text = value.strip(" \t\r\n")
    words = text.split(" ")
    # Checked against the wordlist and its checksum before hashing, so that an allow entry exempts
    # a phrase and nothing else, and only in the exact form the allowlist hashes.
    return (len(words) in LENGTHS and all(w in index for w in words)
            and checksum_ok([index[w] for w in words])
            and hashlib.sha256(text.encode("ascii")).hexdigest() in allowed_phrases)


def secret_patterns(secrets, public, allowed_phrases, index):
    """[(name, [patterns])] to search, the public names skipped, the count of values that are an
    allowed public phrase, and the count of short values."""
    patterns, skipped, phrases_skipped, short = [], [], 0, 0
    for name in sorted(secrets):
        value = secrets[name]
        if not isinstance(value, str):
            raise ScanError(f"secret {name} is not a string")
        if name in public:
            skipped.append(name)
            continue
        # The allowlisted phrase is in the APK by design; a value that is exactly that phrase carries
        # nothing the APK may not, and searching for it would refuse every build. Only a count is
        # printed: a name would tie a secret to a public value in a public log. Any other value, a
        # real mnemonic included, is still searched.
        if allowed_phrase(value, index, allowed_phrases):
            phrases_skipped += 1
            continue
        pats = []
        if len(value.strip().encode("utf-8")) >= MIN_LEN:
            for text in dict.fromkeys((value, value.strip())):
                pats += [text.encode("utf-8"), text.encode("utf-16-le")]
        if name.endswith("_BASE64"):
            decoded = b64_variants(value)
            if not decoded:
                print(f"note: {name} does not decode as base64; searched as text only")
            pats += decoded
        if not pats:
            short += 1
            continue
        patterns.append((name, list(dict.fromkeys(pats))))
    return patterns, skipped, phrases_skipped, short


def load_wordlist(path, pin):
    with open(path, "rb") as f:
        data = f.read()
    if hashlib.sha256(data).hexdigest() != pin:
        raise ScanError("the wordlist does not match its pinned sha256")
    words = data.decode("ascii").split("\n")[:-1]
    if len(words) != 2048 or len(set(words)) != 2048:
        raise ScanError("the wordlist does not have 2048 distinct words")
    return {w: i for i, w in enumerate(words)}


def checksum_ok(indices):
    bits = "".join(f"{i:011b}" for i in indices)
    cs = len(bits) // 33
    entropy = int(bits[:-cs], 2).to_bytes((len(bits) - cs) // 8, "big")
    return hashlib.sha256(entropy).digest()[0] >> (8 - cs) == int(bits[-cs:], 2)


# Candidate runs: 12 or more letter tokens of 3-8 letters (the end ones may be glued to longer
# text), separated by runs of up to 16 spaces, newlines, commas, semicolons, quotes or brackets.
# The letter and separator classes do not overlap, so a match cannot backtrack into a blow-up.
RUN = re.compile(r"(?:[a-z]{3,8}[\s,;\"'\[\]]{1,16}){11,}[a-z]{3,8}")
TOKEN = re.compile(r"[a-z]+")


def glued(token, index, end):
    """The wordlist word that token ends with (end=True) or starts with, longest first, if any."""
    for k in range(min(8, len(token)), 2, -1):
        part = token[-k:] if end else token[:k]
        if part in index:
            return index[part]
    return None


def phrases(run):
    """Yield the windows of run (word indices) that are valid mnemonics."""
    for n in LENGTHS:
        for start in range(len(run) - n + 1):
            window = run[start:start + n]
            if all(a < b for a, b in zip(window, window[1:])):
                continue  # a slice of the wordlist itself
            # A generated phrase repeats a word rarely and more than twice almost never; prose
            # made of a few words repeats them all the time, and one window in sixteen has a valid
            # checksum.
            if len(set(window)) < n - 2:
                continue
            if checksum_ok(window):
                yield window


def mnemonics(text, index):
    """Yield the SHA-256 of each valid phrase in text (already lower case)."""
    for m in RUN.finditer(text):
        run = []
        for t in TOKEN.findall(m.group(0)) + [None]:
            if t is not None and t in index:
                run.append(index[t])
                continue
            # A token that is not a word may be a phrase's last word glued to the text after it,
            # or its first word glued to the text before it.
            head = glued(t, index, end=False) if t else None
            for window in phrases(run + ([head] if head is not None else [])):
                yield hashlib.sha256(" ".join(WORDS[i] for i in window).encode()).hexdigest()
            tail = glued(t, index, end=True) if t else None
            run = [tail] if tail is not None else []


# A PEM or OpenSSH private key block: the BEGIN line, any Proc-Type and DEK-Info lines, a body of 64
# or more base64 characters and the matching END line. Line breaks may be raw or escaped as in a
# JSON or .properties value, and JSON may escape / and =. A header value allows only letters,
# digits, commas and dashes and is followed by a line break, and the body matches no dash, so a
# match cannot swallow another block's lines and its time stays linear in the input. Written with
# [ ] so that this file holds no PEM header itself.
_BREAK = r"(?:\s|\\[nrt])"
_B64 = r"(?:[A-Za-z0-9+/=]|\\/|\\u003[dD])"
KEY_BLOCK = re.compile(
    r"-----BEGIN[ ]((?:[A-Z0-9]+ )*)PRIVATE[ ]KEY-----"
    r"(?:" + _BREAK + r"*(?:Proc-Type|DEK-Info):[ \t]*[A-Za-z0-9,-]+(?=\s|\\[nrt]))*"
    r"((?:" + _B64 + r"|" + _BREAK + r"){64,}?)"
    r"-----END[ ]\1PRIVATE[ ]KEY-----")


def key_blocks(text):
    """Yield the SHA-256 of each private key block's body (its base64, escapes undone) in text."""
    for m in KEY_BLOCK.finditer(text):
        body = re.sub(r"\\u003[dD]", "=", m.group(2)).replace("\\/", "/")
        body = re.sub(r"\\[nrt]|[^A-Za-z0-9+/=]", "", body)
        if len(body) >= 64:
            yield hashlib.sha256(body.encode("ascii")).hexdigest()


WORDS = []


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--wordlist", required=True)
    ap.add_argument("--wordlist-sha256", required=True)
    ap.add_argument("--public", action="append", default=[])
    ap.add_argument("--allow-mnemonic-sha256", action="append", default=[])
    ap.add_argument("--allow-key-sha256", action="append", default=[])
    ap.add_argument("--show-paths", action="store_true")
    ap.add_argument("apk")
    args = ap.parse_args()

    try:
        secrets = json.loads(os.environ["SECRETS"])
    except (KeyError, json.JSONDecodeError) as e:
        raise ScanError("SECRETS is missing or is not JSON") from e
    if not isinstance(secrets, dict) or not secrets:
        raise ScanError("SECRETS is not a non-empty JSON object")
    allowed = set(args.allow_mnemonic_sha256)
    allowed_keys = set(args.allow_key_sha256)
    index = load_wordlist(args.wordlist, args.wordlist_sha256)
    WORDS.extend(sorted(index, key=index.get))
    patterns, skipped, phrases_skipped, short = secret_patterns(secrets, set(args.public), allowed, index)

    with open(args.apk, "rb") as f:
        apk = f.read()
    findings, allowed_seen, keys_seen, count = [], 0, 0, 0
    for number, (path, data) in enumerate(blobs(apk, os.path.basename(args.apk), 0, [MAX_TOTAL])):
        count += 1
        where = path if args.show_paths else f"blob #{number}"
        for name, pats in patterns:
            if any(p in data for p in pats):
                findings.append(f"secret {name} in {where}")
        views = [data.decode("latin-1")]
        for offset in (0, 1):
            views.append(data[offset:].decode("utf-16-le", errors="replace"))
        for view in views:
            for digest in key_blocks(view):
                if digest in allowed_keys:
                    keys_seen += 1
                else:
                    findings.append(f"a private key in {where}")
            for digest in mnemonics(view.lower(), index):
                if digest in allowed:
                    allowed_seen += 1
                else:
                    findings.append(f"a BIP39 mnemonic in {where}")

    print(f"scanned {count} blobs for {len(patterns)} secrets, BIP39 mnemonics and private keys; "
          f"public by design, not searched: {', '.join(skipped) or 'none'}; "
          f"{phrases_skipped} value(s) that are an allowed public phrase not searched; "
          f"{short} value(s) under {MIN_LEN} bytes not searched; "
          f"{allowed_seen} allowed public phrase(s); {keys_seen} allowed public test key(s)")
    for line in sorted(set(findings)):
        print(f"::error::{line}")
    return 1 if findings else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ScanError as e:
        print(f"::error::scan failed: {e}")
        sys.exit(2)
    except OSError as e:
        print(f"::error::scan failed: {e.strerror}")
        sys.exit(2)
    except Exception as e:  # noqa: BLE001 - fail closed, naming only the error's type
        print(f"::error::scan failed ({type(e).__name__})")
        sys.exit(2)
