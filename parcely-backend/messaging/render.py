"""Turns a seller's or buyer's text into the HTML and plain text of an email.

The markup is the storefront's own (parcely-frontend components/richText.tsx), plus bare
http(s) links. Everything is escaped here, so no caller may pass text that already is.
Styles are inline and the layout is a table because that is what email clients support.
"""

import re
from html import escape

from messaging.schema import PLACEHOLDER

URL = r"https?://[^\s<>\"*]+"
# A URL is tried first, or the underscores in one would be read as italics.
INLINE = re.compile(rf"({URL})|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|_([^_\n]+)_")
LINK = re.compile(URL)
BULLET = re.compile(r"^- (.*)$")
NUMBERED = re.compile(r"^\d+\. (.*)$")

FONTS = {
    "Inter": "Inter,Helvetica,Arial,sans-serif",
    "Roboto": "Roboto,Helvetica,Arial,sans-serif",
    "Playfair Display": "'Playfair Display',Georgia,serif",
    "Roboto Mono": "'Roboto Mono',Menlo,Consolas,monospace",
}


def fill(text, values):
    """Replace {{placeholders}}. One with no value is left as typed."""
    return PLACEHOLDER.sub(lambda m: values.get(m[1], m[0]), text)


def subject_line(text, values):
    # A line break in a header is refused by Django, and a name or title can hold one.
    return " ".join(fill(text, values).split())[:200]


def _anchor(url, accent):
    bare = url.rstrip(".,;:!?)'")
    return (
        f'<a href="{escape(bare)}" style="color:{accent}">{escape(bare)}</a>'
        + escape(url[len(bare):])
    )


def _linked(text, accent):
    out, cursor = [], 0
    for match in LINK.finditer(text):
        out += [escape(text[cursor:match.start()]), _anchor(match[0], accent)]
        cursor = match.end()
    return "".join(out) + escape(text[cursor:])


def _inline(text, accent):
    out, cursor = [], 0
    for match in INLINE.finditer(text):
        url, bold, underline, italic = match.groups()
        out.append(escape(text[cursor:match.start()]))
        if url is not None:
            out.append(_anchor(url, accent))
        elif bold is not None:
            out.append(f"<strong>{_linked(bold, accent)}</strong>")
        elif underline is not None:
            out.append(f"<u>{_linked(underline, accent)}</u>")
        else:
            out.append(f"<em>{_linked(italic, accent)}</em>")
        cursor = match.end()
    return "".join(out) + escape(text[cursor:])


def _body_html(text, accent):
    runs = []  # (tag, [lines])
    for line in text.replace("\r\n", "\n").split("\n"):
        bullet, numbered = BULLET.match(line), NUMBERED.match(line)
        tag = "ul" if bullet else "ol" if numbered else "p"
        content = (bullet or numbered)[1] if (bullet or numbered) else line
        if not runs or runs[-1][0] != tag:
            runs.append((tag, []))
        runs[-1][1].append(content)

    out = []
    for tag, lines in runs:
        if tag == "p":
            inner = "<br>".join(_inline(line, accent) for line in lines)
            out.append(f'<p style="margin:0">{inner}</p>')
        else:
            items = "".join(f"<li>{_inline(line, accent)}</li>" for line in lines)
            out.append(f'<{tag} style="margin:0;padding-left:24px">{items}</{tag}>')
    return "".join(out)


def _on(color):
    """Black or white, whichever is readable on this colour."""
    digits = color[1:]
    if len(digits) == 3:
        digits = "".join(d * 2 for d in digits)
    r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
    return "#000000" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"


def html_email(body, style, *, store_name, logo_url=None, button=None, footer=()):
    """`button` is (label, url). `footer` is lines of text, or (label, url) for a link."""
    background, color, accent = (
        style["background_color"], style["font_color"], style["accent_color"],
    )
    header = (
        f'<img src="{escape(logo_url)}" alt="{escape(store_name)}" '
        'style="display:block;max-height:64px;max-width:200px">'
        if logo_url
        else f'<strong style="font-size:20px">{escape(store_name)}</strong>'
    )
    action = ""
    if button:
        label, url = button
        action = (
            f'<tr><td style="padding:8px 32px 24px"><a href="{escape(url)}" '
            f'style="display:inline-block;padding:10px 18px;border-radius:6px;'
            f'background:{accent};color:{_on(accent)};text-decoration:none">'
            f"{escape(label)}</a></td></tr>"
        )
    notes = "<br>".join(
        escape(line) if isinstance(line, str)
        else f'<a href="{escape(line[1])}" style="color:{color}">{escape(line[0])}</a>'
        for line in footer
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width"></head>'
        f'<body style="margin:0;background:{background}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'bgcolor="{background}"><tr><td align="center" style="padding:24px 12px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:600px;border-top:4px solid {accent};color:{color};'
        f"font-family:{FONTS[style['font_family']]};font-size:16px;line-height:1.5\">"
        f'<tr><td style="padding:24px 32px 8px">{header}</td></tr>'
        f'<tr><td style="padding:16px 32px">{_body_html(body, accent)}</td></tr>'
        f"{action}"
        f'<tr><td style="padding:16px 32px;font-size:12px;opacity:.75">{notes}</td></tr>'
        "</table></td></tr></table></body></html>"
    )


def plain_text(body, *, button=None, footer=()):
    """The body as typed: its markup already reads naturally as plain text."""
    parts = [body]
    if button:
        parts.append(f"{button[0]}: {button[1]}")
    if footer:
        parts.append("\n".join(
            line if isinstance(line, str) else f"{line[0]}: {line[1]}" for line in footer
        ))
    return "\n\n".join(parts)
