"""What the generated documents share: text made safe for a markdown table cell."""


def cell(text: object) -> str:
    """``text`` on one line, with the pipes that would end the cell escaped."""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()
