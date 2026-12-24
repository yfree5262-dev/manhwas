#!/usr/bin/env python3
"""Publica los APK/JAR/iconos compilados y genera los índices compatibles con
Mihon (formato moderno protobuf/JSON) y Suwayomi/Mihon antiguo (index.min.json).

Uso (invocado por .github/workflows/build_push.yml):
  python3 .github/scripts/publish-repo.py \
      --source-root . --dest repo \
      --signing-cert signing-cert.der \
      --base-url https://<usuario>.github.io/<repositorio>
"""

import argparse
import base64
import gzip
import hashlib
import html
import json
import shutil
import sys
import zipfile
from pathlib import Path

CONTENT_WARNINGS = {
    0: "CONTENT_WARNING_UNSPECIFIED",
    1: "CONTENT_WARNING_SAFE",
    2: "CONTENT_WARNING_MIXED",
    3: "CONTENT_WARNING_NSFW",
}

ICON_CANDIDATES = (
    "res/mipmap-xxxhdpi/ic_launcher.png",
    "res/mipmap-xxhdpi/ic_launcher.png",
    "res/mipmap-xhdpi/ic_launcher.png",
    "res/mipmap-hdpi/ic_launcher.png",
    "res/mipmap-mdpi/ic_launcher.png",
    "res/drawable-xxxhdpi/ic_launcher.png",
    "res/drawable/ic_launcher.png",
)

# PNG transparente de 1x1 como respaldo si la extensión no trae icono
FALLBACK_ICON = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


# --- Codificador protobuf mínimo (sin dependencias) según .github/scripts/index.proto ---

def varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def field_str(number: int, value: str) -> bytes:
    data = value.encode("utf-8")
    return varint((number << 3) | 2) + varint(len(data)) + data


def field_int(number: int, value: int) -> bytes:
    return varint((number << 3) | 0) + varint(value)


def field_msg(number: int, payload: bytes) -> bytes:
    return varint((number << 3) | 2) + varint(len(payload)) + payload


def encode_index_pb(store: dict) -> bytes:
    contact = field_str(1, store["contact"]["website"])
    if store["contact"].get("discord"):
        contact += field_str(2, store["contact"]["discord"])

    ext_list = b""
    for ext in store["extensionList"]["extensions"]:
        resources = (
            field_str(1, ext["resources"]["apkUrl"])
            + field_str(2, ext["resources"]["iconUrl"])
            + field_str(501, ext["resources"].get("jarUrl", ""))
        )
        source_msgs = b""
        for src in ext["sources"]:
            msg = (
                field_int(1, int(src["id"]))
                + field_str(2, src["name"])
                + field_str(3, src["language"])
                + field_str(4, src.get("homeUrl", ""))
            )
            for mirror in src.get("mirrorUrls", []):
                msg += field_str(5, mirror)
            source_msgs += field_msg(8, msg)

        ext_list += field_msg(
            1,
            field_str(1, ext["name"])
            + field_str(2, ext["packageName"])
            + field_msg(3, resources)
            + field_str(4, ext["extensionLib"])
            + field_int(5, int(ext["versionCode"]))
            + field_str(6, ext["versionName"])
            + field_int(7, CONTENT_WARNINGS_INV[ext["contentWarning"]])
            + source_msgs,
        )

    return (
        field_str(1, store["name"])
        + field_str(2, store["badgeLabel"])
        + field_str(3, store["signingKey"])
        + field_msg(4, contact)
        + field_str(5, store["iconUrl"])
        + field_msg(101, ext_list)
    )


CONTENT_WARNINGS_INV = {v: k for k, v in CONTENT_WARNINGS.items()}


