"""Versioned commercial templates. Pass only a single authorized document snapshot."""

from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from textwrap import wrap
from xml.sax.saxutils import escape

EVENT = "Entrepreneurial Extravangza"
TEMPLATE_VERSION = "2026.1"
LAKH_PAISE = 10_000_000

# Each named scope is a separately awardable right in the Bengaluru scenario.
_PACKAGES = [
    (
        "title",
        "Title",
        19,
        0,
        "Summit presenting rights and primary stage placement",
        ["Summit-wide"],
    ),
    (
        "co-title",
        "Co-title",
        11,
        0,
        "Secondary event naming and an agreed flagship activation",
        ["Summit-wide secondary naming"],
    ),
    (
        "platinum",
        "Platinum",
        6,
        0,
        "Flagship activation and premium exhibition stall",
        ["Premium stall A", "Premium stall B"],
    ),
    (
        "gold",
        "Gold",
        4,
        0,
        "An activation zone and promotion in the agreed event channels",
        ["Activation zone A", "Activation zone B", "Activation zone C"],
    ),
    (
        "expo",
        "Startup Expo lead",
        6,
        0,
        "Expo naming, gate placement, exhibit space and scheduled founder meetings",
        ["Startup Expo"],
    ),
    (
        "pitch-lead",
        "Pitch competition lead",
        8,
        4,
        "Pitch competition naming, finale recognition and a ring-fenced winner purse",
        ["Pitch finale"],
    ),
    (
        "banking",
        "Banking",
        4,
        0,
        "Scoped banking activation subject to title-category clearance",
        ["Startup banking and founder consultations", "Student banking activation"],
    ),
    (
        "pitch-track",
        "Pitch track",
        3,
        0,
        "Named pitch track, finalist recognition and track-specific placement",
        ["Sustainability finalists", "Fintech finalists", "Consumer and D2C finalists"],
    ),
    (
        "associate",
        "Associate",
        3,
        0,
        "Shared event recognition plus one agreed sponsor touchpoint",
        ["Touchpoint A", "Touchpoint B", "Touchpoint C"],
    ),
    (
        "competition",
        "Individual competition",
        2,
        0,
        "Brand placement and recognition within one named competition",
        [
            "Case competition",
            "Hiring challenge",
            "Idea competition",
            "Product competition",
        ],
    ),
    (
        "prize",
        "Prize partner",
        2,
        2,
        "Award recognition and restricted funding for the designated recipient",
        ["Award A", "Award B"],
    ),
    (
        "session",
        "Workshop / clinic / ceremony",
        1,
        0,
        "Recognition at one agreed session",
        ["Workshop", "Clinic", "Ceremony"],
    ),
]

SLOTS = [
    dict(
        id=f"{key}-{index}",
        package=name,
        scope=scope,
        rights=rights,
        price_paise=price * LAKH_PAISE,
        restricted_paise=restricted * LAKH_PAISE,
    )
    for key, name, price, restricted, rights, scopes in _PACKAGES
    for index, scope in enumerate(scopes, 1)
]
_SLOTS = {slot["id"]: slot for slot in SLOTS}
_REPORTING = {
    "title": "Record agreed naming placements, verify primary stage artwork and return a placement log.",
    "co-title": "Record secondary naming placements and document the agreed flagship activation.",
    "platinum": "Verify premium stall delivery and log completed activation sessions.",
    "gold": "Document activation-zone setup and provide a list of published promotions.",
    "expo": "Record expo gate placement, exhibit delivery and the number of founder meetings actually held.",
    "pitch-lead": "Record finale recognition, winner selection and verified disbursement of the restricted purse.",
    "banking": "Count completed consultations within the reserved banking audience and report aggregate participation.",
    "pitch-track": "Document finalist participation and verify the sponsor's recognition within its named track.",
    "associate": "Verify the assigned touchpoint and collect evidence of shared recognition.",
    "competition": "Document delivery within the named competition and count participating entries.",
    "prize": "Confirm the named award recipient and reconcile the restricted disbursement with its payment evidence.",
    "session": "Record session delivery, the agreed sponsor credit and aggregate participation.",
    "csr": "Document eligible project activities, delivery review and outcome evidence.",
}
_LABELS = {
    "organizer_name": "Organizer legal name",
    "organizer_address": "Organizer registered address",
    "organizer_signatory": "Organizer signatory and title",
    "sponsor_name": "Sponsor legal name",
    "sponsor_address": "Sponsor registered address",
    "sponsor_signatory": "Sponsor signatory and title",
    "scope": "Scope and exclusivity",
    "deliverables": "Duties and delivery dates",
    "price_paise": "Negotiated consideration",
    "tax_treatment": "Finance-approved tax treatment",
    "milestones": "Payment milestones",
    "cancellation_terms": "Cancellation and change terms",
    "permitted_marks": "Permitted marks",
    "reporting": "Reporting requirements",
    "prize_recipient": "Award recipient",
    "disbursement_route": "Disbursement route",
    "audience": "Sponsor audience",
    "objective": "Sponsor objective",
    "brand": "Sponsor",
}


