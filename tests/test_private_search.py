"""Every agent and skill that can reach the web keeps private details out of what it sends there.

Run from the repository root:

    python -m unittest discover -s tests -v

Standard library only; Python 3.8+.
"""
import os
import unittest

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins", "desk-tools")
AGENTS = os.path.join(PLUGIN, "com.github.copilot", "agents")

RULE = "Keep private details out of search queries and web addresses:"
WHAT_IT_COVERS = "names, case facts or account details. If a lookup needs them, ask the user first."
# These two already bar web use altogether unless the run or the packet authorizes it.
STRICTER = {
    "desk-inventory-manifest": "Do not send source material to web, network, MCP, or external-service tools",
    "desk-local-worker": "Do not use web, network, MCP, or external-service tools unless",
}
SKILLS = ("focused-research", "fast-desk")


def read(path):
    with open(path, encoding="utf-8") as handle:
        _, frontmatter, body = handle.read().split("---\n", 2)
    return frontmatter.splitlines(), body


def can_reach_the_web(frontmatter):
    """An agent with no tools list gets every tool; one with a list needs `web` in it."""
    if "tools:" not in frontmatter:
        return True
    start = frontmatter.index("tools:") + 1
    for line in frontmatter[start:]:
        if not line.startswith("  - "):
            return False
        if line[4:].strip() == "web":
            return True
    return False


class PrivateSearchTests(unittest.TestCase):
    def test_every_web_capable_agent_has_a_rule(self):
        checked = []
        for filename in sorted(os.listdir(AGENTS)):
            name = filename[: -len(".agent.md")]
            frontmatter, body = read(os.path.join(AGENTS, filename))
            if not can_reach_the_web(frontmatter):
                continue
            checked.append(name)
            with self.subTest(agent=name):
                if name in STRICTER:
                    self.assertIn(STRICTER[name], body)
                else:
                    self.assertIn(RULE, body)
                    self.assertIn(WHAT_IT_COVERS, body)
        self.assertGreaterEqual(len(checked), 12, checked)
        self.assertNotIn("desk-image", checked)

    def test_research_skills_have_the_rule(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                _, body = read(os.path.join(PLUGIN, "skills", name, "SKILL.md"))
                self.assertIn(RULE, body)
                self.assertIn(WHAT_IT_COVERS, body)


if __name__ == "__main__":
    unittest.main()
