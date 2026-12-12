from pathlib import Path


PAGE_WIDTH = 595.28   # A4 width in points
PAGE_HEIGHT = 841.89  # A4 height in points
MARGIN_LEFT = 48.0
MARGIN_RIGHT = 48.0
MARGIN_TOP = 56.0
MARGIN_BOTTOM = 54.0
CONTENT_WIDTH = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT

# Standard PDF Type 1 built-in fonts
FONT_REGULAR = "F1"  # Helvetica
FONT_BOLD = "F2"     # Helvetica-Bold
FONT_MONO = "F3"     # Courier

SEVERITY_COLORS = {
    "Critical": (0.75, 0.14, 0.14),
    "High": (0.82, 0.36, 0.08),
    "Medium": (0.72, 0.52, 0.04),
    "Low": (0.24, 0.36, 0.48),
}


def _sanitize_ascii(text: str) -> str:
    """Replace non-WinAnsi characters cleanly so built-in PDF fonts render predictably."""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u20b9": "INR ",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_escape(text: str) -> str:
    cleaned = _sanitize_ascii(text)
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap_text(text: str, font_size: float, max_width: float, *, mono: bool = False) -> list[str]:
    """Wrap paragraph text to fit within `max_width` points."""
    avg_char_width = font_size * (0.60 if mono else 0.50)
    max_chars = max(12, int(max_width / avg_char_width))
    lines: list[str] = []

    for paragraph in str(text or "").splitlines() or [""]:
        stripped = paragraph.strip()
        if not stripped:
            lines.append("")
            continue
        words = stripped.split()
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    lines.append(current)
                while len(word) > max_chars:
                    lines.append(word[:max_chars])
                    word = word[max_chars:]
                current = word
        if current:
            lines.append(current)
    return lines


