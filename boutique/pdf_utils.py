from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from boutique.services.business_info import get_business_info

PURPLE = colors.HexColor("#563D7C")
FONT_DIR = Path(__file__).resolve().parent / "fonts"


def _register_fonts():
    """Use DejaVu Sans (has the rupee sign). Fall back to Helvetica + 'Rs.'."""
    regular = FONT_DIR / "DejaVuSans.ttf"
    bold = FONT_DIR / "DejaVuSans-Bold.ttf"
    if regular.exists() and bold.exists():
        if "DejaVuSans" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("DejaVuSans", str(regular)))
            pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(bold)))
            pdfmetrics.registerFontFamily(
                "DejaVuSans", normal="DejaVuSans", bold="DejaVuSans-Bold",
                italic="DejaVuSans", boldItalic="DejaVuSans-Bold",
            )
        return "DejaVuSans", "DejaVuSans-Bold", True
    return "Helvetica", "Helvetica-Bold", False


def _t(value):
    """Escape user-entered text so ReportLab does not parse it as markup."""
    return escape(str(value))


def generate_quotation_pdf(quotation):
    business = get_business_info()
    font, font_bold, has_unicode = _register_fonts()
    cur = business["currency"] if has_unicode else "Rs. "

    def money(value):
        return f"{cur}{value:,.2f}"

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"Quotation {quotation.display_number}",
        author=business["name"],
    )

    base = ParagraphStyle("Base", parent=getSampleStyleSheet()["Normal"], fontName=font, fontSize=10, leading=14)
    small = ParagraphStyle("Small", parent=base, fontSize=9, leading=12)
    right = ParagraphStyle("Right", parent=base, alignment=TA_RIGHT)
    title = ParagraphStyle("Title", parent=base, fontName=font_bold, fontSize=22, leading=26,
                           alignment=TA_CENTER, textColor=PURPLE)
    heading = ParagraphStyle("Heading", parent=base, fontName=font_bold, fontSize=13, leading=16,
                             textColor=PURPLE, spaceBefore=6, spaceAfter=4)
    cell = ParagraphStyle("Cell", parent=base)
    cell_right = ParagraphStyle("CellRight", parent=base, alignment=TA_RIGHT)
    head_cell = ParagraphStyle("HeadCell", parent=base, fontName=font_bold, textColor=colors.white)

    customer = quotation.customer_request
    story = [Paragraph(_t(business["name"]).upper(), title)]

    details = " | ".join(_t(v) for v in (business["address"], business["phone"], business["email"]) if v)
    if details:
        story.append(Paragraph(details, ParagraphStyle("Biz", parent=small, alignment=TA_CENTER)))
    story += [Spacer(1, 8), Paragraph("QUOTATION", heading), Spacer(1, 4)]

    issued = quotation.valid_from
    valid_until = quotation.valid_until
    meta = [
        [Paragraph(f"<b>Quotation No:</b> {_t(quotation.display_number)}", base),
         Paragraph(f"<b>Version:</b> {quotation.version}", right)],
        [Paragraph(f"<b>Customer:</b> {_t(customer.customer_name)}", base),
         Paragraph(f"<b>Date:</b> {issued:%d %b %Y}" if issued else "", right)],
        [Paragraph(f"<b>Phone:</b> {_t(customer.phone)}", base),
         Paragraph(f"<b>Valid until:</b> {valid_until:%d %b %Y}" if valid_until
                   else f"<b>Valid for:</b> {quotation.validity_days} days", right)],
        [Paragraph(f"<b>Email:</b> {_t(customer.email or 'Not provided')}", base),
         Paragraph(f"<b>Service:</b> {_t(customer.service.name)}", right)],
    ]
    meta_table = Table(meta, colWidths=[90 * mm, 84 * mm])
    meta_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [meta_table, Spacer(1, 12)]

    rows = [[Paragraph("Description", head_cell), Paragraph("Qty", head_cell),
             Paragraph("Unit Price", head_cell), Paragraph("Amount", head_cell)]]
    for item in quotation.items.all():
        rows.append([Paragraph(_t(item.description), cell),
                     Paragraph(f"{item.quantity:g}", cell_right),
                     Paragraph(money(item.unit_price), cell_right),
                     Paragraph(money(item.line_total), cell_right)])
    items_table = Table(rows, colWidths=[78 * mm, 20 * mm, 38 * mm, 38 * mm], repeatRows=1)
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PURPLE),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [items_table, Spacer(1, 12)]

    totals = [
        ["Subtotal", money(quotation.subtotal)],
        ["Discount", f"- {money(quotation.discount_amount)}"],
        ["Taxable Amount", money(quotation.taxable_amount)],
        [f"Tax ({quotation.tax_rate:g}%)", money(quotation.tax_amount)],
        ["Final Amount", money(quotation.total_amount)],
    ]
    totals_table = Table(totals, colWidths=[134 * mm, 40 * mm], hAlign="RIGHT")
    totals_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, -1), (-1, -1), font_bold),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LINEABOVE", (0, -1), (-1, -1), 1, colors.black),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story += [totals_table, Spacer(1, 16)]

    if quotation.notes:
        story += [Paragraph("Additional Notes", heading),
                  Paragraph(_t(quotation.notes).replace("\n", "<br/>"), base), Spacer(1, 8)]

    story.append(Paragraph("Terms", heading))
    for term in business["terms"]:
        story.append(Paragraph(f"• {_t(term)}", small))
    story += [Spacer(1, 20), Paragraph(f"Thank you for choosing {_t(business['name'])}.", base)]

    document.build(story)
    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def generate_payment_receipt_pdf(payment):
    """Generate a PDF receipt for a completed payment or refund."""

    business = get_business_info()
    font, font_bold, has_unicode = _register_fonts()
    cur = business["currency"] if has_unicode else "Rs. "

    def money(value):
        return f"{cur}{value:,.2f}"

    order = payment.order
    customer = order.customer_request
    quotation = order.quotation

    receipt_number = f"RCP-{payment.pk:08d}"

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"Payment Receipt {receipt_number}",
        author=business["name"],
    )

    base = ParagraphStyle(
        "ReceiptBase",
        parent=getSampleStyleSheet()["Normal"],
        fontName=font,
        fontSize=10,
        leading=15,
    )

    small = ParagraphStyle(
        "ReceiptSmall",
        parent=base,
        fontSize=9,
    )

    title = ParagraphStyle(
        "ReceiptTitle",
        parent=base,
        fontName=font_bold,
        fontSize=22,
        alignment=TA_CENTER,
        textColor=PURPLE,
    )

    heading = ParagraphStyle(
        "ReceiptHeading",
        parent=base,
        fontName=font_bold,
        fontSize=13,
        textColor=PURPLE,
        spaceBefore=8,
        spaceAfter=6,
    )

    right = ParagraphStyle(
        "ReceiptRight",
        parent=base,
        alignment=TA_RIGHT,
    )

    story = [
        Paragraph(_t(business["name"]).upper(), title),
        Spacer(1, 6),
    ]

    business_details = " | ".join(
        _t(value)
        for value in (
            business["address"],
            business["phone"],
            business["email"],
        )
        if value
    )

    if business_details:
        story.append(
            Paragraph(
                business_details,
                ParagraphStyle(
                    "ReceiptBusiness",
                    parent=small,
                    alignment=TA_CENTER,
                ),
            )
        )

    transaction_title = (
        "PAYMENT RECEIPT"
        if payment.transaction_type == "payment"
        else "REFUND RECEIPT"
    )

    story += [
        Spacer(1, 20),
        Paragraph(transaction_title, heading),
        Spacer(1, 8),
    ]

    payment_date = (
        payment.payment_date.strftime("%d %b %Y, %H:%M")
        if payment.payment_date
        else "Not available"
    )

    details = [
        ["Receipt Number", receipt_number],
        ["Transaction Date", payment_date],
        ["Customer", customer.customer_name],
        ["Phone", customer.phone],
        ["Quotation Number", quotation.display_number],
        ["Order Number", order.order_number],
        ["Service", customer.service.name],
        ["Transaction Type", payment.get_transaction_type_display()],
        ["Payment Method", payment.get_payment_method_display()],
        ["Transaction Reference", payment.transaction_reference or "Not provided"],
        ["Transaction Status", payment.get_status_display()],
    ]

    detail_rows = []

    for label, value in details:
        detail_rows.append([
            Paragraph(f"<b>{_t(label)}</b>", base),
            Paragraph(_t(value), base),
        ])

    details_table = Table(
        detail_rows,
        colWidths=[55 * mm, 119 * mm],
    )

    details_table.setStyle(
        TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f5f3f8")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ])
    )

    story += [
        details_table,
        Spacer(1, 20),
    ]

    amount_label = (
        "Amount Received"
        if payment.transaction_type == "payment"
        else "Amount Refunded"
    )

    amount_table = Table(
        [[
            Paragraph(f"<b>{amount_label}</b>", base),
            Paragraph(
                f"<b>{money(payment.amount)}</b>",
                right,
            ),
        ]],
        colWidths=[100 * mm, 74 * mm],
    )

    amount_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f5f3f8")),
            ("BOX", (0, 0), (-1, -1), 0.8, PURPLE),
            ("PADDING", (0, 0), (-1, -1), 12),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )

    story += [
        amount_table,
        Spacer(1, 30),
        Paragraph(
            f"Thank you for choosing {_t(business['name'])}.",
            base,
        ),
        Spacer(1, 8),
        Paragraph(
            "This is a computer-generated transaction receipt.",
            small,
        ),
    ]

    document.build(story)

    pdf = buffer.getvalue()
    buffer.close()

    return pdf
