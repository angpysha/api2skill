#!/usr/bin/env python3
"""Build one platform wheel that wraps a Native AOT `dotnet publish` output.

    uv run --no-project --with packaging python scripts/build_wheel.py \
        --rid osx-arm64 --publish-dir out/osx-arm64 --version 0.8.0-pre3 --out dist

Wheel layout:
    api2skill/__init__.py, api2skill/__main__.py   (shim from pypi/api2skill)
    api2skill/bin/...                              (publish output: binary + templates/)
    api2skill-<ver>.dist-info/...

The platform tag is read from the binary itself (max GLIBC_2.x symbol on Linux,
LC_BUILD_VERSION minos on macOS), so uv only picks a wheel the host can run.
No sdist is published: on an unsupported platform uv fails with "no matching
distribution" instead of trying to build from source.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import re
import struct
import sys
import zipfile
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).resolve().parent.parent
SHIM_DIR = ROOT / "pypi" / "api2skill"
NAME = "api2skill"
SUMMARY = (
    "Turn an OpenAPI/Swagger document into a Claude Agent Skill "
    "(Native AOT build, no .NET runtime needed)."
)
# Debug side files that AOT publish can leave next to the binary.
EXCLUDE_SUFFIXES = (".pdb", ".dbg", ".dwarf")


def glibc_tag(binary: Path, arch: str) -> str:
    versions = {
        tuple(int(p) for p in m.group(1).split(b"."))
        for m in re.finditer(rb"GLIBC_(2\.\d+(?:\.\d+)?)", binary.read_bytes())
    }
    if not versions:
        sys.exit(f"{binary}: no GLIBC_ version symbols; is this a glibc ELF binary?")
    major, minor = max(versions)[:2]
    return f"manylinux_{major}_{minor}_{arch}"


def macos_tag(binary: Path, arch: str) -> str:
    data = binary.read_bytes()
    magic, _cpu, _sub, _ftype, ncmds, _size, _flags = struct.unpack_from("<7I", data, 0)
    if magic != 0xFEEDFACF:
        sys.exit(f"{binary}: not a 64-bit little-endian Mach-O binary")
    offset = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, offset)
        if cmd == 0x32:  # LC_BUILD_VERSION
            _platform, minos = struct.unpack_from("<2I", data, offset + 8)
            major, minor = minos >> 16, (minos >> 8) & 0xFF
            # Wheel tags for macOS 11+ use minor 0 (minor releases are compatible).
            if major >= 11:
                minor = 0
            return f"macosx_{major}_{minor}_{arch}"
        offset += cmdsize
    sys.exit(f"{binary}: no LC_BUILD_VERSION load command")


def platform_tag(rid: str, binary: Path) -> str:
    match rid:
        case "win-x64":
            return "win_amd64"
        case "win-arm64":
            return "win_arm64"
        case "osx-arm64":
            return macos_tag(binary, "arm64")
        case "osx-x64":
            return macos_tag(binary, "x86_64")
        case "linux-x64":
            return glibc_tag(binary, "x86_64")
        case "linux-arm64":
            return glibc_tag(binary, "aarch64")
    sys.exit(f"unsupported RID: {rid}")


def metadata(version: str, readme: str) -> str:
    return "\n".join(
        [
            "Metadata-Version: 2.1",
            f"Name: {NAME}",
            f"Version: {version}",
            f"Summary: {SUMMARY}",
            "Home-page: https://github.com/angpysha/api2skill",
            "Author: angpysha",
            "License: MIT",
            "Project-URL: Source, https://github.com/angpysha/api2skill",
            "Keywords: openapi,swagger,claude,claude-agent-skill,codegen,cli",
            "Classifier: Environment :: Console",
            "Classifier: License :: OSI Approved :: MIT License",
            "Classifier: Programming Language :: Python :: 3",
            "Classifier: Topic :: Software Development :: Code Generators",
            "Requires-Python: >=3.8",
            "Description-Content-Type: text/markdown",
            "",
            readme,
        ]
    )


class WheelWriter:
    def __init__(self, path: Path) -> None:
        self.zip = zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED)
        self.records: list[str] = []

    def add(self, arcname: str, data: bytes, executable: bool = False) -> None:
        info = zipfile.ZipInfo(arcname, date_time=(2020, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        # Unix mode in the high 16 bits; installers restore the exec bit from it.
        info.external_attr = (0o100755 if executable else 0o100644) << 16
        self.zip.writestr(info, data)
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        self.records.append(f"{arcname},sha256={digest.decode()},{len(data)}")

    def close(self, record_name: str) -> None:
        self.records.append(f"{record_name},,")
        info = zipfile.ZipInfo(record_name, date_time=(2020, 1, 1, 0, 0, 0))
        info.external_attr = 0o100644 << 16
        self.zip.writestr(info, "\n".join(self.records) + "\n")
        self.zip.close()


def build(rid: str, publish_dir: Path, raw_version: str, out_dir: Path) -> Path:
    exe_name = "api2skill.exe" if rid.startswith("win-") else "api2skill"
    binary = publish_dir / exe_name
    if not binary.is_file():
        sys.exit(f"{binary} not found; run dotnet publish -r {rid} -p:PublishAot=true first")
    if not (publish_dir / "templates").is_dir():
        sys.exit(f"{publish_dir}/templates missing; install-creator would break")

    version = str(Version(raw_version.lstrip("v")))  # 0.8.0-pre3 -> 0.8.0rc3
    tag = f"py3-none-{platform_tag(rid, binary)}"
    out_dir.mkdir(parents=True, exist_ok=True)
    wheel_path = out_dir / f"{NAME}-{version}-{tag}.whl"
    dist_info = f"{NAME}-{version}.dist-info"

    w = WheelWriter(wheel_path)
    for shim in sorted(SHIM_DIR.glob("*.py")):
        w.add(f"{NAME}/{shim.name}", shim.read_bytes())
    for file in sorted(p for p in publish_dir.rglob("*") if p.is_file()):
        rel = file.relative_to(publish_dir)
        if file.suffix in EXCLUDE_SUFFIXES or any(part.endswith(".dSYM") for part in rel.parts):
            continue
        w.add(f"{NAME}/bin/{rel.as_posix()}", file.read_bytes(), executable=file == binary)

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    w.add(f"{dist_info}/METADATA", metadata(version, readme).encode())
    w.add(
        f"{dist_info}/WHEEL",
        (
            "Wheel-Version: 1.0\n"
            "Generator: api2skill build_wheel.py\n"
            "Root-Is-Purelib: false\n"
            f"Tag: {tag}\n"
        ).encode(),
    )
    w.add(
        f"{dist_info}/entry_points.txt",
        b"[console_scripts]\napi2skill = api2skill.__main__:main\n",
    )
    w.add(f"{dist_info}/licenses/LICENSE", (ROOT / "LICENSE").read_bytes())
    w.close(f"{dist_info}/RECORD")
    return wheel_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rid", required=True)
    parser.add_argument("--publish-dir", required=True, type=Path)
    parser.add_argument("--version", required=True, help="e.g. 0.8.0-pre3 or v0.8.0")
    parser.add_argument("--out", default=Path("dist"), type=Path)
    args = parser.parse_args()
    print(build(args.rid, args.publish_dir, args.version, args.out))


if __name__ == "__main__":
    main()
