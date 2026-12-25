# Make images on your own computer

[Desk Image](../plugins/desk-tools/com.github.copilot/agents/desk-image.agent.md) makes pictures with [ComfyUI](https://github.com/Comfy-Org/ComfyUI) from a description, a ComfyUI template or a workflow you saved. The commands below are for Windows PowerShell.

What has been checked:

- On Windows, with a manual install of ComfyUI 0.44.2 and Copilot CLI, the tools loaded and reached ComfyUI. That run made no picture, because the Z-Image Turbo files were not installed.
- On the same computer, `comfy-mcp` made a picture with DreamShaper XL Turbo when called directly, without the agent.
- The SDXL fallback below was written after that run. Its setting names were checked against ComfyUI's published template, but the agent has not yet made a picture with it.
- The GitHub Copilot desktop app has not been tested.

## Set up once

You need ComfyUI, Python 3.10 or later, and Desk Tools 0.5.7 or later.

1. Install ComfyUI's local server and its command line tool in their own environment. This leaves your other Python packages as they are; installing them straight into your main Python can upgrade a package that other tools depend on. [uv](https://docs.astral.sh/uv/) does this, and installing `uv` itself adds nothing else.

```powershell
py -m pip install uv
```

```powershell
py -m uv tool install comfy-mcp --with-executables-from comfy-cli
```

```powershell
py -m uv tool update-shell
```

Then open a new PowerShell window.

2. Check that PowerShell can find them.

```powershell
Get-Command comfy-mcp, comfy
```

If either is missing, add the folder the install message names to your `PATH`, then open a new PowerShell window.

3. Have an image model installed. A plain request uses ComfyUI's Z-Image Turbo text to image template if its model is there; to get it, open that template once in ComfyUI and download the models it asks for. Without it, the agent uses a Stable Diffusion XL checkpoint you already have, such as DreamShaper XL, through ComfyUI's SDXL template, and tells you which one. Name a checkpoint in your request to choose it. If you would rather use your own setup, save a workflow and name it in your request.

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

## If ComfyUI is not on port 8188

The usual address is `http://127.0.0.1:8188`. The agent can also find the ComfyUI desktop app on another port, but then a quick picture may not download at first, and freeing memory fails. ComfyUI still keeps the picture in its own output folder. The agent gives you a link to it, and if you ask again after a minute it can usually save a copy. To avoid both problems, set the address before you start Copilot, changing the port to yours:

```powershell
$env:COMFY_LOCAL_URL = "http://127.0.0.1:8000"
```

The desktop app can use a different port after a restart, so check this setting if it stops working. Use the same setting for any other address.

## What it will not do

- It does not edit or upscale a picture you supply.
- It does not install, download or update anything, including missing models.
- It does not run paid ComfyUI partner models. The paid-model tool is not loaded. Paid templates and workflows are refused unless a spending flag is set, and the agent is told never to set it; that second safeguard is an instruction to the model, not a technical block.
- It cannot tell whether a custom node in your own workflow calls a paid service. Only ComfyUI's partner models are caught.

The agent ignores `COMFYUI_URL` and `COMFYUI_HOST`, so a remote server set there is not used. `COMFY_LOCAL_URL` is used, so point it only at a machine you mean to send your requests to.

## Choosing the chat model

The chat model and the image model share your graphics memory. On a smaller card, run `desk-image` on a cloud model. It sends about 10,000 estimated input tokens before your request, and one picture takes several requests, so the total is higher: the Windows run above, which tried several templates and failed, used about 146,000. Your image descriptions then go to that provider.

## Licenses

`comfy-mcp` is licensed AGPL-3.0-or-later or commercially, and `comfy-cli` GPL-3.0. You install them yourself; Desk Tools is MIT licensed and includes none of their code. The agent turns off `comfy-cli` usage tracking by setting `DO_NOT_TRACK=1` for the server.
