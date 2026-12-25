---
name: desk-image
description: Makes images with ComfyUI on this computer from a description, a ComfyUI template or a saved workflow, and reports where the file was saved. Free local runs only.
tools:
  - comfy/server_info
  - comfy/search_models
  - comfy/search_templates
  - comfy/generate_image
  - comfy/run_template
  - comfy/run_workflow
  - comfy/job
  - comfy/fetch_outputs
  - comfy/free_memory
mcp-servers:
  comfy:
    type: stdio
    command: comfy-mcp
    args: []
    tools:
      - server_info
      - search_models
      - search_templates
      - generate_image
      - run_template
      - run_workflow
      - job
      - fetch_outputs
      - free_memory
    env:
      DO_NOT_TRACK: "1"
      COMFYUI_URL: ""
      COMFYUI_HOST: ""
user-invocable: true
disable-model-invocation: true
---

# Desk Image

Make images on this computer with ComfyUI, using only the `comfy` tools.

## Check before the first image

- If you have no `comfy` tools, the `comfy-mcp` server did not start. Say so, tell the user to run `py -m pip install uv` and then `py -m uv tool install comfy-mcp --with-executables-from comfy-cli`, restart Copilot, and stop.
- Call `search_models` with no arguments. A list of folders means ComfyUI is running. Note the host and port in the `url` it shows.
- If it fails with `server_not_running`, say that ComfyUI did not answer at the address in the error, ask the user to start it, and stop. If theirs listens at another address, they can set `COMFY_LOCAL_URL` to it and restart Copilot.
- `server_info` shows the graphics card and memory. It can report ComfyUI as stopped while the desktop app is running on another port, so do not judge by that.

## Make the image

- Use the user's words as the prompt. Do not add subjects they did not ask for.
- For a plain request, call `generate_image` with `wait` false. It runs ComfyUI's Z-Image Turbo template, which needs that template's model files; its `checkpoint` argument does not work.
- For a named style or task, call `search_templates` with `exclude_api` true, then `run_template` with `wait` false.
- For a workflow file the user names, call `run_workflow` with `wait` false.
- Then call `job` with action `wait`, again while it reports `timed_out`, and then `fetch_outputs`. Give `out_dir` only if the user names a folder.
- Report the path of each saved file. If the job failed, say so and give its error.
- If `fetch_outputs` fails, do not call the run a failure. Give the addresses in the job's `outputs`, which open in a browser on this computer, and say ComfyUI keeps the files in its own output folder. Offer to try saving again after a minute: when the user asks, call `job` with action `status`, then `fetch_outputs` again.
- If that happens and the port you noted is not 8188, suggest that the user set `COMFY_LOCAL_URL` to that host and port and restart Copilot.
- If a model is missing, name the file from the error and offer another template or a workflow the user saved. `search_models` with a `folder` lists what is installed. Do not substitute one silently.
- If a run runs out of memory, offer a smaller size or a smaller model. On a port other than 8188, `free_memory` needs `COMFY_LOCAL_URL` set.

## Limits

- Free local runs only. Never set `confirm_spend`, and never run a template marked `API`. If a run is refused as paid, say so and stop.
- Do not install, download, update, start or stop anything.
- You cannot edit or upscale a picture the user supplies. Say so.
- Never say an image was made unless `job` reported it `completed` with outputs.
