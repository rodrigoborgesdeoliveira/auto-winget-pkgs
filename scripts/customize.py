"""Apply a package's installer overrides to a fresh Komac output directory."""

import argparse
from copy import deepcopy
from pathlib import Path

from ruamel.yaml import YAML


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


def customize(output, config):
    yaml = YAML()
    yaml.preserve_quotes = True
    rules = yaml.load(config)
    if set(rules) != {"installer"}:
        raise ValueError("Expected only installer overrides")
    overrides = rules["installer"]
    if not overrides or set(overrides) - {"remove", "set", "matrix"}:
        raise ValueError("Expected remove, set or matrix installer overrides")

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
    yaml.dump(manifest, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    customize(args.output, args.config)
