# OpDash User Guide

## Getting started

### Choose where work happens

The workstation is the computer running this window. The queue computer is where agents submit requests. They can be the same machine. The Scripts tab always runs files on the workstation.

### Set up only what you need

For local scripts, open Scripts → Open scripts folder. You can use your own Bash files without a queue.

For requests, open the top-right Main Menu → Settings → Connection settings. Choose This computer or Server over SSH, select the types of request you want and save. Check the account shown in Agent inbox.

For a summary, open Dashboard. Start with the collection time and check Sources to see which inputs are available.

### Find your way around

F1 opens help for the current tab. In Settings, you can also choose Help. Close the guide to resume editing. Use the topic list or search the whole guide. Clear the search to return to a single topic. Main Menu → Keyboard Shortcuts lists the main window keys. About OpDash shows the installed version.

## Agent inbox

### Find a request

Combine the text, status and workspace filters. The count compares matches with loaded entries. Clear all request filters resets all three. Unknown means the workspace could not be identified. If the connection is offline, visible rows may be old. Check any warning about a missing queue.

### Read before acting

Double-click or choose Inspect to read the full content. Review shows the same information and offers the actions available for that request. Check the ID, account, workspace and instructions. Cancel leaves the request unchanged. Finished requests open read-only.

For a question, send a non-secret answer. For a manual or authentication request, perform the action yourself, then mark it complete. Reject records a refusal. These responses can be read by the submitting agent.

For GitHub login, verify the target account and open sign-in in Terminal. Follow the live GitHub CLI prompt. After verifying the account, review the running request again to record the outcome. Rejection cannot undo a sign-in.

### Script approvals

Review the full script and target. Open in Terminal continues on the queue computer under its sudo policy. Enter credentials only at a trusted prompt. Reject records the decision immediately. Without a decision helper, a note is a rejection reason. Clear it to approve.

### Check results

Pending awaits action. Running records a start. Interrupted means some steps may have run. Check the target before retrying. An interrupted script can only be rejected from Review.

Finished · check result means the exit code is unknown here. Open Result to read the recorded output. Exit 0 indicates process success. A nonzero code indicates failure. Verify the effects separately. Hide locally hides a finished or rejected backend script on this workstation and leaves the queue record intact.

## Scripts

### Local or received

Open scripts folder shows your local files in the default file manager. Add a Bash file with a simple name such as check-disk.sh. The Source filter separates these files from scripts explicitly published by agents. Received copies are stored separately and can remain visible after switching accounts.

### Automatic pickup

Auto-sync is on by default. OpDash checks at startup, when you open Scripts and about every 30 seconds while visible and idle. Turn it off to pause automatic downloads. Sync now checks once. If a check fails, saved copies remain available offline.

### Inspect and run

Choose One-time tasks or Reusable tools. Search by title or filename. Select a script to see its origin and purpose. Inspect script shows the source. Review and run → Run on this computer executes the reviewed copy as your desktop account. Receiving a file never runs it.

Send reply passes input to the running script. A script can record or echo what you type. Interrupt requests a stop and cannot undo earlier changes. Close the dialog after the run ends.

### History and reports

A successful one-time task disappears from the task list. Run history keeps the outcome. Completion follows a local filename or received revision. Unconfirmed means a finish was never recorded and a running process could not be confirmed. Check before repeating the task.

View report opens a report when the script produced one. Results stay on this computer unless you share them.

## Dashboard

### Read the snapshot

Collected dates this view. Last poll dates the most recent successful Agent inbox read. Refresh collects the configured inputs again using the latest inbox poll. To request a new poll, choose Configure… → Refresh queue, wait for the inbox to update, then refresh Dashboard.

### Workspaces

Choose a summary filter to see matching entries across all workspaces. A record can appear in several filters. Counts refer to recorded entries. Several entries can describe one task.

Needs attention includes pending and interrupted requests, checked failures, blockers, decisions and reported completions awaiting review. In progress shows explicit progress states and running queue requests. A recorded request or plan alone says nothing about current activity.

Completed includes checked successful scripts, completed agent requests and confirmed or verified work. Problems includes blockers, interrupted requests and checked failures. An unchecked result can still hide a failure. Offline queue entries are excluded from these summaries.

