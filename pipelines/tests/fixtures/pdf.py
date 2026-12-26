"""Small PDFs drawn line by line, since a real prospectus prints the names of private people."""

from collections.abc import Sequence

type Table = Sequence[Sequence[str | None]]

PAGE = (612, 792)
LEFT, TOP, LINE = 36, 700, 10


def pdf(*pages: bytes) -> bytes:
    """A document of the pages given, each a content stream."""
    count = len(pages)
    kids = " ".join(f"{4 + 2 * at} 0 R" for at in range(count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for at, content in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE[0]} {PAGE[1]}]"
            f" /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * at} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    body, places = b"%PDF-1.4\n", []
    for number, written in enumerate(objects, 1):
        places.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, written)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return body + (
        b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF"
        % (len(objects) + 1, table, len(objects) + 1, len(body))
    )


def text(line: str, left: float, bottom: float, size: float = 7) -> bytes:
    escaped = line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    return b"BT /F1 %.1f Tf %.1f %.1f Td (%s) Tj ET\n" % (
        size,
        left,
        bottom,
        escaped.encode("cp1252"),
    )


def prose(*lines: str) -> bytes:
    """A page of running text, long enough to be told from a scanned one."""
    filled = [*lines, *["The offer is made through the book building process."] * 8]
    return b"".join(text(line, LEFT, TOP + 60 - LINE * at) for at, line in enumerate(filled))


def ruled(rows: Table, widths: Sequence[int], below: Table = ()) -> bytes:
    """A table with a ruled box around every cell, under the rows of another where one stands above.
    A cell of None joins the one before it."""
    drawn, top = b"0.5 w\n", TOP - 60 - sum(map(_height, below))
    for row in rows:
        left, at, height = LEFT, 0, _height(row)
        while at < len(row):
            span = 1
            while at + span < len(row) and row[at + span] is None:
                span += 1
            width = sum(widths[at : at + span])
            drawn += b"%d %d %d %d re S\n" % (left, top - height, width, height)
            for number, line in enumerate((row[at] or "").split("\n"), 1):
                drawn += text(line, left + 3, top - LINE * number)
            left += width
            at += span
        top -= height
    return drawn


def _height(row: Sequence[str | None]) -> int:
    return LINE * max(len((cell or "").split("\n")) for cell in row) + 6
