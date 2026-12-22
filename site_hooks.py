"""The documentation site's build hook (mkdocs.yml): links that leave docs/ open the file on GitHub.

Pages link to config files, modules and folder READMEs with relative links, so they read
correctly on GitHub. The site holds only docs/, so the hook rewrites each such link into
{repo_url}/blob/main/<path>. The rewrite is a plain function, tested without MkDocs installed.
"""

import posixpath
import re

LINK = re.compile(r"\]\(([^)\s]+)\)")


def rewrite_links(markdown: str, page: str, repo_url: str) -> str:
    """markdown with every relative link from page (its path within docs/) that resolves
    outside docs/ pointed at repo_url's main branch, anchor kept. Other links are unchanged."""

    def rewrite(match: re.Match) -> str:
        target = match.group(1)
        path, _, anchor = target.partition("#")
        if not path or re.match(r"[a-z]+:", path):  # an anchor on this page, or a URL
            return match.group(0)
        resolved = posixpath.normpath(posixpath.join("docs", posixpath.dirname(page), path))
        if resolved.startswith("docs/"):
            return match.group(0)
        url = f"{repo_url.rstrip('/')}/blob/main/{resolved}"
        return f"]({url}#{anchor})" if anchor else f"]({url})"

    return LINK.sub(rewrite, markdown)


def on_page_markdown(markdown, page, config, **kwargs):
    return rewrite_links(markdown, page.file.src_uri, config["repo_url"])