Under Browse workspaces, each row previews the newest dated entry with its local time, type and title. Hover to read a long title. No dated activity means the entries lack usable source times. A poll or a result check does not count as new work.

Search the workspace list to narrow it. Open a workspace for recent records and repository status. Expand a record for its source time, evidence and next action. Last verified is a supplied timestamp. Check the underlying evidence before relying on a claim.

### Queue and Sources

Queue shows the last inbox snapshot. Last seen means a connection failed. Clear Needs attention only to see other requests. Select in Agent inbox clears inbox filters and selects that ID. Read Result there, then refresh Dashboard.

Partial results means one queue could not be read. Check Sources to see which one. Last seen requests stay read-only until that queue recovers. A blank partial list can still have unread requests.

Sources shows each input, device and last check. Off means disabled, Not configured means no input was chosen and Unavailable means the read failed. A count of zero cannot establish that no work occurred. Search this guide for Sources and activity to set up inputs.

## Sources and activity

### Local and SSH history

Configure… → Overview can include recent local Codex and Claude Code requests. Enable remote excerpts separately in Connection settings → Workspaces and activity. Both are optional. Excerpts may include private text and paths. They show historical requests and sometimes a later plan step.

### Registered work

An agent register reads explicit task files from the configured directory on the queue computer. It requires a producer. An agent running in a folder does not automatically create a record.

Configure… → Delegations reads assignments from a selected local JSON register. Use Reload register after edits. Incoming work belongs to the selected workspace. Outgoing work was sent by it. Edit imported records at their source.

Existing local work items can be edited offline with Edit item. Open resumes work, Parked defers it, Confirmed records an achieved outcome and Closed drops the item.

### Git repositories

Configure… → Repositories accepts one absolute local repository path per line. Choose Save and inspect. Expand the directory in its workspace to read branch, history and staged, modified, untracked or conflicting files. Clean describes a Git check only.

## Connection settings

### Choose a queue location

Open Main Menu → Settings. Choose This computer if your agent submits requests under your signed-in Linux account. Choose Server over SSH if the queue is on another computer. Scripts always run on the computer displaying OpDash.

Only need local scripts? Choose Cancel and open Scripts. You can return to Settings later with the Ctrl+comma shortcut.

### Save or cancel changes

Switching between the two queue locations keeps a draft for each while Settings is open. Save applies the selected location and the automatic update preference. Cancel discards unsaved edits. The GitHub update source has its own Save button that takes effect immediately.

Choose Help or press F1 on either tab. Closing the guide keeps your edits. If Save highlights a field, correct it and try again.

### SSH host or alias and Queue account

Use the OpenSSH host name or alias you normally connect to. Paste operator@lab-server into SSH host or alias to fill both fields. Queue account is the Linux user whose queue you want to read.

Test SSH checks the login identity without saving changes or reading requests. If it fails, check the host alias and account. Verify that you trust the host and can sign in with a key from this computer without a password prompt.

If Test SSH succeeds but requests are missing, check the selected integration, the queue account and the tools installed there. Save the connection and refresh Agent inbox.

### Agent integrations

Choose Script approvals only to review scripts submitted to sudo-inbox. This is the default. For questions, manual tasks and sign-ins without sudo, choose Agent requests only. Choose Script approvals and agent requests to receive both kinds of request.

The submitting agent must use the same queue account and storage locations. A permission prompt in another app appears here only if an integration submits a request.

### Script approval paths

Expand Script approval paths if your mode includes approvals. On the queue computer, run command -v sudo-inbox as the queue account. Enter the full result in sudo-inbox executable path. If the command returns nothing, check that the backend is installed there.

Leave Decision helper path blank unless you use a compatible helper. A configured helper handles all approval and rejection decisions. Enter its absolute path on the queue computer. Without a helper you can add a rejection reason, but approval notes are unavailable.

### Connect your agent

Save and set up agent tools saves the connection first. Check tools checks the installed helper without submitting a request. For a separate queue computer, install the agent tools there from a verified package.

Choose project instructions, MCP or the command line. Copy the setup into your agent environment and restart the agent as needed. Copy test question gives you a command to run in the project. Keep the returned ID, answer in Agent inbox and read the result on the queue computer.

