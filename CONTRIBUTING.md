# Contributing to OpDash

Bug reports, documentation fixes and pull requests are welcome. For a bug,
include your OpDash version, operating system, desktop environment, steps to
reproduce, expected behavior and what happened. Use fictional workspaces
and remove credentials, private paths, hostnames and request contents from
any examples or screenshots.

## Find the code

The first version of [src/](src/) contains the files shipped in
[`opdash-1.0.0.tar.gz`](https://github.com/Saline-Solutions/OpDash/releases/tag/v1.0.0).
The original v1.0.0 tag predates the source import. Use the release asset for
that exact version and branch from `main` for new work.

| Area | Start here |
| --- | --- |
| GNOME window and request review | [gnome_inbox.py](src/gnome_inbox.py) |
| Local and SSH queue operations | [desktop_remote.py](src/desktop_remote.py) |
| Agent CLI and MCP server | [opdash_agent.py](src/opdash_agent.py) |
| Workstation scripts and run history | [catalog.py](src/catalog.py) |
| Dashboard | [native_dashboard.py](src/native_dashboard.py) |
| Updates | [desktop_update.py](src/desktop_update.py) |
| Offline help | [user-guide.md](src/user-guide.md) |

## Run the desktop app

Use a disposable desktop account on Ubuntu 24.04 LTS with GNOME.
Check the [system requirements](src/README.md#install-opdash-100).
The checkout uses the signed-in account’s OpDash settings and data.
Run this command from the repository root without sudo.

```sh
/usr/bin/python3 src/gnome_inbox.py
```

For an offline walkthrough, cancel connection setup and follow
[Try it without an agent](README.md#try-it-without-an-agent). Check that
the example prints its greeting and appears in **Run history**. Use test
accounts and harmless requests for changes involving queues or SSH.

## Build a local package

From the repository root, create a fresh output folder.

```sh
mkdir -p build
```

```sh
/usr/bin/python3 src/package-desktop.py 1.0.1-alpha.1 build
```

The example version identifies a local development build. The packager writes
`build/opdash-1.0.1-alpha.1.tar.gz` and `build/opdash-latest.json`.
It refuses to overwrite an existing archive. Choose a new version or empty
output directory for the next build. If you add a runtime file, check both
the [package list](src/package-desktop.py) and [installer](src/install.sh).

## Submit a change

Fork the repository, create a branch from `main` and keep each pull request
focused on one change. Describe the user-visible result, what you checked
and anything you could not verify. Include updated help for changed workflows.
Leave generated packages and local settings out of the pull request.