def extract_icon(apk: Path, source_root: Path, dest_icon: Path) -> None:
    data = None
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        for candidate in ICON_CANDIDATES:
            if candidate in names:
                data = zf.read(candidate)
                break
    if data is None:
        generic = source_root / "core/src/main/res/mipmap-xxxhdpi/ic_launcher.png"
        data = generic.read_bytes() if generic.exists() else FALLBACK_ICON
    dest_icon.write_bytes(data)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--signing-cert", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--repo-name", default="Mis extensiones")
    parser.add_argument("--badge", default="EXT")
    parser.add_argument("--website", default=None)
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    website = args.website or base_url
    # Huella aceptada por Mihon: SHA-256 del certificado X.509 en DER
    signing_key = hashlib.sha256(args.signing_cert.read_bytes()).hexdigest()

    for subdir in ("apk", "jar", "icon"):
        (args.dest / subdir).mkdir(parents=True, exist_ok=True)
    (args.dest / ".nojekyll").write_text("", encoding="utf-8")

    info_files = sorted(args.source_root.glob("**/keiyoushi-source-info.json"))
    if not info_files:
        sys.exit("::error::No se encontraron archivos keiyoushi-source-info.json (¿falló assembleRelease?)")

    keep = {"apk": set(), "jar": set(), "icon": set()}
    legacy_entries = []
    modern_extensions = []

    for info_file in info_files:
        info = json.loads(info_file.read_text(encoding="utf-8"))
        apk_dir = info_file.parent / "outputs/apk/release"
        jar_dir = info_file.parent / "outputs/jar/release"
        apks = sorted(apk_dir.glob("*.apk"))
        if not apks:
            sys.exit(f"::error::{info['packageName']}: sin APK firmado en {apk_dir}")
        apk = apks[0]
        jar = next(iter(sorted(jar_dir.glob("*.jar"))), None)
        pkg = info["packageName"]

        apk_name = apk.name
        shutil.copy2(apk, args.dest / "apk" / apk_name)
        keep["apk"].add(apk_name)

        jar_name = ""
        if jar is not None:
            jar_name = jar.name
            shutil.copy2(jar, args.dest / "jar" / jar_name)
            keep["jar"].add(jar_name)

        icon_name = f"{pkg}.png"
        extract_icon(apk, args.source_root, args.dest / "icon" / icon_name)
        keep["icon"].add(icon_name)

        sources = info.get("sources", [])
        lang = (
            info["module"].split("/")[0]
            if "/" in info.get("module", "")
            else (sources[0]["lang"] if sources else "all")
        )
        code = int(info["versionCode"])
        version = info["versionName"]
        lib_version = info["extensionLib"]
        warning = int(info.get("contentWarning", 1))
        warning_name = CONTENT_WARNINGS.get(warning, "CONTENT_WARNING_UNSPECIFIED")
        name = info["name"]

        apk_url = f"{base_url}/apk/{apk_name}"
        icon_url = f"{base_url}/icon/{icon_name}"
        jar_url = f"{base_url}/jar/{jar_name}" if jar_name else ""

        modern_sources = [
            {
                "id": int(src["id"]),
                "name": src["name"],
                "language": src["lang"],
                "homeUrl": src.get("baseUrl", ""),
                "mirrorUrls": src.get("mirrorUrls", []),
            }
            for src in sources
        ]

        legacy_entries.append(
            {
                "name": name,
                "pkg": pkg,
                "apk": apk_name,
                "lang": lang,
                "code": code,
                "version": version,
                "nsfw": 1 if warning == 3 else 0,
                "sources": [
                    {
                        "id": int(src["id"]),
                        "name": src["name"],
                        "lang": src["lang"],
                        "baseUrl": src.get("baseUrl", ""),
                    }
                    for src in sources
                ],
            }
        )

        resources = {"apkUrl": apk_url, "iconUrl": icon_url}
        if jar_url:
            resources["jarUrl"] = jar_url
        modern_extensions.append(
            {
                "name": name,
                "packageName": pkg,
                "resources": resources,
                "extensionLib": lib_version,
                "versionCode": code,
                "versionName": version,
                "contentWarning": warning_name,
                "sources": modern_sources,
            }
        )

    legacy_entries.sort(key=lambda e: e["pkg"])
    modern_extensions.sort(key=lambda e: e["packageName"])

    # Elimina artefactos de extensiones que ya no existen en la rama fuente
    for subdir in ("apk", "jar", "icon"):
        for path in (args.dest / subdir).iterdir():
            if path.is_file() and path.name not in keep[subdir]:
                path.unlink()

    store = {
        "name": args.repo_name,
        "badgeLabel": args.badge,
        "signingKey": signing_key,
        "contact": {"website": website},
        "iconUrl": f"{base_url}/icon/Default.png",
        "extensionList": {"extensions": modern_extensions},
    }
    default_icon = args.dest / "icon/Default.png"
    if not default_icon.exists():
        default_icon.write_bytes(FALLBACK_ICON)

    (args.dest / "index.min.json").write_text(
        json.dumps(legacy_entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.dest / "index.json").write_text(
        json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.dest / "index.pb").write_bytes(
        gzip.compress(encode_index_pb(store), mtime=0)
    )
    (args.dest / "repo.json").write_text(
        json.dumps(
            {
                "index_v2": f"{base_url}/index.pb",
                "meta": {
                    "name": args.repo_name,
                    "shortName": args.badge,
                    "website": website,
                    "signingKeyFingerprint": signing_key,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    lines = [
        "<!DOCTYPE html><html><head><meta charset='UTF-8'><title>Extensiones</title></head><body><pre>"
    ]
    for entry in legacy_entries:
        lines.append(
            f"<a href='{html.escape(apk_url_of(base_url, entry['apk']))}'>"
            f"{html.escape('Tachiyomi: ' + entry['name'])}</a>"
        )
    lines.append("</pre></body></html>\n")
    (args.dest / "index.html").write_text("\n".join(lines), encoding="utf-8")

    print(f"Publicadas {len(legacy_entries)} extensiones en {args.dest}")
    print(f"Huella de firma: {signing_key}")


def apk_url_of(base_url: str, apk_name: str) -> str:
    return f"{base_url}/apk/{apk_name}"


if __name__ == "__main__":
    main()
