# Desk Chat on a local model

This is for running [Desk Chat](../plugins/desk-tools/com.github.copilot/agents/desk-chat.agent.md) on a model served by Ollama on your own computer. The commands are for Windows PowerShell.

What has been checked: the sizes below were measured with GitHub Copilot CLI 1.0.129 on Linux against a stand-in model. No real local model, Windows computer or GitHub Copilot desktop app was tested.

## 1. Give the model enough room

Ollama's [context length documentation](https://docs.ollama.com/context-length) says the default depends on graphics memory: 4,000 tokens under 24 GiB, 32,000 from 24 to 48 GiB, and 256,000 at 48 GiB or more. Most Copilot setups send more than 4,000 tokens before your question (see the table below), so raise the limit first.

The quickest way is the context length slider in the Ollama app's settings.

To set it with an environment variable instead:

1. Quit Ollama from the taskbar.
2. Open Windows Settings and search for **environment variables**.
3. Choose **Edit environment variables for your account**.
4. Add a variable named `OLLAMA_CONTEXT_LENGTH` with the value `32768`, then select OK.
5. Start Ollama again from the Start menu.

32,768 leaves room for Desk Chat, your conversation and a short web page. Ollama recommends at least 64,000 for web search and agent work, so use `65536` if your graphics card has the memory.

After your first message, check what was loaded:

```powershell
ollama ps
```

`CONTEXT` should show the number you set. `PROCESSOR` should show `100% GPU`. A share on the CPU usually means slow replies; choose a smaller model or a shorter context.

Choose a model that supports tool calling. Desk Chat needs it to open a file or a web page.

## 2. Start Desk Chat

### In Copilot CLI

In PowerShell, from the folder that contains `plugins`:

```powershell
$plugin = (Resolve-Path .\plugins\desk-tools).Path
```

```powershell
copilot --plugin-dir "$plugin" --agent desk-tools:desk-chat
```

Type `/model` and pick your model under **Local and self-hosted**. Copilot looks for Ollama on this computer at `http://127.0.0.1:11434`; press Ctrl+R in that list to scan again.

Copilot may not know your model's real limit. Its help says to set the model's `maxPromptTokens` to match the server's context size. Saved models are kept in `providers.json` in your Copilot home folder, which is `.copilot` in your user folder unless you moved it. Start a new chat for each topic so a long conversation does not overflow.

For the smallest prompt, start it this way instead:

```powershell
copilot --plugin-dir "$plugin" --agent desk-tools:desk-chat '--available-tools=view,web_fetch'
```

Keep the quotes: without them PowerShell splits the list at the comma. This also removes the skill and database tools, and any web search tool that signing in might provide.

### In the GitHub Copilot app

These steps have not been checked against GitHub's pages or the app. They come from a search summary of GitHub's [announcement of local model support](https://github.blog/changelog/2026-06-23-github-copilot-app-support-for-byok); GitHub's [how-to page](https://docs.github.com/en/copilot/how-tos/github-copilot-app/use-byok-models) is the one to follow if they differ.

1. Sign in to the app with a GitHub account. A Copilot plan is not required for your own model.
2. Open **Settings**, then **Model Providers**, and add Ollama with the host `http://127.0.0.1:11434`.
3. Install Desk Tools for the app. This takes the version on the repository's default branch, and Copilot CLI 1.0.129 warns that direct installs are deprecated.

```powershell
copilot plugin install Methos801/desk-tools:plugins/desk-tools
```

4. Start a new chat, choose `desk-chat` before the first message, and pick your local model.

## 3. Know what web lookups can do

| How Copilot is running | What Desk Chat can do |
| --- | --- |
| Local model, not signed in to GitHub | Open a page whose address it knows. It has no search tool. |
| `COPILOT_OFFLINE=true` | No web access. |
| Signed in to GitHub | Not tested. |

A search query or web address leaves your computer even when the model is local. Desk Chat is told to keep file text, names and case facts out of them. That is an instruction to the model, not a technical block.

## How much is sent before your question

Estimated input tokens (characters divided by four), with Desk Tools loaded:

| Setup | Estimated tokens |
| --- | --- |
| `desk-general` | 18,500 |
| Default agent | 16,600 |
| `desk-chat` | 5,300 |
| `desk-chat` with `--available-tools=view,web_fetch` | 3,100 |

To measure Desk Tools on your computer, you need Python 3.8 or later and Copilot CLI. From the repository folder:

```powershell
python tools\measure_prompt.py --plugin-dir plugins\desk-tools -- --agent desk-tools:desk-chat
```

It runs Copilot against a stand-in model on your computer, so no real model is used. Your own settings, plugins and skills are left out of the count. Copilot may still use a GitHub sign-in it finds; add `--offline` before the `--` to prevent that, which also leaves web tools out.