class _PdfPageCanvas:
    """Low-level PDF page stream builder for text, rules, and filled boxes."""

    def __init__(self) -> None:
        self.ops: list[str] = []

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill_rgb: tuple[float, float, float] | None = None,
        stroke_rgb: tuple[float, float, float] | None = None,
        line_width: float = 0.6,
    ) -> None:
        self.ops.append("q")
        if fill_rgb is not None:
            self.ops.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb is not None:
            self.ops.append(f"{line_width:.2f} w")
            self.ops.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG")
        op = "B" if (fill_rgb and stroke_rgb) else ("f" if fill_rgb else "S")
        self.ops.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}")
        self.ops.append("Q")

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        rgb: tuple[float, float, float] = (0.80, 0.84, 0.88),
        width: float = 0.6,
    ) -> None:
        self.ops.append("q")
        self.ops.append(f"{width:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG")
        self.ops.append(f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")
        self.ops.append("Q")

    def text(
        self,
        x: float,
        y: float,
        value: str,
        *,
        font: str = FONT_REGULAR,
        size: float = 10.0,
        rgb: tuple[float, float, float] = (0.12, 0.16, 0.22),
    ) -> None:
        escaped = _pdf_escape(value)
        self.ops.append("BT")
        self.ops.append(f"/{font} {size:.1f} Tf")
        self.ops.append(f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg")
        self.ops.append(f"1 0 0 1 {x:.2f} {y:.2f} Tm")
        self.ops.append(f"({escaped}) Tj")
        self.ops.append("ET")

    def stream_bytes(self) -> bytes:
        return "\n".join(self.ops).encode("latin-1")


class AuditPdfDocument:
    """Multi-page PDF 1.4 document with flowing text, tables, TOC, and page numbers."""

    def __init__(self) -> None:
        self.pages: list[_PdfPageCanvas] = []
        self.current: _PdfPageCanvas | None = None
        self.cursor_y: float = PAGE_HEIGHT - MARGIN_TOP
        self.toc_entries: list[tuple[str, int]] = []

    def new_page(self) -> _PdfPageCanvas:
        page = _PdfPageCanvas()
        self.pages.append(page)
        self.current = page
        self.cursor_y = PAGE_HEIGHT - MARGIN_TOP
        return page

    def ensure_space(self, needed_height: float) -> _PdfPageCanvas:
        if self.current is None or (self.cursor_y - needed_height) < MARGIN_BOTTOM:
            return self.new_page()
        return self.current

    def register_section(self, title: str) -> None:
        page_num = len(self.pages)
        self.toc_entries.append((title, page_num))

    def draw_heading(self, title: str, *, level: int = 1) -> None:
        size = 15.0 if level == 1 else 11.5
        space_needed = 34.0 if level == 1 else 24.0
        page = self.ensure_space(space_needed)
        if level == 1:
            self.register_section(title)
            self.cursor_y -= 6.0
            page.text(
                MARGIN_LEFT,
                self.cursor_y,
                title,
                font=FONT_BOLD,
                size=size,
                rgb=(0.08, 0.19, 0.34),
            )
            self.cursor_y -= 5.0
            page.line(
                MARGIN_LEFT,
                self.cursor_y,
                PAGE_WIDTH - MARGIN_RIGHT,
                self.cursor_y,
                rgb=(0.18, 0.38, 0.62),
                width=1.0,
            )
            self.cursor_y -= 14.0
        else:
            self.cursor_y -= 4.0
            page.text(
                MARGIN_LEFT,
                self.cursor_y,
                title,
                font=FONT_BOLD,
                size=size,
                rgb=(0.14, 0.24, 0.38),
            )
            self.cursor_y -= 15.0

    def draw_paragraph(
        self,
        text: str,
        *,
        size: float = 9.5,
        leading: float = 13.5,
        bold: bool = False,
        indent: float = 0.0,
        rgb: tuple[float, float, float] = (0.15, 0.18, 0.24),
    ) -> None:
        font = FONT_BOLD if bold else FONT_REGULAR
        lines = wrap_text(text, size, CONTENT_WIDTH - indent)
        for line in lines:
            page = self.ensure_space(leading + 2.0)
            if line:
                page.text(MARGIN_LEFT + indent, self.cursor_y, line, font=font, size=size, rgb=rgb)
            self.cursor_y -= leading
        self.cursor_y -= 3.0

    def draw_table(
        self,
        headers: list[str],
        rows: list[list[str]],
        col_widths: list[float],
        *,
        font_size: float = 8.5,
    ) -> None:
        row_padding = 5.0
        line_h = font_size + 3.0

        def _render_row(cells: list[str], *, header: bool = False, shaded: bool = False) -> None:
            wrapped_cells = [
                wrap_text(str(cell), font_size, width - 8.0)
                for cell, width in zip(cells, col_widths)
            ]
            max_lines = max(len(c) for c in wrapped_cells) if wrapped_cells else 1
            row_h = max_lines * line_h + row_padding * 2
            page = self.ensure_space(row_h + 2.0)
            top_y = self.cursor_y
            bottom_y = top_y - row_h

            bg = (0.10, 0.22, 0.38) if header else ((0.96, 0.97, 0.99) if shaded else (1.0, 1.0, 1.0))
            page.rect(
                MARGIN_LEFT,
                bottom_y,
                sum(col_widths),
                row_h,
                fill_rgb=bg,
                stroke_rgb=(0.82, 0.85, 0.90),
                line_width=0.5,
            )

            x = MARGIN_LEFT
            txt_rgb = (1.0, 1.0, 1.0) if header else (0.14, 0.17, 0.22)
            font = FONT_BOLD if header else FONT_REGULAR
            for cell_lines, width in zip(wrapped_cells, col_widths):
                y = top_y - row_padding - font_size
                for ln in cell_lines:
                    page.text(x + 4.0, y, ln, font=font, size=font_size, rgb=txt_rgb)
                    y -= line_h
                x += width
            self.cursor_y = bottom_y

        _render_row(headers, header=True)
        for idx, row in enumerate(rows):
            _render_row(row, header=False, shaded=(idx % 2 == 1))
        self.cursor_y -= 10.0

    def draw_finding_block(self, finding: dict) -> None:
        severity = str(finding.get("risk_severity", "Low"))
        sev_rgb = SEVERITY_COLORS.get(severity, (0.24, 0.36, 0.48))

        lines_desc = wrap_text(finding.get("description", ""), 9.0, CONTENT_WIDTH - 16.0)
        lines_ev = wrap_text(finding.get("evidence_summary", ""), 9.0, CONTENT_WIDTH - 16.0)
        lines_act = wrap_text(finding.get("recommended_action_summary", ""), 9.0, CONTENT_WIDTH - 16.0)

        estimated_h = 62.0 + (len(lines_desc) + len(lines_ev) + len(lines_act)) * 12.0
        page = self.ensure_space(min(estimated_h, 240.0))

        # Header strip for finding
        header_h = 22.0
        y_bottom = self.cursor_y - header_h
        page.rect(
            MARGIN_LEFT,
            y_bottom,
            CONTENT_WIDTH,
            header_h,
            fill_rgb=(0.94, 0.96, 0.98),
            stroke_rgb=(0.78, 0.83, 0.89),
            line_width=0.6,
        )
        page.rect(MARGIN_LEFT + 4.0, y_bottom + 4.0, 56.0, 14.0, fill_rgb=sev_rgb)
        page.text(
            MARGIN_LEFT + 9.0,
            y_bottom + 7.5,
            severity.upper(),
            font=FONT_BOLD,
            size=8.0,
            rgb=(1.0, 1.0, 1.0),
        )
        title_str = f"[{finding.get('finding_id', '')}] {finding.get('title', '')}"
        page.text(
            MARGIN_LEFT + 66.0,
            y_bottom + 7.5,
            title_str[:88],
            font=FONT_BOLD,
            size=9.5,
            rgb=(0.08, 0.16, 0.28),
        )
        self.cursor_y = y_bottom - 12.0

        exposure = finding.get("financial_exposure")
        exposure_str = f"INR {exposure:,.2f}" if isinstance(exposure, (int, float)) else "N/A"
        meta_line = (
            f"Determination: {finding.get('determination', 'N/A')}  |  "
            f"Exposure: {exposure_str}  |  "
            f"Policy: {finding.get('applicable_policy_reference', 'N/A')}"
        )
        self.draw_paragraph(meta_line, size=8.5, leading=11.5, bold=True, indent=4.0, rgb=(0.24, 0.30, 0.38))
        self.draw_paragraph(f"Description: {finding.get('description', '')}", size=9.0, leading=12.0, indent=4.0)
        self.draw_paragraph(f"Evidence: {finding.get('evidence_summary', '')}", size=9.0, leading=12.0, indent=4.0)

        sample_ids = finding.get("affected_transaction_ids") or []
        if sample_ids:
            suffix = " (truncated)" if finding.get("transaction_ids_truncated") else ""
            self.draw_paragraph(
                f"Affected IDs{suffix}: {', '.join(sample_ids)}",
                size=8.5,
                leading=11.5,
                indent=4.0,
                rgb=(0.25, 0.25, 0.30),
            )

        self.draw_paragraph(
            f"Recommended Action: {finding.get('recommended_action_summary', '')}",
            size=9.0,
            leading=12.0,
            indent=4.0,
        )
        self.cursor_y -= 4.0

    def add_running_headers_and_footers(self, report_title: str) -> None:
        total = len(self.pages)
        for idx, page in enumerate(self.pages, start=1):
            if idx == 1:
                # Cover page footer only
                page.text(
                    MARGIN_LEFT,
                    28.0,
                    "CONFIDENTIAL - READ-ONLY AUTOMATED AUDIT REPORT",
                    font=FONT_REGULAR,
                    size=8.0,
                    rgb=(0.45, 0.50, 0.56),
                )
                page.text(
                    PAGE_WIDTH - MARGIN_RIGHT - 60.0,
                    28.0,
                    f"Page {idx} of {total}",
                    font=FONT_REGULAR,
                    size=8.0,
                    rgb=(0.45, 0.50, 0.56),
                )
                continue

            page.text(
                MARGIN_LEFT,
                PAGE_HEIGHT - 32.0,
                report_title,
                font=FONT_REGULAR,
                size=8.0,
                rgb=(0.45, 0.50, 0.56),
            )
            page.line(
                MARGIN_LEFT,
                PAGE_HEIGHT - 38.0,
                PAGE_WIDTH - MARGIN_RIGHT,
                PAGE_HEIGHT - 38.0,
                rgb=(0.86, 0.88, 0.92),
                width=0.5,
            )
            page.line(
                MARGIN_LEFT,
                38.0,
                PAGE_WIDTH - MARGIN_RIGHT,
                38.0,
                rgb=(0.86, 0.88, 0.92),
                width=0.5,
            )
            page.text(
                MARGIN_LEFT,
                25.0,
                "AuditPilot - Deterministic Findings Remain Source of Truth",
                font=FONT_REGULAR,
                size=8.0,
                rgb=(0.45, 0.50, 0.56),
            )
            page.text(
                PAGE_WIDTH - MARGIN_RIGHT - 60.0,
                25.0,
                f"Page {idx} of {total}",
                font=FONT_BOLD,
                size=8.0,
                rgb=(0.30, 0.36, 0.44),
            )

    def write(self, output_path: Path) -> Path:
        """Serialize the PDF document to disk with valid PDF 1.4 xref table."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        objects: list[bytes] = []

        # Object 1: Catalog, Object 2: Pages, Object 3..5: Fonts
        page_count = len(self.pages)
        first_page_obj = 6
        page_obj_nums = [first_page_obj + i * 2 for i in range(page_count)]

        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{n} 0 R" for n in page_obj_nums)
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("latin-1"))
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

        for idx, page in enumerate(self.pages):
            page_obj = first_page_obj + idx * 2
            content_obj = page_obj + 1
            stream = page.stream_bytes()
            page_dict = (
                f"<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                f"/Resources << /Font << /{FONT_REGULAR} 3 0 R /{FONT_BOLD} 4 0 R /{FONT_MONO} 5 0 R >> >> "
                f"/Contents {content_obj} 0 R >>"
            ).encode("latin-1")
            content_dict = (
                f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
                + stream
                + b"\nendstream"
            )
            objects.append(page_dict)
            objects.append(content_dict)

        chunks: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
        offsets: list[int] = [0]
        cursor = len(chunks[0])

        for obj_num, body in enumerate(objects, start=1):
            entry = f"{obj_num} 0 obj\n".encode("latin-1") + body + b"\nendobj\n"
            offsets.append(cursor)
            chunks.append(entry)
            cursor += len(entry)

        xref_offset = cursor
        xref_lines = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")]
        for off in offsets[1:]:
            xref_lines.append(f"{off:010d} 00000 n \n".encode("latin-1"))
        trailer = (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("latin-1")

        output_path.write_bytes(b"".join(chunks + xref_lines + [trailer]))
        return output_path
