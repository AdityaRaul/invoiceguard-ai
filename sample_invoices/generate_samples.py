"""Generate five valid PDF fixtures using the Python standard library."""
from pathlib import Path

OUT = Path(__file__).parent

def escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

def make(name, title, lines, messy=False):
    if messy:
        # A low quality raster-only page exercises the scanned-PDF OCR fallback.
        from PIL import Image, ImageDraw, ImageFont, ImageFilter
        image = Image.new("L", (850, 1100), 244)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=20)
        draw.text((64, 45), "I N V O I C E", fill=68, font=font)
        draw.text((64, 105), title, fill=85, font=font)
        y = 200
        for line in lines:
            draw.text((64, y), "  ".join(line.split()), fill=96, font=font)
            y += 58
        # Light blur and uneven horizontal rules simulate a worn scan.
        for yy in (175, 780): draw.line((50, yy, 785, yy-3), fill=195, width=2)
        image = image.filter(ImageFilter.GaussianBlur(0.35))
        image.save(OUT / name, "PDF", resolution=110)
        return
    content = ["BT", "/F1 22 Tf", "54 740 Td", "(INVOICE) Tj", "/F1 13 Tf", "0 -34 Td", f"({escape(title)}) Tj", "/F1 10 Tf"]
    y = 670
    for line in lines:
        if messy:
            line = "  ".join(line.split())
        content.extend([f"1 0 0 1 54 {y} Tm", f"({escape(line)}) Tj"])
        y -= 19 if messy else 25
    content.append("ET")
    stream = "\n".join(content).encode("ascii", "replace")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    pdf, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf)); pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    (OUT / name).write_bytes(pdf)

make("01-clean-invoice.pdf", "Northstar Office Supplies", ["Vendor: Northstar Office Supplies", "Address: 14 River Road, Riverton", "Email: billing@northstar.example", "Invoice number: INV-4401", "Invoice date: 2025-02-01", "Due date: 2025-03-01", "Currency: USD", "2 x Office chair @ 50.00 = 100.00", "Subtotal: 100.00", "Tax: 10.00", "Grand total: 110.00"])
make("02-duplicate-invoice.pdf", "Northstar Office Supplies", ["Vendor: Northstar Office Supplies", "Invoice number: INV-4401", "Invoice date: 2025-02-01", "Currency: USD", "2 x Office chair @ 50.00 = 100.00", "Subtotal: 100.00", "Tax: 10.00", "Grand total: 110.00"])
make("03-missing-information.pdf", "Acme Paper Co", ["Vendor: Acme Paper Co", "Invoice date: 2025-03-10", "Paper stock 5 x 20.00 = 100.00", "Grand total: 100.00"])
make("04-incorrect-total.pdf", "Brighton Maintenance", ["Vendor: Brighton Maintenance", "Invoice number: BM-902", "Invoice date: 2025-01-16", "2 x Repair service @ 80.00 = 160.00", "Subtotal: 160.00", "Tax: 16.00", "Grand total: 150.00"])
make("05-messy-scan.pdf", "Riverton Stationery", ["Vendor: Riverton Stationery", "Invoice number: RS-82B", "Invoice date: 2025-03-14", "4 x Filing box @ 12.50 = 50.00", "Subtotal: 50.00", "Grand total: 50.00"], messy=True)
