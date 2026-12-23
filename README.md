This repository contains a strategy to release winget packages every time the RSS feed gets updated.

It is composed of an n8n instance and a GitHub Action.
- The n8n workflow defined in [Release WinGet packages.json](./Release%20WinGet%20packages.json) can be imported into an n8n instance, defined by the [docker-compose.yml](./docker-compose.yml).
- The [GitHub action](.github/workflows/release-winget-pkg.yml) can attempt a release of any existing package by manually triggering it or by calling it via the GitHub API. See the `inputs` for reference.

## Package overrides

Packages without a matching override still use `michidk/winget-updater@v1.1.7`.
To customize a package, add `packages/<PackageIdentifier>.yaml` with the exact
identifier used by n8n. No changes to the workflow inputs are needed.

For configured packages, the release job resolves the version from the latest
GitHub release unless a version is supplied. It expands `{VERSION}` in the URL,
runs Komac 2.17.2 with `--output` and `--exit`, applies the configured overrides,
then submits the full manifest directory with `komac submit --yes`.

The `installer` section supports three optional operations, applied in order.

- `remove` lists top-level installer manifest fields to delete. Missing fields are ignored.
- `set` maps top-level fields to replacement values. Nested values are replaced in full.
- `matrix` expands one source installer into every combination of `architectures`
  and `scopes`. Each scope mapping overrides fields on a copy of the source.
  Use this only when the same download supports every combination. The job stops
  before submission if Komac generates zero or multiple source entries.

See [Obsidian's configuration](packages/Obsidian.Obsidian.yaml) for a matrix.
For a package that only needs field corrections, omit the matrix.

```yaml
installer:
  remove: [InstallerLocale]
  set:
    UpgradeBehavior: install
```

### Obsidian release notes

The Obsidian configuration also sets `defaultLocale.releaseNotes` to `obsidian`.
This replaces `ReleaseNotes` and `ReleaseNotesUrl` in the English default locale
using the [Obsidian Atom feed](https://obsidian.md/changelog.xml). Desktop
permalinks include the exact patch version even when the title omits it.

The script prefers public desktop notes and falls back to early access for the
same version. It converts HTML to plain text and trims long notes at the last
complete bullet within WinGet's 10,000-character limit. The changelog link
stays in `ReleaseNotesUrl`. If the feed is unavailable or no entry matches,
the workflow warns and keeps both fields from Komac.

## Testing overrides locally

Run these commands in a Python virtual environment from the repository root.

```sh
python3 -m pip install -r scripts/requirements.txt
python3 -m unittest discover -s tests -v
```

The Obsidian regression test transforms the installer from
[PR #514707](https://github.com/microsoft/winget-pkgs/pull/514707)
and compares the parsed YAML with [PR #514718](https://github.com/microsoft/winget-pkgs/pull/514718).
Generator comments and formatting are excluded from the comparison.
The tests run offline and do not submit pull requests.
