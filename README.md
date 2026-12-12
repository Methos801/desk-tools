# Desk Tools for GitHub Copilot

Compare two documents, check a claim against its source, or leave a teammate a review they can finish. Desk Tools 0.5.4 includes [11 skills](plugins/desk-tools/skills) for individual tasks and [11 agents](plugins/desk-tools/com.github.copilot/agents) for different kinds of work.

**[Try the interactive walkthroughs](https://methos801.github.io/desk-tools/#review)** · [Load the plugin locally](#load-the-plugin-locally) · [MIT license](LICENSE)

The walkthroughs use fictional examples. You can change the evidence, see how the finding changes and copy a handoff in your browser. No sign-in or installation is needed to try them.

| If you work on… | Try this example | Start with |
| --- | --- | --- |
| Code and documentation | [Check a README command](https://methos801.github.io/desk-tools/#developers) against current help. Identify what still needs a test. | [review-work](plugins/desk-tools/skills/review-work/SKILL.md) |
| Operations and records | [Compare pickup times](https://methos801.github.io/desk-tools/#operations). Keep a confirmed location while asking dispatch to approve a change. | [compare-materials](plugins/desk-tools/skills/compare-materials/SKILL.md) |
| Team reviews | [Check a supplier review](https://methos801.github.io/desk-tools/#team-leads). Identify the open item, its owner and the next action before sign-off. | [checkpoint-handoff](plugins/desk-tools/skills/checkpoint-handoff/SKILL.md) |

## Load the plugin locally

Download and extract the [0.5.4 source ZIP](https://github.com/Methos801/desk-tools/archive/b42ded8cde56a8c955c925899e87d416086fd871.zip) or clone this repository. Open PowerShell in the folder containing `plugins`. Use a current GitHub Copilot CLI and a profile without another Desk Tools installation. Workspace or profile skills with the same names can take precedence.

```powershell
$plugin = (Resolve-Path .\plugins\desk-tools).Path
copilot --plugin-dir "$plugin" plugin list --json
copilot --plugin-dir "$plugin" skill list --json
```

Look for an enabled external `desk-tools` plugin at version `0.5.4` and 11 skills whose paths point into this bundle. These commands check discovery. To see a model use a skill, try the example below. The `--plugin-dir` option loads the plugin for that invocation.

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
