"""Tiny Markdown to HTML for privacy.md (doc 20 §4.3). Python 3 standard library only.

Supports # ## ### headings (as h1-h3), paragraphs (lines joined until a blank line), "- "
bullet lists, **bold** and [text](https://...) links. Only https links become links; any
other link text stays plain. Text is HTML-escaped before any markup is added, so raw HTML
in the source shows as text.
"""
import html
import re

BOLD = re.compile(r"\*\*(.+?)\*\*")
LINK = re.compile(r"\[([^\]\n]+)\]\((https://[^)\s]+)\)")
HEADING = re.compile(r"^(#{1,3}) (.+)$")


def inline(text):
    s = html.escape(text, quote=True)
    s = BOLD.sub(r"<strong>\1</strong>", s)
    return LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', s)


def to_html(md):
    out, para, items = [], [], []

    def flush_para():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    def flush_list():
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in md.splitlines():
        line = raw.strip()
        heading = HEADING.match(line)
        if heading:
            flush_para()
            flush_list()
            level = len(heading.group(1))
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
        elif line.startswith("- "):
            flush_para()
            items.append(line[2:].strip())
        elif not line:
            flush_para()
            flush_list()
        else:
            flush_list()
            para.append(line)
    flush_para()
    flush_list()
    return "\n".join(out) + "\n" if out else ""
