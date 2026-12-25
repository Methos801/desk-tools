"""Pins what the Desk Image agent may use and the safeguards its instructions must keep."""
import os
import unittest

AGENT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "plugins", "desk-tools", "com.github.copilot", "agents", "desk-image.agent.md",
)

GUIDE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "local-images.md")

# Everything comfy-mcp offers beyond these stays unloaded, including paid and install tools.
ALLOWED = [
    "server_info", "search_models", "search_templates", "generate_image", "run_template",
    "run_workflow", "job", "fetch_outputs", "free_memory",
]

SAFEGUARDS = [
    "If you have no `comfy` tools, the `comfy-mcp` server did not start.",
    "Call `search_models` with no arguments.",
    "Never set `confirm_spend`, and never run a template marked `API`.",
    "Do not install, download, update, start or stop anything.",
    "Never say an image was made unless `job` reported it `completed` with outputs.",
    "Do not substitute one silently.",
    "If `fetch_outputs` fails, do not call the run a failure.",
    "call `job` with action `status`, then `fetch_outputs` again.",
    "its `checkpoint` argument does not work.",
    "Pass the user's description as the prompt word for word.",
    "Do not try any other template or model unless the user asks.",
]


def read_agent():
    with open(AGENT, encoding="utf-8") as handle:
        text = handle.read()
    _, frontmatter, body = text.split("---\n", 2)
    return frontmatter.splitlines(), body


def block_list(lines, header):
    """The "- value" items under a header line, at the next indent level."""
    start = lines.index(header) + 1
    indent = " " * (len(header) - len(header.lstrip()) + 2) + "- "
    items = []
    for line in lines[start:]:
        if not line.startswith(indent):
            break
        items.append(line[len(indent):].strip())
    return items


class DeskImageTests(unittest.TestCase):
    def test_agent_may_use_only_the_listed_image_tools(self):
        lines, _ = read_agent()
        self.assertEqual(block_list(lines, "tools:"), ["comfy/" + name for name in ALLOWED])

    def test_server_loads_only_the_same_tools(self):
        lines, _ = read_agent()
        self.assertEqual(block_list(lines, "    tools:"), ALLOWED)

    def test_server_belongs_to_this_agent_with_telemetry_off(self):
        lines, _ = read_agent()
        for line in ("mcp-servers:", "  comfy:", "    command: comfy-mcp", '      DO_NOT_TRACK: "1"'):
            self.assertIn(line, lines)

    def test_settings_that_would_send_work_to_another_machine_are_blanked(self):
        lines, _ = read_agent()
        for line in ('      COMFYUI_URL: ""', '      COMFYUI_HOST: ""'):
            self.assertIn(line, lines)

    def test_install_advice_does_not_change_the_users_python_packages(self):
        _, body = read_agent()
        with open(GUIDE, encoding="utf-8") as handle:
            guide = handle.read()
        for text in (body, guide):
            self.assertIn("uv tool install comfy-mcp --with-executables-from comfy-cli", text)
            self.assertNotIn("pip install comfy-mcp", text)

    def test_installed_sdxl_checkpoint_is_used_with_every_setting_it_needs(self):
        """The template's own negative prompt asks for no color, and its seed never changes."""
        _, body = read_agent()
        for text in ("image_sdxl_simple", "`10.text`", "`11.text`", "`15.ckpt_name`", "`12.seed`",
                     "`12.steps` 8", "`12.cfg` 2", "`12.sampler_name` `dpmpp_sde`"):
            with self.subTest(text=text):
                self.assertIn(text, body)
        self.assertIn("say which model made the picture", body)

    def test_a_named_checkpoint_is_not_lost_to_the_tool_that_cannot_take_one(self):
        _, body = read_agent()
        self.assertIn("If the user names a checkpoint, go straight to the SDXL section below.", body)

    def test_the_choice_of_checkpoint_needs_only_file_names(self):
        """`search_models` returns names without dates, so "newest" cannot be told."""
        _, body = read_agent()
        for text in ("prefer a name containing `turbo`, then the highest version number", "`refiner`"):
            self.assertIn(text, body)
        self.assertNotIn("newest", body)

    def test_the_report_gives_the_real_reason_for_the_fallback(self):
        _, body = read_agent()
        self.assertIn("why Z-Image Turbo was not used", body)

    def test_install_advice_includes_putting_the_tools_on_path(self):
        _, body = read_agent()
        self.assertIn("py -m uv tool update-shell", body)

    def test_the_finished_picture_is_not_sent_to_the_chat_model(self):
        """`inline_images` puts the image itself into the conversation, which may be a cloud model's."""
        _, body = read_agent()
        self.assertIn("Never set `inline_images`", body)

    def test_the_model_cannot_start_it_on_its_own(self):
        lines, _ = read_agent()
        self.assertIn("disable-model-invocation: true", lines)

    def test_plugin_declares_no_server_for_other_agents(self):
        plugin = os.path.dirname(os.path.dirname(os.path.dirname(AGENT)))
        self.assertFalse(os.path.exists(os.path.join(plugin, "mcp.json")))
        self.assertFalse(os.path.exists(os.path.join(plugin, ".mcp.json")))

    def test_safeguards_are_present(self):
        _, body = read_agent()
        for sentence in SAFEGUARDS:
            with self.subTest(sentence=sentence[:50]):
                self.assertIn(sentence, body)


if __name__ == "__main__":
    unittest.main()
