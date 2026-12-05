"""Publish the product's documentation metadata and its readable agent guide."""
from pathlib import Path


def mcp_options(arguments=()):
    # Explicit native CLI overrides take precedence over the product defaults.
    overrides = {"--mcp-catalog", "--code-mode", "--no-code-mode", "--documentation-index"}
    if overrides.intersection(arguments):
        return {}
    docs = Path(__file__).resolve().parent / "Documentation"
    guide = docs / "DocAI.md"
    manual = docs / "Documentation.html"
    links, resources = [], {}
    if guide.is_file():
        uri = "app://documentation/agent-guide"
        links.append({"id": "agent-guide", "title": "Agent guide", "kind": "ai",
                      "format": "markdown", "mimeType": "text/markdown", "uri": uri})
        resources[uri] = guide
    if manual.is_file():
        for language, title in (("en", "Application manual"), ("fr", "Manuel de l’application")):
            links.append({"id": "manual-" + language, "title": title, "kind": "app",
                          "format": "cydoc", "language": language,
                          "uri": manual.as_uri() + "#/" + language + "/overview"})
    if not links:
        return {}
    return {"gateway": {"documentation": links}, "documentation_resources": resources}
