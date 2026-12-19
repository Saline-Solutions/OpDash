# OpDash

**Review privileged scripts, answer AI agents’ questions and run local tools from your Ubuntu desktop.**

An agent working on a remote machine needs your input. Another has prepared a
script to check disk space on your laptop. With OpDash, you can answer the
first agent, read the second agent’s script, and decide whether to run it
on your laptop. You can also keep using your local scripts offline.

[Download v1.0.0](https://github.com/Saline-Solutions/OpDash/releases/tag/v1.0.0) ·
[Installation guide](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#install-opdash-100) ·
[Connect an agent](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#connect-an-agent) ·
[Release notes](RELEASE.md) ·
[Source code](src/) ·
[Contribute](CONTRIBUTING.md)

![Agent inbox with two pending requests to preview a homepage and generate an installation guide](screenshots/agent-inbox.png)

*OpDash 1.0.0 for GNOME. All screenshots use fictional workspaces and sample data.*

## Three ways to use OpDash

| Tab | What you can do |
| --- | --- |
| **Agent inbox** | Review a privileged script and approve or reject one run. You can also answer questions, confirm manual tasks and complete sign-ins. |
| **Scripts** | Review Bash scripts sent by agents, keep reusable tools, and check previous runs. Received scripts wait for you to run them. |
| **Dashboard** | See the latest dated activity for each workspace, follow a task to its evidence, or jump back to the request that needs your attention. |

The dashboard shows snapshots from the sources you select. Check the timestamp
and source status before relying on a record. Agents must submit requests or
register work for it to appear.

<details>
<summary>View Scripts · Review a disk space check sent by an agent</summary>

![Scripts showing the selected disk space check, its source workspace and the Review and run button](screenshots/scripts.png)

</details>

<details>
<summary>View Dashboard · See what needs attention across workspaces</summary>

![Dashboard with one pending request each for Docs and Website and the latest activity in both workspaces](screenshots/dashboard.png)

</details>

## Install on Ubuntu 24.04 LTS with GNOME

1. Open the [v1.0.0 release](https://github.com/Saline-Solutions/OpDash/releases/tag/v1.0.0).
   Under **Assets**, download `opdash-1.0.0.tar.gz` and `opdash-latest.json`
   into an empty folder. The installer archive includes the application source.
   GitHub’s automatic **Source code** downloads for the original v1.0.0 tag
   contain only the release documents.
2. Check the [requirements and verification steps](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#install-opdash-100).
   Compare the archive’s SHA-256 with the manifest and [release notes](RELEASE.md).
   Stop if they differ.

   ```sh
   sha256sum opdash-1.0.0.tar.gz
   ```

3. Close OpDash if it’s running. In a terminal in the download folder,
   run each command as your desktop user, without `sudo`.

   ```sh
   tar -xzf opdash-1.0.0.tar.gz
   ```

   ```sh
   ./opdash-1.0.0/install.sh
   ```

Open **OpDash** from Activities. Press **F1** in any main tab or in Settings
for help that works offline.

## Try it without an agent

Choose **Cancel** if prompted to set up a connection. In **Scripts**, choose
**Open scripts folder** and save the following as `hello.sh`.

```bash
# Title: Hello workstation
# Run: once
printf 'Hello from this workstation\n'
```

Refresh **Scripts** and select **Hello workstation** under **One-time tasks**.
Choose **Review and run**, read the script, then select **Run on this computer**.
You should see `Hello from this workstation` in the output. Open **Run history**
to find the result again.

## Connect your first agent

Agents can use the included command-line tool or an MCP server. The agent
can run on this computer or on a machine you reach over SSH.

1. In **Connection settings → Agent integrations**, select **Agent requests only**.
2. Choose the computer where your agent runs, then **Save and set up agent tools…**.
   Follow the [setup guide](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#connect-an-agent)
   to check the tools and send a test question.
3. Open **Agent inbox → All workspaces**. Select the question, choose **Review…**
   and send your answer. Check that the agent can retrieve it.

For [scripts sent by agents](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#publish-a-workstation-script),
OpDash downloads new submissions automatically by default. They run on your
workstation as your desktop user only when you choose to run them.

## What does one approval authorize?

In **Agent inbox**, check the target computer and read the full script before
you confirm in Terminal. **One approval covers one run of the entire script.**
Every command in it can run as root. If you want to decide on each command
separately, ask the agent to submit a separate request for each one.

The [standard sudo-inbox 0.2.0 backend](https://github.com/dominikamann/sudo-inbox/blob/v0.2.0/sudo-inbox)
ignores cached sudo credentials for each run and leaves no new password
cache for later commands. If the target computer requires a password, expect
a fresh prompt each time. Passwordless sudo rules still apply. A custom
decision helper can handle authentication differently.

[Set up privileged approvals](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#native-desktop-edition)
on the computer where the script will run. Questions, manual tasks and local
scripts work without this backend.

## Updates and help

In **Settings → Updates → GitHub update source…**, save
`Saline-Solutions/OpDash`. Select **Check for updates** or enable automatic
checks at startup. OpDash asks before installing an update.

- [Full v1.0.0 user guide](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md)
- [Dashboard sources and privacy](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#dashboard)
- [Backups, recovery and removal](https://github.com/Saline-Solutions/OpDash/blob/v1.0.0/README.md#backup-repair-and-removal)
- [Compatibility and testing limits](RELEASE.md#compatibility-and-licensing)

## Contributing

Browse the [GNOME application source](src/) or start with the
[contributor guide](CONTRIBUTING.md) to run OpDash from a checkout,
build a package or propose a change.

OpDash is distributed under the [Apache License 2.0](LICENSE).
