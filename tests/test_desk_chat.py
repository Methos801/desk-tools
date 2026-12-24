"""Pins what the Desk Chat agent may use and the safeguards its instructions must keep."""
import os
import unittest

AGENT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "plugins", "desk-tools", "com.github.copilot", "agents", "desk-chat.agent.md",
)

SAFEGUARDS = [
    "Start with the conversation. For ordinary questions, answer directly without tools.",
    "Read a file only when the user identifies it and the answer depends on it. Stay within the requested material.",
    "Use web search only when a current or uncertain fact needs checking. Cite the sources you use.",
    "If no search tool is available, say so.",
    "Cite only pages you actually opened.",
    "Keep private details out of search queries and web addresses",
    "ask the user first.",
    "Leave files and settings unchanged. Never run commands, install software, or delegate work. "
    "Do not invoke a skill to bypass these limits.",
    "explain the limit briefly and suggest switching to `desk-general` or `desk-code-fast`. "
    "Never imply that you performed the action.",
]


def read_agent():
    with open(AGENT, encoding="utf-8") as handle:
        text = handle.read()
    _, frontmatter, body = text.split("---\n", 2)
    return frontmatter.splitlines(), body


class DeskChatTests(unittest.TestCase):
    def test_tools_are_read_and_web_only(self):
        lines, _ = read_agent()
        start = lines.index("tools:") + 1
        tools = []
        for line in lines[start:]:
            if not line.startswith("  - "):
                break
            tools.append(line[4:].strip())
        self.assertEqual(tools, ["read", "web"])

    def test_the_model_cannot_start_it_on_its_own(self):
        lines, _ = read_agent()
        self.assertIn("disable-model-invocation: true", lines)

    def test_safeguards_are_present(self):
        _, body = read_agent()
        for sentence in SAFEGUARDS:
            with self.subTest(sentence=sentence[:50]):
                self.assertIn(sentence, body)


if __name__ == "__main__":
    unittest.main()
