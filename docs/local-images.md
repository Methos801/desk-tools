# Make images on your own computer

[Desk Image](../plugins/desk-tools/com.github.copilot/agents/desk-image.agent.md) makes pictures with [ComfyUI](https://github.com/Comfy-Org/ComfyUI) from a description, a ComfyUI template or a workflow you saved. The commands below are for Windows PowerShell.

What has been checked: with GitHub Copilot CLI 1.0.129 on Linux, the agent loaded its nine tools, and a call reached a stand-in ComfyUI on the default port and on the desktop app's port. No real ComfyUI, Windows computer or GitHub Copilot desktop app was tested, and no image has been generated.

## Set up once

You need ComfyUI, Python 3.10 or later, and Desk Tools 0.5.7 or later.

1. Install ComfyUI's local server and its command line tool.

```powershell
py -m pip install comfy-mcp comfy-cli
```

2. Check that PowerShell can find them.

```powershell
Get-Command comfy-mcp, comfy
```

If either is missing, add Python's `Scripts` folder to your `PATH`; the install message names it. Then open a new PowerShell window.

3. If your ComfyUI was not installed with `comfy`, point the tool at its folder once. Use your own folder in place of `C:\ComfyUI`.

```powershell
comfy set-default "C:\ComfyUI"
```

## Make an image

Start ComfyUI. Then, from the folder that contains `plugins`:

```powershell
$plugin = (Resolve-Path .\plugins\desk-tools).Path
```

```powershell
copilot --plugin-dir "$plugin" --agent desk-tools:desk-image
```

Ask for something plain first:

> Make an image of a red bicycle against a white wall.

The agent checks that ComfyUI answers, runs the job and reports where each file was saved, usually an `outputs` folder inside the folder you started Copilot in.

## If it says ComfyUI is not running

The ComfyUI desktop app and the usual address, `http://127.0.0.1:8188`, are looked for automatically. For any other address, set it before you start Copilot, changing the port to yours:

```powershell
$env:COMFY_LOCAL_URL = "http://127.0.0.1:8189"
```

## What it will not do

- It does not edit or upscale a picture you supply.
- It does not install, download or update anything, including missing models.
- It does not run paid ComfyUI partner models. The paid-model tool is not loaded. Paid templates and workflows are refused unless a spending flag is set, and the agent is told never to set it; that second safeguard is an instruction to the model, not a technical block.

## Choosing the chat model

The chat model and the image model share your graphics memory. On a smaller card, run `desk-image` on a cloud model. It sends about 9,500 estimated input tokens before your request, and your image descriptions then go to that provider.

## Licenses

`comfy-mcp` is licensed AGPL-3.0-or-later or commercially, and `comfy-cli` GPL-3.0. You install them yourself; Desk Tools is MIT licensed and includes none of their code. The agent turns off `comfy-cli` usage tracking by setting `DO_NOT_TRACK=1` for the server.
