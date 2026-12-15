# OpDash 1.0.0 for Ubuntu GNOME

OpDash helps you review agent requests, run scripts on your workstation and
check workspace activity. You can use local scripts offline. For agent
questions and manual tasks, install the included agent tools on the queue
account. Script approvals use a separately installed sudo-inbox 0.2.0 backend.

## Install

Use the [installation and recovery guide](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#install-opdash-100).
Download both attached files from [this release](https://github.com/Saline-Solutions/OpDash/releases/tag/v1.0.0).
The two automatic source archives contain distribution documentation only.

| Asset | SHA-256 |
| --- | --- |
| `opdash-1.0.0.tar.gz` | `24aaa99b567a811355af6c472e1a992251ce287bb5c9cc32de8ad92eae47104e` |
| `opdash-latest.json` | `2f62b132c400170f24d1c60c6e325d600aa8abe1e772e6be8724b2cd1c1cceda` |

Keep a verified archive and a backup of your settings and data. Install as
your desktop user. Open OpDash from Activities and press **F1** for the
offline guide. In **Settings → Updates**, choose **GitHub update source…**
and save `Saline-Solutions/OpDash` for future stable releases.
**Check for updates** asks before installing. Automatic checks are optional.

## What to expect

- **Agent inbox** supports local and SSH queues. Check the target account
  before acting. If a session ends unexpectedly, check the recorded result
  and actual effects before retrying.
- **Scripts** can receive Bash files published through the agent tools.
  Review the source before running it on your workstation.
- **Dashboard** shows snapshots from selected sources. Task registers
  require explicit records. Check timestamps before relying on a status.

## Compatibility and licensing

The target is Ubuntu 24.04 LTS on GNOME. Test coverage includes a headless
GNOME 46 Wayland session on Ubuntu 24.04.5 amd64. Physical hardware, full
desktop login, SSH between separate devices, screen reader operation and
graphical SFTP browsing remain unverified. You can enter a destination path
manually when sending files.

OpDash is distributed under the [Apache License 2.0](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/LICENSE).
The app archive includes readable source, the installer and build script.
Ubuntu system utilities, Python, GTK, PyGObject, OpenSSH, terminal software,
Git, GitHub CLI and the optional [sudo-inbox backend](https://github.com/dominikamann/sudo-inbox/tree/v0.2.0)
are supplied separately under their respective licenses.
