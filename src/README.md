# OpDash

## Install OpDash 1.0.0

The target is Ubuntu 24.04 LTS on a GNOME desktop. The test environment uses
Ubuntu 24.04.5 amd64, GNOME Shell 46 in a headless Wayland session and GTK 3.
Physical hardware, a full graphical login and other desktops are outside this
test scope. Use the system Python 3 with PyGObject and GTK 3 (Ubuntu packages
`python3-gi` and `gir1.2-gtk-3.0`), Bash, GNU coreutils, tar, gzip and
`flock` from util-linux. SSH features require OpenSSH client and Python 3 on
the queue host. Interactive approvals and sign-ins require a desktop terminal
such as GNOME Terminal. Use a local Linux filesystem supporting same-filesystem
`renameat2(RENAME_EXCHANGE)` for upgrades. Install only as your desktop user.

1. Open [Saline-Solutions/OpDash v1.0.0](https://github.com/Saline-Solutions/OpDash/releases/tag/v1.0.0).
   Check the publisher and tag. Under **Assets**, save **opdash-1.0.0.tar.gz**
   and **opdash-latest.json** in a new empty folder. GitHub's automatic
   **Source code** archives contain distribution documents only.
2. Open a terminal in that folder. Compare the following output with the
   checksum in the release notes and the JSON file. The JSON must name
   product `opdash` and version `1.0.0`. Stop on any mismatch. These checks
   detect damaged downloads. They rely on the publisher's account and do
   not provide an independent signature.

```sh
sha256sum opdash-1.0.0.tar.gz
```

3. Keep both files and a copy of the verified checksum for recovery. Extract the package.

```sh
tar -xzf opdash-1.0.0.tar.gz
```

4. Close any running clients. Run the installer without sudo.

```sh
./opdash-1.0.0/install.sh
```

5. Open **OpDash** in Activities or run `~/.local/bin/opdash`. Check the
   version under **Main Menu → About OpDash** after closing Settings.
   On first launch choose **Cancel** for offline scripts, [connect an agent](#agent-integrations)
   for questions and manual tasks, or [set up script approvals](#native-desktop-edition).
   For public updates, set **GitHub update source…** to
   `Saline-Solutions/OpDash` as described under [Updates](#updates).

### Backup, repair and removal

Quit OpDash and finish running tasks before backing up or restoring.
With default XDG locations, back up these folders privately, preserving
permissions. They can contain scripts, reports, host names and work history.

- `~/.config/opdash/` holds connections, preferences and dashboard configuration.
- `~/.local/share/opdash/scripts/` holds your local scripts.
- `~/.local/share/opdash/received/` holds the database of agent deliveries,
  including earlier revisions and sync positions. Review them in **Scripts**.
- `~/.local/state/opdash/` holds run history, work records, reports and
  local visibility settings. On a queue account it can also hold agent requests.

Back up all three OpDash roots together. Application files live separately
in `~/.local/share/opdash/app/`. Absolute `XDG_DATA_HOME`, `XDG_STATE_HOME`
and `XDG_CONFIG_HOME` override the respective base folders.

### Upgrading an earlier installation

Finish active scripts and close other clients before updating. After installation,
choose **Restart now** if offered, or close and reopen OpDash. Upgrades retire
the former Operator Inbox launcher and shortcut when they match installed
defaults. Custom launchers and user data remain in place. On first launch
OpDash performs a one-time import of recognized client records from the former `sudo-inbox`
data and state folders. Allow disk space for a copy. Existing destination files
take precedence. Original files, symbolic links, backend entries and logs stay
in place. Check **Scripts**, **Run history**, reports and connection settings
before removing any backups. Recreate any needed script links yourself after
review. Never replace or delete the backend directory during client recovery.

OpDash uses the home workspace by default. To reopen an earlier custom
workspace,
set `OPDASH_WORKSPACE` to that directory's absolute path before launch.
The legacy `SUDO_INBOX_WORKSPACE` is also accepted. Each custom workspace uses
a separate `workspaces/<id>/` below the OpDash roots for its catalog, client
settings and history. The ID is the first 20 hexadecimal digits of the SHA-256
of the resolved path. Only the home workspace imports older unscoped data.
If the import fails, correct the reported error and reopen to retry. A rollback
to an older client uses its original storage and cannot see subsequent changes.

If installation fails, the app directory can still hold the old version
while launchers, menu entries or migration copies have already changed.
Resolve the reported disk, permissions or filesystem error. From a clean
folder, recheck and extract the retained known-good archive and run its
installer as above. Use this same manual process to roll back, substituting
the earlier version throughout. The updater skips older versions. If data
also needs recovery, preserve the current folders separately, then restore
the matching backed-up client folders with the app closed. Reopen, check
the version, connection and history, and verify queue results separately.

To uninstall OpDash, close it and use Files with **Ctrl+H** to show
hidden files. Remove only the installed app folder `~/.local/share/opdash/app`,
launchers `~/.local/bin/opdash` and `~/.local/bin/opdash-agent`, and the
`opdash.desktop` entry under `~/.local/share/applications/` if present. Check the target of any older pinned
shortcut before removal. Upgrades can retain an earlier application copy in
`~/.local/share/operator-inbox/` for recovery. This preserves the data above and the separate backend.

## Product scope

In an installed copy, use the [native desktop guide](#native-desktop-edition)
and [dashboard instructions](#dashboard) below.

OpDash is a workstation product for any operator using their own accounts,
machines and workspaces. The operator chooses
all SSH hosts, queue paths, workspace roots, update source and optional report
destinations in their own environment.

| Capability | Product behavior | Setup needed |
| --- | --- | --- |
| Agent requests | Answer questions, confirm manual tasks and review sign-ins in the native inbox. | [Connect an agent](#agent-integrations) on the queue account. |
| Approval queue | Review requests through a local or SSH sudo-inbox backend. | An operator-controlled backend and connection. |
| Scripts and manual Work state | Run reviewed scripts in the native app; edit existing local items in the GNOME dashboard, including while disconnected. | None beyond a workstation installation. |
| Dashboard, file transfer and diagnostics | Show local snapshots, send a selected file and save diagnostics. | Configure destinations only when using transfer features. |
| Agent work register | Read task records from a chosen directory on the queue computer. | A register supplied by the operator or another system; explicit records are required. |
| Delegations and repository views | Read an operator-selected local JSON register and selected repositories. | Choose the local files or directories to inspect. |

The agent work register is an optional integration. It does not discover tasks
from arbitrary AI sessions, prose handoffs or other task systems automatically.

## Agent integrations

To route human intervention through the native **Agent inbox**, open
**Connection settings → Agent integrations**. Choose **Agent requests only**
for questions, manual tasks and sign-ins without administrator access.
Choose **Script approvals and agent requests** to include sudo-inbox scripts.
The initial setting is **Script approvals only**. Pick the queue computer
and enter the SSH alias and queue account for a remote connection. Choose
**Save and set up agent tools…** to save your changes and open the guide.
The button appears when the selected mode includes agent requests.
Agent requests alone need no sudo-inbox installation.

### Connect an agent

1. Use the same Linux account and XDG directories for the submitting agent
   and the selected queue connection. The desktop installer includes the CLI,
   MCP stdio server and skill. For a separate SSH queue computer, transfer the
   verified package there and run the following from its extracted directory
   as the queue account. This installs only the agent tools with system Python
   3.9 or later. Use the full installer on computers already running OpDash.

```sh
./install.sh --agent-only
```

2. Verify the account shown in the guide. **Check tools** runs the installed
   launcher on that computer and asks its MCP server to list available tools.
   It sends no requests to the operator and changes no agent configuration.
   A successful check confirms the helper responds. It cannot tell whether
   your agent is using it. If a tool is missing, update the helper and check
   again. Choose the connection method your agent supports.

3. For **Project instructions or skills**, choose **Copy skill instructions** and paste into
   the agent's standing project instructions. For a skills host, create an
   `opdash` folder in its skills directory and save the copied text as
   `SKILL.md`. You can also print it on the agent computer.

```sh
~/.local/bin/opdash-agent skill
```

   To install directly into a skills directory you control, replace the
   example path below. Existing skills are preserved.

```sh
~/.local/bin/opdash-agent skill --install /path/to/skills
```

4. For **MCP server (stdio)**, choose **Copy MCP configuration** after a
   successful check. Merge the entry into your agent configuration on the
   queue computer. Keep existing servers. The copied JSON uses the launcher
   path on that account. If configuring manually, use this example.
   Adapt the configuration format and replace the example path with the
   actual absolute launcher path. Set the working directory to the project.

```json
{
  "mcpServers": {
    "opdash": {
      "command": "/home/operator/.local/bin/opdash-agent",
      "args": ["mcp"]
    }
  }
}
```

5. Restart the agent. For MCP, check for `opdash_request`, `opdash_result` and
   `opdash_script`. Agents with shell access can use **Command line** directly.
   Choose **Copy test question** and run it in a project folder on the queue
   computer to create one non-secret request. The command is

```sh
~/.local/bin/opdash-agent request question "OpDash setup" "Can you see this question?"
```

6. Close the guide. In **Agent inbox → All workspaces**, select the question, choose **Review…**, enter a
   non-secret answer and choose **Send answer**. Substitute the returned
   request ID in this command on the agent computer.

```sh
~/.local/bin/opdash-agent result A1234567890
```

### Publish a workstation script

Install the matching agent tools on the queue computer and refresh the agent’s skill
instructions when upgrading. In the project directory, save a UTF-8 Bash file
named `check-storage.sh` containing the following example.

```bash
#!/bin/bash
# Title: Check workstation storage
# Purpose: Show free space on the workstation.
# Run: once
df -h -- "$HOME"
```

Publish the file as the connected queue user.

```sh
~/.local/bin/opdash-agent script check-storage.sh
```

Agents with MCP can call `opdash_script` with `filename` and `source`.
Use a simple filename ending in `.sh`, up to 96 letters, digits, hyphens
or underscores before the extension. Start with a letter, digit or underscore.
The size limit is 128 KiB. Omit `# Run: once` for **Reusable tools**.
Only explicitly published scripts are offered. Every workstation connected
to the same queue account can receive them. Keep secrets out of the source.

Native OpDash pulls at startup, when opening **Scripts** and every 30 seconds
while visible. **Auto-sync** is on by default, independent of the approval
queue mode. Turn it off to pause new downloads or choose **Sync now** for
an immediate check. For SSH, use the queue account with the same XDG
directories as the agent. Older hosts need the updated agent tools.

In **Scripts → One-time tasks**, look for **Check workstation storage**.
Check the source account, workspace and full script before choosing
**Review and run → Run on this computer**. Scripts run locally as your
desktop account. Nothing runs when received. The latest revision for each
origin, workspace and filename appears alongside your own files. Revisions
keep separate history. A successful one-time revision stays completed.
A replacement received during review requires a fresh review.

The queue computer keeps published scripts in the agent request database.
Workstations cache revisions in the received scripts database
and keep run history in `runs.sqlite3`.
Cached copies remain available when disconnected or after switching profiles.
Protect these databases like the original scripts. No report or execution
result is automatically sent to the agent.

### Request types and trust

The CLI accepts `request KIND TITLE DETAIL` or reads the detail from standard
input. The MCP request tool accepts the same three fields as lowercase keys.
Use the returned `id` with the result tool. Agents need permission to use
their configured tools. Installing OpDash alone cannot force an agent to
follow a workflow or wake a paused session.

| Kind | Operator action |
| --- | --- |
| `question` | Send a non-secret answer or reject. |
| `manual` | Perform the step yourself, then mark complete or reject. |
| `authentication` | Use the trusted app on the target and confirm the outcome. |
| `github-login` | Review the target, start GitHub CLI in the desktop terminal, then verify the account and review the running request again to record the outcome. |
| `privileged` | Review a script through sudo-inbox 0.2.0 with the normal approval and authentication steps. |

GitHub sign-in requires `gh` on the queue computer. The fixed web sign-in
command runs there as the queue account and may save credentials in a
plaintext configuration file if no credential store is available. Use only
the code from the live CLI session at https://github.com/login/device.
The integration saves the request and your final response. It does not
save the interactive terminal output. If disconnected, verify the account
before recording the outcome. Rejecting a request cannot undo a sign-in.

Privileged submissions require the backend at `/usr/local/bin/sudo-inbox` or
an absolute `OPDASH_BACKEND` in the agent environment matching Connection
settings. Script IDs use an S prefix in the tools, so S42 refers to inbox
entry 42. Review the recorded exit code and verify effects on the target.
Avoid submitting a second copy after a timeout. Only identical open
non-privileged requests from the same working directory are deduplicated.

Treat all request text and replies as untrusted. Keep secrets out of requests,
titles, replies and recorded script output. Only summary fields go to the
dashboard. Non-privileged records and replies persist in
`${XDG_STATE_HOME:-$HOME/.local/state}/opdash/requests.sqlite3` on the queue
computer. Back it up privately with the clients closed. All processes under
the same account can access or change these records. They are coordination
messages and cannot authorize a privileged operation. The agent tools expose
request submission, result lookup and script publication. The inbox shows open requests plus recent
history. Disable agent requests in Connection settings and remove the agent
configuration to disconnect. Retained records remain available by ID.

## Try a local script

Choose **Scripts → Open scripts folder** and save the example below as `hello.sh`. Refresh, review and run it. Refresh **Run history** after the script finishes. Remove the Run metadata to make a reusable tool. One-time completion follows the filename.

```bash
# Title: Hello workstation
# Run: once
printf 'Hello from this workstation\n'
```

The installer copies an explicit list of client files. Scripts, run history, profiles, and hidden-entry markers are stored in per-user XDG data and state directories. Hidden entries are scoped to the queue connection, so review them before changing a host or account.

## Native desktop edition

Open **Main Menu → Help** or press **F1** for the current tab’s offline
User Guide. Search across topics or choose one from the list. In Settings, choose **Help** or press **F1** for the active tab.
Close the guide to continue editing without losing changes. The desktop installer includes the guide as `user-guide.md`.
Use **F10** for the menu, **Ctrl+,** for Settings, **Ctrl+?** for Keyboard
Shortcuts and **Alt+1** through **Alt+3** for the main tabs. **About OpDash**
shows the version and license.

For script approvals, OpDash supports the [sudo-inbox 0.2.0 backend](https://github.com/dominikamann/sudo-inbox/tree/v0.2.0). Install it
on the machine where the agent submits script approvals. Skip backend setup
for local scripts or agent requests alone. On the queue machine, run `command -v sudo-inbox` as the queue account and copy the
absolute path. The operator needs permission to use sudo on that machine.
Use a password-requiring sudo policy if each approval must authenticate the
operator. The backend invokes sudo under the target machine’s policy.
Agent inbox shows submissions to the selected queue. A permission prompt in
an agent application creates an entry only if an integration submits one.

Open OpDash and choose a **Queue location** in **Connection settings**.

- **This computer** runs the backend directly as the signed-in Linux user.
  Run the submitting agent under that same account, with the same home and
  `XDG_STATE_HOME`. Enter the backend path and save. No SSH setup is needed.
- **Server over SSH** uses the backend on the server. Configure an OpenSSH
  alias pointing to the server, verify the server host key independently,
  and establish key-based login as the agent’s queue account. Enter that
  alias, account, and server-side backend path, then save. Existing SSH
  profiles continue to work. The agent and SSH session must use the same
  queue state directory.

You can paste `operator@lab-server` in **SSH host or alias** to fill both
fields. **Test SSH** checks the login and remote account using `id -un`
without saving the form or reading the queue. Verify backend availability
separately after saving. A failed test leaves your saved connection intact.
Switching queue locations keeps both drafts until you close Settings.
**Save** applies only the selected location. **Cancel** discards both drafts.

Use **Script approval paths** to change the backend or decision helper.
**Workspaces and activity** holds workspace roots, the optional register and
SSH history. **SSH updates** and **Diagnostics delivery** appear only for SSH.

### First approval and denial

On the queue computer, have the agent submit two harmless requests from its
working directory and note the two IDs printed by the backend.

```sh
printf '%s\n' 'printf "approved by operator\n"' | sudo-inbox add "Approval walkthrough"
```

```sh
printf '%s\n' 'printf "denial walkthrough\n"' | sudo-inbox add "Denial walkthrough"
```

In **Agent inbox**, check the queue account and location. Select the first ID,
choose **Review…** and compare the script with the submission. Confirm the
workspace, account, host and backend path. Choose **Open in Terminal**. For this walkthrough,
leave the optional decision helper unset.

In the interactive session, verify the script again. At `Run it? [y/N]` send
`n` to practice declining. Close the session and check that the result says
**Pending**. Select that same ID, review it again and send `y` to confirm.
Type directly into the terminal and press Enter. Passwords may show no characters as you type. Only enter a password at
an expected authentication prompt on a trusted target. SSH login and sudo
authentication are separate. Keep credentials out of scripts and notes.

When the terminal command ends, OpDash reads the original queue record. For the second ID, inspect it,
choose **Review…**, enter `walkthrough denial` in the note field and click **Reject**.

From the submitting agent’s account, substitute each printed ID for `ID`
and retrieve its record.

```sh
sudo-inbox result ID
```

The approved request should be done with exit code zero and output
`approved by operator`. The denied request should be rejected with the
stated reason. **Result** reads the same backend record again. The session
can exit normally even when the script failed. Check the recorded exit code
and verify the intended effect. If the connection drops, the result is
unavailable or the request was interrupted, inspect the queue and target
before retrying. OpDash never retries a decision automatically.

The workspace column uses request working directories under the queue account’s home. For a different
layout, enter absolute workspace roots in settings, one per line. Unknown
origins stay visible. Open the workspace selector and type part of a name.
Press Enter to select the highlighted workspace or Escape to keep the filter.
Hover over a request to read its full title and workspace.

**Review…** shows the same full request as **Inspect**, including the script
or agent message and any recorded agent reply. Scroll through the details
before deciding. Finished requests open read-only. **Inspect** stays available
for reading any request without decision controls. Pending script requests
offer approval or rejection in **Review…**. Interrupted requests can only be
rejected after checking for partial changes. **Reject** submits the decision
immediately. Without a helper, a note is a rejection reason and disables
approval. **Open in Terminal** continues the approval in your desktop terminal.
Verify each prompt there before replying.

Under **Connection settings → Script approval paths**, you can
configure a decision helper that implements `decide ID yes|no BASE64_NOTE`.
It handles every decision and allows approval notes. Check its authentication
and result handling before using it.

**Result** reads the backend record. **Finished · check result** means only
that the backend finished. After reading the result, OpDash remembers the
recorded exit code and check time for the matching finished request in this
session. **Hide locally** hides a finished or rejected request on this workstation.

In **Agent inbox**, search by title, ID or workspace. Combine the status
and workspace filters to narrow the list. Selecting a request from Dashboard
clears these filters. Actions depend on the selected request and connection.
Older button visibility preferences no longer apply.

**Scripts** also works offline. Choose One-time tasks, Reusable tools or
Run history. Search by title or filename and filter by **Local** or **Received**.
**Open scripts folder** opens local files in your file manager. Received
scripts are stored separately. Double-click to inspect, or choose **Review and run**
to execute the reviewed copy in OpDash. **View report** opens the report
associated with the selected run.

In **Dashboard**, check collection and queue times before acting. Workspace
rows show record and review counts. The workspace search survives refresh and
navigation. In **Queue**, select **Needs attention only** to focus on pending
or interrupted requests and known failures. Offline records are last seen
and excluded from this filter.

Native approvals and GitHub sign-in open the workstation terminal using
xdg-terminal-exec, GNOME Terminal, x-terminal-emulator or xterm. If the
terminal closes unexpectedly, check the recorded result and actual effects
before retrying. Scripts keep their in-app task dialog.

### Updates

Open the top-right Main Menu and select **Settings → Updates**. Select **Automatically check for updates** and **Save** to check once when OpDash opens. This is off by default. Only a newer release opens a popup. Choose **Later** to skip installation. Offline or current installations stay quiet at startup.

**Check for updates** uses the saved publisher and shows the result, including connection errors. Save SSH changes before checking. OpDash asks you to confirm the displayed
version and source, and verifies the downloaded archive against the release's
SHA-256 manifest before running the user-level installer. Choose **Restart now** to use
the installed update, or **Later** to finish your work and reopen OpDash yourself.

- **GitHub Releases:** In **Settings → Updates → GitHub update source…**,
  enter the trusted public publisher as `owner/repository`. A queue connection
  is optional. OpDash checks the latest stable release. The publisher attaches
  the versioned OpDash package and `opdash-latest.json` to its matching tag, such
  as `v1.0.0`.
- **SSH releases:** Leave the GitHub repository blank to use the current SSH
  profile. Under **Connection settings → SSH updates**, set **Release directory on SSH server** to an absolute path or a
  path relative to the account's home. The default is `releases/<slug>`.

The installer stages the application files before replacing the installed
app directory. Keep the previous verified release archive if you need to
reinstall it manually. Back up your OpDash data before a manual rollback.

### Dashboard

When one queue fails, **Partial results** identifies the gap. Check **Sources**
for Agent requests and Approval queue separately. Last seen requests stay
visible and read-only until their source recovers. A blank partial list cannot
tell you whether the missing queue has pending requests.


Open the **Dashboard** tab in OpDash, or select **Dashboard** from Agent inbox.
Choose a workspace to expand its records, check evidence and verification
times, and see the next action. With a workspace selected in the inbox,
**Dashboard ▾ → Open current workspace** goes straight there. Select **Configure…**
to manage local sources. From a queue record, **Select in Agent inbox** selects
that request for inspection or review.

**Browse workspaces** shows the newest dated entry under each workspace name.
The time comes from that record and is displayed in local time. Hover over
a row to see the full title. Undated records still count. A queue poll,
a result check or a repository inspection alone cannot date a task.
A recorded request does not establish that an agent is still working.

- **Workspaces** puts open blockers, decisions, pending or interrupted requests
  and checked failures under **Needs attention**. Select **In progress**,
  **Completed** or **Problems** to see other recorded states. Counts can overlap.
  Session requests and last seen queue entries stay outside the summaries.
  Check the source before assuming activity is current. Expand a record to see its
  source, evidence and next action. Search by workspace name. Each workspace
  groups dated records by source time and shows selected Git directories and
  history alongside the records. A recorded session request provides historical
  evidence of the request.
- **Queue** shows the last inbox snapshot. Use Agent inbox to make decisions and
  check results, then refresh the dashboard for checked exit codes. Offline
  requests are labeled as last seen. A queue without a successful poll has
  unknown status. Script output stays in Agent inbox.
- **Sources** shows each configured source and its last check. **Refresh**
  reads the latest native inbox poll and collects configured sources again.
  Use **Main Menu → About OpDash** to see the installed version.

#### Optional session excerpts

Session reading is off on a new installation. Enable local excerpts in
**Dashboard ▾ → Configure dashboard**. In **Connection settings**, changing the SSH host or queue account clears the
SSH history checkbox. Enable it again only for a trusted target. The app sends its Python
reader to that host over SSH and receives summaries. Excerpts may contain
private text, paths and filenames. Keep them out of shared screenshots.

On open or refresh the reader checks up to 24 recently modified files in each
of the current Codex, archived Codex and Claude Code project locations. It
shows up to 180 characters of the last recognized user request per session
and, when available, a subsequent recorded Codex plan step. A request or plan
is historical evidence. It cannot establish that an agent is running or that
it finished. No custom agent instructions or register are required for this view.

### Send a file to a workspace

In **Agent inbox**, choose **Send file to workspace**. No queue request needs
to be selected.

1. Select the workspace and destination folder, then click **Choose file**.
2. Select a regular local file of any type and choose **Review**.
3. Verify the account, host and both paths, then choose **Send file**.

The chooser shows the destination account and computer above the list.
Every row is a full folder path on that computer. OpDash remembers changes
for each connection. The source file comes from your workstation.

- **Add or create folder…** opens one GTK picker. Select an existing folder,
  or open its parent, click the **Create Folder** icon beside the path, enter
  a name and click **Create**. Check the folder and click **Use folder** to
  add it to the list. Creation is immediate. Cancelling afterward leaves the
  new folder on disk.
- For SSH, browse to the displayed SFTP account and host. Creation requires
  write access. Remote browsing requires desktop SFTP support and may prompt
  you to sign in separately.
- The picker works independently of which file manager is installed. Its
  optional **Open in file manager** shortcut uses your desktop default.
  You can also drag a folder from a file manager onto the destination list.
- If browsing is unavailable, expand **Enter a full path manually**, enter
  a path on the destination computer such as `/srv/team/incoming`, then
  click **Add path**. The parent folder must exist. With this option the
  final folder can be created when you send a file.
- **Remove from list** removes the selected row immediately, including an
  automatic `Uploads` row. Files and folders on disk stay untouched. To
  restore the row, add the same folder again.

Previously configured workspace folders still appear as full paths.
Cancel closes the chooser without sending a file. Saved list changes persist.

To share a popup, use the desktop screenshot shortcut while it is open.
Check the saved image for private information, close the popup and follow
the steps above. OpDash streams the file, keeps the local copy and refuses to
overwrite a file with the same name. If the transfer is interrupted, check
the destination before trying again.

### Optional SSH diagnostics

Live reporting starts off. In **Main Menu → Settings → Connection settings**,
select **Server over SSH** and expand **Diagnostics delivery**. Enter an
absolute workspace path and a single folder name such as `reports`. Choose
a private destination. Select **Keep diagnostics live while OpDash is open**
and save. Changing the host, account or destination clears the checkbox.

OpDash stores a local report and replaces `opdash-client-live.json` on the
SSH host after the first queue check and when the connection state or
settings change. The report includes the app version, system and runtime
details, queue status, and indications of which settings and folders exist.
Agent inbox shows the last delivery result. A timestamp records the last
reported change. It cannot establish whether the application is still open.
Disable the checkbox and save to stop future deliveries. Existing reports
remain on disk.

### Rename and package the desktop client

Edit the two values in `desktop-brand.json`. The name sets the window and
Activities titles. The slug sets the launcher, desktop entry, archive filename
and archive root. Use a lowercase hyphenated slug distinct from `operator-inbox`. Backend commands and existing operator data use stable internal
names, so changing the brand preserves profiles and history.

Maintainers can build a candidate from the source or extracted archive into an existing folder.

```sh
python3 package-desktop.py 1.2.3-rc.1 /path/to/output
```

For GitHub, attach exactly one `<slug>-<version>.tar.gz` and its generated
`<slug>-latest.json` to the matching stable `vX.Y.Z` release. A standalone
checksum list cannot replace the JSON file. Retain previous releases and
publish corrections under new versions. For SSH, place the pair together
in the configured server folder.

## License

The OpDash workstation client is licensed under the [Apache License, Version 2.0](LICENSE).

### Work state in the dashboard

In **Dashboard**, open a workspace and expand an existing local record.
Choose **Edit item** to update its title, workspace, evidence or next action.
Items without a workspace appear under **Unassigned**. The dashboard no
longer creates local records. Use **Confirmed**
for an achieved outcome, **Parked** for deferred work, **Closed** for dropped
work and **Open** to resume an item. Items are saved on this workstation and
can be maintained offline. The GNOME editor saves directly to local storage.
Agent records and delegations are read-only. Use **Refresh** after source changes.

### Agent work register

Agents can register tasks in a shared directory on the queue computer. Each task
is a separate JSON file under a workspace name, so agents update their own
records without replacing another workspace's entries. In **Connection settings → Workspaces and activity**,
set **Agent work register directory** to its absolute path.
Choose **Dashboard → Refresh** to read the latest records. The register
is read-only in OpDash; local work items remain editable in the dashboard.

Copy `work_register.py` to the agent computer and use it as the registration
helper. For example, with a shared `/srv/opdash/work-register` directory:

```sh
python3 work_register.py --root /srv/opdash/work-register register --workspace sample-project --id installer-review --title "Review installer" --state "In progress" --next-step "Inspect the package contents"
```

```sh
python3 work_register.py --root /srv/opdash/work-register update --workspace sample-project --id installer-review --state "Reported complete" --evidence "handoffs/installer-review.md" --next-step "Operator verification"
```

Use **Registered**, **In progress**, **Blocked**, **Reported complete**,
**Verified complete**, **Parked**, or **Closed**. Keep a stable task ID and update
the same record as work progresses. Evidence should point to a concise checkpoint;
the register is a status index, not a raw log. The register must be readable by
the account configured for OpDash's SSH connection. The helper writes records
atomically and refuses a duplicate registration.

Optional `--owner`, `--agent`, `--source`, `--verified-at`, `--blocker` and
`--decision` fields supply the workspace view. `updated_at` is set when the
record changes; it does not prove the work was verified. Set `--verified-at`
only when a person or producer has checked the result, using an ISO date and
time with timezone. Product release tasks can also set `--source-status`,
`--candidate-status`, `--private-feed-status`, `--device-installation-status`
and `--public-release-status`. Each stage is a separate reported value; leave
it blank when unknown. Other agent systems can write the documented JSON record
shape directly or provide an adapter; OpDash does not infer agent activity from
session names, prose handoffs or folder conventions.

### Local delegation register

In **Configure dashboard → Delegations**, choose a UTF-8 JSON file. OpDash remembers the file on this workstation. Edit it with a text editor and choose **Reload register** to see changes. The dashboard shows these records in their workspaces. Use a regular JSON file up to 4 MiB.

```json
[{"workspace":"Example project","task":"Review the installer","state":"Picked up","next":"Inspect the package contents","evidence":"handoffs/installer.md"}]
```

Use Posted, Awaiting pickup, Picked up, Blocked, Reported complete, Verified complete or Superseded for the state. Evidence is optional.
Delegations can optionally include `owner`, `agent`, `source`, `verified_at`,
`updated_at`, `blocker`, `decision` and a `release` object with the five stage
names above. The dashboard marks omitted fields as unknown or not recorded.

In **Configure dashboard → Repositories**, enter local repository directories, one per line, and choose **Save and inspect**. Each result shows the branch or detached commit, staged and modified entries, and untracked files. Changed submodules appear as entries in the parent repository. Unresolved conflicts have their own count. OpDash saves the directory list in the workstation user configuration.

Include an optional `from` workspace on assignments. Select a workspace in the Delegations tab to see incoming and outgoing work together. Reported complete, Verified complete and Superseded records stay visible and contribute zero to the open count. A closed record can omit its next action. Update the local register when a supporting checkpoint changes, then reload it.
