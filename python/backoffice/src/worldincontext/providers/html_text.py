"""The plain text of a small piece of HTML, that is never shown as HTML."""

import re
from html.parser import HTMLParser

#: Each of these starts a new paragraph.
_BLOCKS = {"p", "div", "br", "li", "ul", "ol", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pieces = []

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCKS:
            self.pieces.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if tag in _BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data):
        self.pieces.append(data)


def to_text(html):
    """One line per paragraph, without any tag."""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    lines = (" ".join(line.split()) for line in re.split(r"[\r\n]+", "".join(reader.pieces)))
    return "\n".join(line for line in lines if line.strip("- "))
