# PHP Windows Downloader

Download PHP Windows binary, debug symbol pack and development pack from
`https://downloads.php.net/~windows/releases/archives/` and aggregate them
into a single zip archive suitable for CI publishing.

## Usage

```bash
python download_php_windows.py --version 8.4.22 --nts --x64 --output ./dist
python download_php_windows.py --version 8.5.7 --ts  --x64 --debug --output ./dist
```

The output file is named like:

```
dist/php-8.4.22-nts-Win32-vs17-x64-all.zip
dist/php-8.5.7-Win32-vs17-x64-debug-all.zip  # with --debug
```

## Options

| Option | Description |
|--------|-------------|
| `--version` | Full PHP version, e.g. `8.4.22` |
| `--x64` / `--x86` | Target architecture |
| `--ts` / `--nts` | Thread Safe or Non Thread Safe build |
| `--debug` | Also download the debug symbol pack (default: no debug pack) |
| `--output` | Output directory (default: current directory) |
| `--keep-parts` | Keep the individual downloaded zip files |
| `--timeout` | HTTP timeout in seconds (default: 120) |

## GitHub Actions

The repository includes `.github/workflows/build-php-windows.yml`. It uses a
single matrix job, just like [xmake-mirror/python-windows](https://github.com/xmake-mirror/python-windows):

```yaml
strategy:
  matrix:
    version: ["8.4.22", "8.5.7"]
    arch: [x64, x86]
    ts: [ts, nts]
    debug: [debug, nodebug]
```

Each matrix combination builds its own aggregated zip and uploads it directly
to the release named after the PHP version (`${{ matrix.version }}`). All
variants for the same version end up as assets under the same release, e.g.
`8.5.7`:

- `php-8.5.7-Win32-vs17-x64-all.zip`
- `php-8.5.7-Win32-vs17-x64-debug-all.zip`
- `php-8.5.7-nts-Win32-vs17-x86-all.zip`
- ...

### Add a new PHP version

Edit the `version:` list in `.github/workflows/build-php-windows.yml` and push:

```yaml
version: ["8.4.22", "8.5.7", "8.5.8"]   # <-- add here
```

The workflow will automatically build and publish assets to a new release
tagged `8.5.8`.

### Local debugging with act

Test the build matrix locally:

```bash
# The default act image is too old for modern Python; use a current Ubuntu image.
act -j build -P ubuntu-latest=catthehacker/ubuntu:act-latest
```

Run a single matrix combination to save time:

```bash
act -j build \
  -P ubuntu-latest=catthehacker/ubuntu:act-latest \
  --matrix version:8.5.7 \
  --matrix arch:x64 \
  --matrix ts:ts \
  --matrix debug:debug
```

Artifact upload and release creation require a GitHub token. To test the full
workflow, pass a token:

```bash
act -s GITHUB_TOKEN=$(gh auth token) -P ubuntu-latest=catthehacker/ubuntu:act-latest
```

## What is inside the aggregated zip

The script merges the requested official PHP Windows packages:

| Build | Binary URL pattern |
|-------|--------------------|
| TS    | `php-{version}-Win32-vs{x}-{arch}.zip` |
| NTS   | `php-{version}-nts-Win32-vs{x}-{arch}.zip` |

Debug-pack and devel-pack follow the same naming (with `php-debug-pack-` /
`php-devel-pack-` prefix).

The development pack root directory (e.g. `php-8.4.22-devel-vs17-x64/`) is
flattened so that `include/`, `lib/`, `build/` and `script/` sit at the top
level next to `php.exe` and `ext/`.
