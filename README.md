# Desk Tools for GitHub Copilot

Ask a question, compare two documents, or leave a teammate a review they can finish. Desk Tools 0.5.7 includes [13 agents](plugins/desk-tools/com.github.copilot/agents) and [11 skills](plugins/desk-tools/skills) for GitHub Copilot.

**New in 0.5.7** · [Desk Image](#make-images-on-your-computer) is an optional agent that makes images with ComfyUI on your own computer. It needs a separate one-time install.

**Fixed in 0.5.6** · The [corpus inventory](plugins/desk-tools/skills/corpus-inventory/SKILL.md) census applies comma-separated exclusions, reads a source on another Windows drive, treats UTF-16 text with a byte-order mark as text, backs up earlier inventory files before overwriting them and refuses to write into the source root. [Desk Chat](#use-desk-chat) no longer has folder search, keeps private details out of web lookups and says when it has no search tool.

**New in 0.5.5** · [Desk Chat](#use-desk-chat) is an optional general chat agent for everyday questions, short explanations and brainstorming.

**[Try the interactive walkthroughs](https://methos801.github.io/desk-tools/#review)** · [Install](#install-so-it-updates) · [Load the plugin locally](#load-the-plugin-locally) · [MIT license](LICENSE)

The walkthroughs use fictional examples. You can change the evidence, see how the finding changes and copy a handoff in your browser. No sign-in or installation is needed to try them.

| If you work on… | Try this example | Start with |
| --- | --- | --- |
| Code and documentation | [Check a README command](https://methos801.github.io/desk-tools/#developers) against current help. Identify what still needs a test. | [review-work](plugins/desk-tools/skills/review-work/SKILL.md) |
| Operations and records | [Compare pickup times](https://methos801.github.io/desk-tools/#operations). Keep a confirmed location while asking dispatch to approve a change. | [compare-materials](plugins/desk-tools/skills/compare-materials/SKILL.md) |
| Team reviews | [Check a supplier review](https://methos801.github.io/desk-tools/#team-leads). Identify the open item, its owner and the next action before sign-off. | [checkpoint-handoff](plugins/desk-tools/skills/checkpoint-handoff/SKILL.md) |

## Install so it updates

A copy installed from a downloaded folder stays at that version, because an update only rereads the folder. Install from this repository instead and Copilot knows where to get new versions. These commands need GitHub Copilot CLI. If `copilot` is not found, install it with `npm install -g @github/copilot`, which needs Node.js.

If Desk Tools is already installed, remove that copy first. Do this before adding the marketplace: with both present, `uninstall` can remove the new one instead.

```powershell
copilot plugin uninstall desk-tools
```

```powershell
copilot plugin marketplace add Methos801/desk-tools
```

```powershell
copilot plugin install desk-tools@desk-tools
```

```powershell
copilot plugin list
```

To get a newer version later:

```powershell
copilot plugin update desk-tools@desk-tools
```

To have Copilot CLI do that itself when a session starts, open its settings file:

```powershell
notepad "$env:USERPROFILE\.copilot\settings.json"
```

Under `extraKnownMarketplaces`, in the `desk-tools` entry, add a comma after the closing brace of `source`, then `"autoUpdate": true` on the next line, and save. Copilot updates this way only in a folder you have told it to trust. Its own description says sessions run by other programs do not update themselves, and whether the Copilot Desktop app does has not been tested; the update command above covers that case.

## Load the plugin locally

Download and extract the [0.5.7 source ZIP](https://github.com/Methos801/desk-tools/archive/refs/tags/v0.5.7.zip) or clone this repository. Open PowerShell in the folder containing `plugins`. Use a current GitHub Copilot CLI and a profile without another Desk Tools installation. Workspace or profile skills with the same names can take precedence.

```powershell
$plugin = (Resolve-Path .\plugins\desk-tools).Path
copilot --plugin-dir "$plugin" plugin list --json
copilot --plugin-dir "$plugin" skill list --json
```

Look for an enabled external `desk-tools` plugin at version `0.5.7` and 11 skills whose paths point into this bundle. These commands check discovery. The `--plugin-dir` option loads the plugin for that invocation.

## Use Desk Chat

Choose [Desk Chat](plugins/desk-tools/com.github.copilot/agents/desk-chat.agent.md) when you want to talk through an idea or ask a quick question. In the same PowerShell session, start it with the plugin path you set above.

```powershell
copilot --plugin-dir "$plugin" --agent desk-tools:desk-chat
```

> A delivery has moved from Tuesday to Thursday. Give me three one-sentence ways to tell the customer. Use only those facts.

Desk Chat answers in the conversation. It can consult a file you name or look up a fact. Its tool list omits shell access, edit access and folder search. The host controls permissions. For setup or changes to a project, switch to `desk-general` or `desk-code-fast`.

To run Desk Chat on a model on your own computer, see [Desk Chat on a local model](docs/local-models.md).

Prefer to stay in your current conversation? Ask Copilot to use the existing [fast-desk](plugins/desk-tools/skills/fast-desk/SKILL.md) skill for a focused answer.

## Make images on your computer

Choose [Desk Image](plugins/desk-tools/com.github.copilot/agents/desk-image.agent.md) to make a picture with ComfyUI. It checks that ComfyUI is running, uses your description, a ComfyUI template or a saved workflow, and reports where the file was saved. It is told to run only free, local work. Its server is declared inside this one agent, so the other agents do not receive its tools.

Follow [Make images on your own computer](docs/local-images.md) to set it up. In testing it made and saved a picture once, on Windows with Copilot CLI and a Stable Diffusion XL checkpoint.

## Try a review and handoff

Create an empty example folder, then [save this fictional README](https://methos801.github.io/desk-tools/sample-readme.txt) there as `sample-readme.txt`. In the same PowerShell session, switch to that folder and start Copilot.

```powershell
copilot --plugin-dir "$plugin"
```

Send these requests in order.

> Use review-work on sample-readme.txt. Does the example use the option described above it? Quote the conflicting lines. Leave the file unchanged.

> Use checkpoint-handoff to summarize the finding in chat. Include the proposed correction, what remains untested and the next action.

Check that the answer identifies `--out` in the example and `--output` in the description. A useful handoff tells the next reviewer to test the corrected command. Reading the sample alone cannot establish that the command works.

## Choose another skill

| Task | Skills |
| --- | --- |
| Ask a short question, summarize a document or research a specific point | [fast-desk](plugins/desk-tools/skills/fast-desk/SKILL.md), [summarize-document](plugins/desk-tools/skills/summarize-document/SKILL.md), [focused-research](plugins/desk-tools/skills/focused-research/SKILL.md) |
| Inventory a collection and track which files remain | [corpus-inventory](plugins/desk-tools/skills/corpus-inventory/SKILL.md), [manifest-checkpoint](plugins/desk-tools/skills/manifest-checkpoint/SKILL.md) |
| Define a small assignment and its acceptance checks | [task-packet](plugins/desk-tools/skills/task-packet/SKILL.md), [local-bounded-task](plugins/desk-tools/skills/local-bounded-task/SKILL.md) |
| Check whether revised instructions preserve the original safeguards | [kernel-integrity](plugins/desk-tools/skills/kernel-integrity/SKILL.md) |

## Before using real material

Use only files you are authorized to share with the selected host and model. Review tool permissions before starting. The instructions guide model behavior, and the host controls access. Check quotations against the original documents and keep final approvals with the responsible person.

CLI discovery was checked with GitHub Copilot CLI 1.0.119-3 on Windows. Model and tool behavior varies by host. This check does not establish Desktop compatibility.