def _text(value):
    if isinstance(value, (tuple, list)):
        return "\n".join(_text(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(
            f"{key.replace('_', ' ')}: {_text(item)}" for key, item in value.items()
        )
    value = "" if value is None else str(value).strip()
    if len(value) > 16_000 or any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value):
        raise ValueError("Invalid document text")
    return value


def _money(value):
    if type(value) is not int or value < 0:
        raise ValueError("Document amounts must be nonnegative integer paise")
    whole, paise = divmod(value, 100)
    digits = str(whole)
    tail = digits[-3:]
    prefix = digits[:-3]
    while prefix:
        tail = prefix[-2:] + "," + tail
        prefix = prefix[:-2]
    return f"INR {tail}" + (f".{paise:02d}" if paise else "")


def _slot(payload):
    if payload.get("category") == "csr" or payload.get("slot_id") == "csr":
        return dict(
            id="csr",
            package="CSR project",
            scope="Project activities and eligible delivery review",
            rights="Define beneficiaries, review eligibility and collect outcome evidence",
            price_paise=6 * LAKH_PAISE,
            restricted_paise=0,
        )
    try:
        return _SLOTS[payload["slot_id"]]
    except KeyError as error:
        raise ValueError("Select a catalog slot") from error


def missing_fields(kind, payload):
    if kind not in ("deck", "agreement"):
        raise ValueError("Unknown document kind")
    slot = _slot(payload)
    keys = [
        "brand",
        "objective",
        "audience",
        "deliverables",
        "milestones",
        "price_paise",
    ]
    if kind == "agreement":
        keys = list(_LABELS)[:14]
    if payload.get("restricted_paise", slot["restricted_paise"]):
        keys.extend(["prize_recipient", "disbursement_route"])
    return [key for key in keys if not _text(payload.get(key))]


def _section(title, *lines):
    return dict(title=title, lines=[_text(line) for line in lines if line])


def preview_document(kind, payload):
    """Generate the public-facing content from a frozen, authorized snapshot."""
    slot = _slot(payload)
    missing = missing_fields(kind, payload)
    state = _text(payload.get("status", "draft")).lower()
    draft = state not in ("approved", "sent", "executed", "signatory approved")
    if missing and not draft:
        raise ValueError("Required fields missing: " + ", ".join(missing))

    def field(key):
        return (
            _text(payload.get(key))
            or f"Pending: {_LABELS.get(key, key.replace('_', ' '))}"
        )

    price = payload.get("price_paise", slot["price_paise"])
    restricted = payload.get("restricted_paise", slot["restricted_paise"])
    if (
        type(price) is not int
        or type(restricted) is not int
        or not 0 <= restricted <= price
    ):
        raise ValueError("Review fee and restricted allocation")
    cash_lines = [
        ("Negotiated fee" if "price_paise" in payload else "List price assumption")
        + " · "
        + _money(price)
    ]
    if slot["id"] == "csr":
        cash_lines.append(
            "Track project funding against the approved project budget and outcome evidence."
        )
    else:
        cash_lines.append("Festival allocation · " + _money(price - restricted))
    if restricted:
        cash_lines += [
            "Restricted winner purse · " + _money(restricted),
            "Recipient · " + field("prize_recipient"),
            "Payment route · " + field("disbursement_route"),
        ]
    dates = _text(payload.get("event_dates")) or "4–6 December 2026"
    brand = _text(payload.get("brand")) or field("sponsor_name")
    status = (
        ("DRAFT" if draft else state.upper())
        + "   /   VERSION "
        + _text(payload.get("version", 1))
    )
    terms = [
        slot["package"] + " · " + slot["scope"],
        slot["rights"],
        field("deliverables"),
    ]
    if permitted := payload.get("permitted_marks"):
        terms.append("Permitted marks · " + _text(permitted))
    if kind == "deck":
        return [
            _section(
                EVENT,
                status,
                slot["package"] + " partnership proposal",
                brand,
                "Bengaluru · " + dates,
                "Audience · " + field("audience"),
            ),
            _section(
                "Sponsor objective",
                field("objective"),
                "Proposed scope · " + slot["scope"],
            ),
            _section("Assets and delivery calendar", *terms, "Event window · " + dates),
            _section(
                "Measurement and reporting",
                _text(payload.get("reporting"))
                or _REPORTING[slot["id"].rsplit("-", 1)[0]],
            ),
            _section(
                "Fee and payment milestones",
                *cash_lines,
                field("milestones"),
                _text(payload.get("next_action"))
                or "Confirm scope, payment dates and authorized representatives for agreement review.",
            ),
        ]
    sections = [
        _section(
            "Sponsorship memorandum of understanding",
            status,
            EVENT,
            f"{slot['package']} · {brand}",
            "Bengaluru · " + dates,
        ),
        _section(
            "Parties and representatives",
            *(f"{_LABELS[k]} · {field(k)}" for k in list(_LABELS)[:6]),
        ),
        _section(
            "Rights and duties",
            *terms[:3],
            field("scope"),
            "Permitted marks · " + field("permitted_marks"),
        ),
        _section(
            "Consideration and payment",
            *cash_lines,
            field("tax_treatment"),
            field("milestones"),
        ),
        _section(
            "Changes and reporting", field("cancellation_terms"), field("reporting")
        ),
    ]
    if verified := payload.get("verified_tax_details"):
        sections[3]["lines"].append("Verified tax details · " + _text(verified))
    if missing:
        sections.append(
            _section("Items awaiting completion", *[_LABELS[k] for k in missing])
        )
    return sections


def _pages(sections):
    """Split long slide content across pages, identically for PowerPoint and PDF."""
    pages = []
    for section in sections:
        lines = [
            line
            for raw in section["lines"]
            for paragraph in raw.splitlines()
            for line in wrap(paragraph, width=67, break_long_words=True)
        ]
        for offset in range(0, max(1, len(lines)), 8):
            pages.append(
                _section(
                    section["title"] + (" (continued)" if offset else ""),
                    *lines[offset : offset + 8],
                )
            )
    return pages


def _pptx(pages, stream):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    pres = Presentation()
    pres.slide_width, pres.slide_height = Inches(13.333), Inches(7.5)
    for page in pages:
        slide = pres.slides.add_slide(pres.slide_layouts[6])
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = RGBColor.from_string("142C35")

        def box(x, y, width, height, text, size, color, bold=False):
            frame = slide.shapes.add_textbox(
                Inches(x), Inches(y), Inches(width), Inches(height)
            ).text_frame
            frame.word_wrap = False
            for i, line in enumerate(text):
                para = frame.add_paragraph() if i else frame.paragraphs[0]
                para.text = line
                para.font.name = "Aptos"
                para.font.size, para.font.bold = Pt(size), bold
                para.font.color.rgb = RGBColor.from_string(color)
                para.space_after = Pt(5)

        box(0.65, 0.35, 12, 0.45, ["SPONSORSHIP   /   BENGALURU"], 14, "79E0BC", True)
        box(0.65, 1.0, 12, 0.9, [page["title"]], 34, "FFFFFF", True)
        box(0.65, 2.0, 12.0, 5.0, page["lines"], 20, "D5E8E6")
    pres.save(stream)


def _docx(sections, stream):
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.core_properties.title = EVENT + " sponsorship agreement"
    doc.core_properties.author = EVENT
    for name in ("Title", "Heading 1", "Normal"):
        font = doc.styles[name].font
        font.name = "Aptos"
        font.color.rgb = RGBColor.from_string("151D22")
    doc.styles["Normal"].font.size = Pt(11)
    for i, section in enumerate(sections):
        doc.add_paragraph(section["title"], "Heading 1" if i else "Title")
        for line in section["lines"]:
            doc.add_paragraph(line)
    doc.save(stream)


def _pdf(sections, stream, deck):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from reportlab.pdfgen.canvas import Canvas

    if deck:
        canvas = Canvas(stream, pagesize=(960, 540))
        canvas.setTitle(EVENT + " partnership proposal")
        for page in sections:
            canvas.setFillColor(colors.HexColor("#142C35"))
            canvas.rect(0, 0, 960, 540, fill=1, stroke=0)
            for y, size, color, content, face in [
                (495, 14, "#79E0BC", "SPONSORSHIP   /   BENGALURU", "Helvetica-Bold"),
                (430, 34, "#FFFFFF", page["title"], "Helvetica-Bold"),
                *(
                    (365 - i * 28, 20, "#D5E8E6", line, "Helvetica")
                    for i, line in enumerate(page["lines"])
                ),
            ]:
                canvas.setFillColor(colors.HexColor(color))
                canvas.setFont(face, size)
                canvas.drawString(55, y, content)
            canvas.showPage()
        canvas.save()
        return
    doc = SimpleDocTemplate(
        stream, pagesize=A4, title=EVENT + " sponsorship agreement", author=EVENT
    )
    style = getSampleStyleSheet()
    story = []
    for i, section in enumerate(sections):
        story.append(
            Paragraph(escape(section["title"]), style["Heading1" if i else "Title"])
        )
        for line in section["lines"]:
            story.extend(
                [
                    Paragraph(escape(line).replace("\n", "<br/>"), style["BodyText"]),
                    Spacer(1, 5),
                ]
            )
    doc.build(story)


def render_document(kind, fmt, payload):
    if (kind, fmt) not in {
        ("deck", "pdf"),
        ("deck", "pptx"),
        ("agreement", "pdf"),
        ("agreement", "docx"),
    }:
        raise ValueError("Unsupported document format")
    sections = preview_document(kind, payload)
    if kind == "deck":
        sections = _pages(sections)
    stream = BytesIO()
    converter = os.getenv("OFFICE_CONVERTER")
    if fmt == "pdf" and converter:
        # Every process receives a private profile so concurrent requests cannot
        # share a LibreOffice instance, filenames, macros, or document history.
        with TemporaryDirectory(prefix="sponsor-render-") as tmp:
            folder = Path(tmp).resolve()
            native = folder / ("document.pptx" if kind == "deck" else "document.docx")
            (_pptx if kind == "deck" else _docx)(sections, stream)
            native.write_bytes(stream.getvalue())
            try:
                result = subprocess.run(
                    [
                        converter,
                        "-env:UserInstallation=" + (folder / "profile").as_uri(),
                        "--headless",
                        "--nologo",
                        "--norestore",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(folder),
                        str(native),
                    ],
                    cwd=folder,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=45,
                    check=False,
                )
                rendered = folder / "document.pdf"
                if result.returncode == 0 and rendered.is_file():
                    data = rendered.read_bytes()
                    if data.startswith(b"%PDF-"):
                        return data
            except (OSError, subprocess.TimeoutExpired) as error:
                raise RuntimeError("Document conversion unavailable") from error
            raise RuntimeError("Document conversion failed")
    elif fmt == "pdf":
        _pdf(sections, stream, kind == "deck")
    elif fmt == "pptx":
        _pptx(sections, stream)
    else:
        _docx(sections, stream)
    return stream.getvalue()