An agent needs permission to call the tools. Only submitted requests appear here. To publish a script, use opdash-agent script FILE.sh or the opdash_script tool on the queue account. Connected workstations can receive it. Keep secrets out of published files.

### Workspaces and activity

Expand Workspaces and activity. Leave Workspace roots blank for discovery or enter one absolute folder per line on the queue computer. For example, enter /srv/projects on one line and /srv/research on the next.

Agent work register directory is optional. Enter the absolute directory where agents write task records. Adding a project folder alone supplies no task updates.

Include recent request excerpts from this SSH account lets the Dashboard read recent session text from the selected account. Editing the SSH host or account clears this choice. Select it again only if you want that account’s private text displayed here.

### SSH updates

For Server over SSH, enter the folder containing opdash-latest.json and its release archive under Release directory on SSH server. The default is releases/opdash under the remote account’s home directory. Save, reopen Settings → Updates and check the saved source. A saved GitHub repository takes priority.

### Diagnostics delivery

For optional report delivery over SSH, enter an absolute workspace path on the SSH host and one folder name, such as reports. Use a private destination you control. Leave the workspace blank and live reporting off to keep reports local.

Select Keep diagnostics live while OpDash is open to share app version, system details and queue status. Changing the destination clears the checkbox. Delivery replaces one report after the first queue check and relevant connection changes. The timestamp tells you when the report was sent. It cannot confirm that OpDash is still open.

## File transfer

### Choose the destination first

Agent inbox → Send file to workspace works with a saved connection. Check the account and computer, then choose the destination. Add or create folder opens the folder picker. Create Folder takes effect immediately. Choose Use folder to keep the selection.

The file manager shortcut uses your desktop default. Remote browsing needs SFTP support and may ask you to sign in. If browsing fails, enter a full destination path manually. Its parent must exist.

### Review and send

Choose file selects a local file. Review both paths before choosing Send file. The original stays here. OpDash refuses to overwrite an existing destination file. If interrupted, inspect the destination before retrying.

Remove from list leaves files and folders on disk. List changes persist for the connection even if you cancel the transfer.

## Updates

### Check for updates

Open Main Menu → Settings → Updates. Compare Installed on this device with the version offered by Check for updates. This uses the saved source, even if you have edited Connection settings. Checking leaves installation up to you.

### Choose an update source

For GitHub, choose GitHub update source… and enter a trusted public repository in owner/repository format. Use the repository name without a URL or release tag. Choose Save in that window to use its latest stable release. This works without a queue connection. Cancel in Settings cannot undo this separate save.

For SSH, clear the GitHub update source and save the empty field. In Connection settings, choose Server over SSH, check SSH updates and save the connection. Reopen Settings → Updates and verify the host and directory under Update source.

### Automatically check for updates

To check once whenever OpDash opens, enable Automatically check for updates and choose Save. This is off by default. A newer version opens a prompt. Choose Later to keep working. If you are offline or already up to date, startup stays quiet. Use Check for updates for a visible result.

### Install and restart

Verify the publisher and version before choosing Install update. OpDash checks the download against the publisher’s SHA-256 manifest. Only use a publisher you trust.

After installation, choose Restart now to reopen OpDash with the new version. Choose Later to save pending settings or finish work before closing and reopening OpDash yourself. Check Main Menu → About OpDash after reopening.

### If the update check fails

If no source is set, save a GitHub repository or an SSH connection first. For GitHub, check the spelling and whether the publisher has a public stable release. For SSH, use Test SSH and confirm that the queue account can read the release directory.

A failed check leaves the latest version unknown. If the checksum fails, stop and ask the publisher to verify the archive and manifest before trying again.

## Storage and privacy

### What stays on this computer

With standard Linux settings, preferences live in ~/.config/opdash, local scripts and received copies in ~/.local/share/opdash, and run history, work items and reports in ~/.local/state/opdash. Custom XDG or workspace settings can change these paths. Finish tasks and close the app before backing up all three locations.

### What you share

Agent requests, responses and publications persist on the queue account. Keep secrets out of replies and logs. Review screenshots for private data before sending them.

Live diagnostics is optional. When enabled for an SSH destination, it replaces a report after the first queue check and relevant connection changes. Its timestamp records the last report and cannot tell you whether the app is still open.
