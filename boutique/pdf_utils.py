from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

def generate_quotation_pdf(quotation):
    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "QuotationTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#563D7C"),
    )

    right_style = ParagraphStyle(
        "RightAlign",
        parent=styles["Normal"],
        alignment=TA_RIGHT,
    )

    story = []

    story.append(Paragraph("CLOUD BOUTIQUE", title_style))
    story.append(Paragraph("CUSTOMER QUOTATION", styles["Heading2"]))
    story.append(Spacer(1, 8))

    story.append(Paragraph(
        f"<b>Quotation Number:</b> {quotation.quotation_number}",
        styles["Normal"]
    ))

    story.append(Paragraph(
        f"<b>Customer:</b> {quotation.customer_request.customer_name}",
        styles["Normal"]
    ))

    story.append(Paragraph(
        f"<b>Phone:</b> {quotation.customer_request.phone}",
        styles["Normal"]
    ))

    story.append(Paragraph(
        f"<b>Email:</b> {quotation.customer_request.email or 'Not provided'}",
        styles["Normal"]
    ))

    story.append(Spacer(1, 15))

    table_data = [[
        "Description",
        "Quantity",
        "Unit Price",
        "Amount",
    ]]

    for item in quotation.items.all():
        table_data.append([
            item.description,
            str(item.quantity),
            f"₹{item.unit_price:,.2f}",
            f"₹{item.line_total:,.2f}",
        ])

    items_table = Table(
        table_data,
        colWidths=[75 * mm, 25 * mm, 35 * mm, 35 * mm],
        repeatRows=1,
    )

    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#563D7C")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("PADDING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))

    story.append(items_table)
    story.append(Spacer(1, 15))

    totals_data = [
        ["Subtotal", f"₹{quotation.subtotal:,.2f}"],
        ["Discount", f"₹{quotation.discount_amount:,.2f}"],
        ["Taxable Amount", f"₹{quotation.taxable_amount:,.2f}"],
        [f"Tax ({quotation.tax_rate}%)", f"₹{quotation.tax_amount:,.2f}"],
        ["Final Amount", f"₹{quotation.total_amount:,.2f}"],
    ]

    totals_table = Table(
        totals_data,
        colWidths=[130 * mm, 40 * mm],
        hAlign="RIGHT",
    )

    totals_table.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("LINEABOVE", (0, -1), (-1, -1), 1, colors.black),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))

    story.append(totals_table)
    story.append(Spacer(1, 20))

    story.append(Paragraph(
        f"<b>Validity:</b> {quotation.validity_days} days from the date of issue",
        styles["Normal"]
    ))

    if quotation.notes:
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            f"<b>Additional Notes:</b> {quotation.notes}",
            styles["Normal"]
        ))

    story.append(Spacer(1, 25))
    story.append(Paragraph(
        "Thank you for choosing Cloud Boutique.",
        styles["Normal"]
    ))

    document.build(story)

    pdf = buffer.getvalue()
    buffer.close()

    return pdf