"""Apply a package's manifest overrides to a fresh Komac output directory."""

import argparse
import re
import xml.etree.ElementTree as ET
from copy import deepcopy
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import LiteralScalarString


def expand_matrix(installers, matrix):
    if len(installers) != 1:
        raise ValueError("Installer matrix requires exactly one source installer")
    source = installers[0]
    if not source.get("InstallerUrl") or not source.get("InstallerSha256"):
        raise ValueError("Missing installer URL or SHA256")
    if set(matrix) != {"architectures", "scopes"}:
        raise ValueError("Expected architectures and scopes in matrix")

    architectures = matrix["architectures"]
    scopes = matrix["scopes"]
    if not isinstance(architectures, list) or not isinstance(scopes, list):
        raise ValueError("Architectures and scopes must be lists")
    if not architectures or not scopes:
        raise ValueError("Empty installer matrix")

    expanded = []
    seen = set()
    for architecture in architectures:
        for scope in scopes:
            if scope.get("Scope") not in ("user", "machine"):
                raise ValueError("Invalid installer scope")
            if {"Architecture", "InstallerUrl", "InstallerSha256"} & scope.keys():
                raise ValueError("Scope cannot override the architecture or download")
            pair = (architecture, scope["Scope"])
            if pair in seen:
                raise ValueError(f"Duplicate installer: {pair}")
            seen.add(pair)
            entry = deepcopy(source)
            entry["Architecture"] = architecture
            entry.update(deepcopy(scope))
            expanded.append(entry)
    return expanded


class ChangelogText(HTMLParser):
    """Keep headings, paragraphs and list items on separate lines."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.parts.append("\n- ")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "br"}:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return "\n".join(line.strip() for line in "".join(self.parts).splitlines() if line.strip())


def truncate_notes(notes):
    limit = 10_000
    if len(notes) <= limit:
        return notes

    # Include a bullet ending exactly at the limit, but drop orphan headings.
    complete, _, _ = notes[:limit + 1].rpartition("\n")
    lines = complete.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith("- "):
            return "\n".join(lines[:index + 1])
    return complete or notes[:limit].rstrip()


def obsidian_notes(version):
    with urlopen("https://obsidian.md/changelog.xml", timeout=15) as response:
        feed = ET.parse(response)

    # Public titles may omit the patch version. The permalink includes it.
    pattern = rf"https://obsidian\.md/changelog/\d{{4}}-\d{{2}}-\d{{2}}-desktop-v{re.escape(str(version))}/"
    candidates = []
    for entry in feed.findall("{http://www.w3.org/2005/Atom}entry"):
        link = entry.find("{*}link")
        if link is None or not re.fullmatch(pattern, link.get("href", "")):
            continue
        parser = ChangelogText()
        parser.feed(entry.findtext("{*}content") or "")
        parser.close()
        notes = parser.text()
        if notes:
            public = "(Public)" in (entry.findtext("{*}title") or "")
            candidates.append((public, link.get("href"), notes))
    if candidates:
        _, url, notes = max(candidates)
        return url, truncate_notes(notes)
    return None


def update_release_notes(yaml, directory, identifier, version):
    path = directory / f"{identifier}.locale.en-US.yaml"
    locale = yaml.load(path)
    if (locale["PackageIdentifier"] != identifier or locale["PackageVersion"] != version
            or locale["ManifestType"] != "defaultLocale" or locale["PackageLocale"] != "en-US"):
        raise ValueError(f"Unexpected default locale manifest for {identifier}")

    try:
        result = obsidian_notes(version)
    except (OSError, ET.ParseError, HTTPException) as error:
        print(f"::warning::Could not load Obsidian changelog ({error}). Keeping Komac notes.")
        return
    if not result:
        print("::warning::No matching desktop notes. Keeping Komac notes.")
        return

    url, notes = result
    locale["ReleaseNotes"] = LiteralScalarString(notes)
    locale["ReleaseNotesUrl"] = url
    yaml.dump(locale, path)


def customize(output, config):
    yaml = YAML()
    yaml.preserve_quotes = True
    rules = yaml.load(config)
    if "installer" not in rules or set(rules) - {"installer", "defaultLocale"}:
        raise ValueError("Expected installer and optional defaultLocale overrides")
    if "defaultLocale" in rules and rules["defaultLocale"] != {"releaseNotes": "obsidian"}:
        raise ValueError("Unknown defaultLocale override")
    overrides = rules["installer"]
    if not overrides or set(overrides) - {"remove", "set", "matrix"}:
        raise ValueError("Expected remove, set or matrix manifest overrides")

    files = list(output.rglob("*.installer.yaml"))
    if len(files) != 1:
        raise ValueError(f"Expected one installer manifest, found {len(files)}")
    path = files[0]
    manifest = yaml.load(path)
    if manifest["PackageIdentifier"] != config.stem or manifest["ManifestType"] != "installer":
        raise ValueError(f"Unexpected manifest for {config.stem}")

    remove = overrides.get("remove", [])
    updates = overrides.get("set", {})
    if not isinstance(remove, list) or not isinstance(updates, dict):
        raise ValueError("Expected a remove list and a set mapping")
    for key in remove:
        manifest.pop(key, None)
    manifest.update(updates)
    if "matrix" in overrides:
        manifest["Installers"] = expand_matrix(manifest["Installers"], overrides["matrix"])
    if "defaultLocale" in rules:
        update_release_notes(yaml, path.parent, config.stem, manifest["PackageVersion"])
    yaml.dump(manifest, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    customize(args.output, args.config)
