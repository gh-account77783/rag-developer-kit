"""An owned, deterministic text-bearing PDF for source and page tests."""
import io


def drawn(pages):
    """A PDF from drawing commands. ``at`` and ``box`` make them."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for commands in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def at(x, y, text):
    return f"BT /F1 11 Tf {x} {y} Td ({text}) Tj ET"


def box(x, y, width, height):
    return f"{x} {y} {width} {height} re S"


def documents():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    def pdf(pages):
        writer = PdfWriter()
        font = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
        for title, body, drawing in pages:
            page = writer.add_blank_page(width=612, height=792)
            page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):
                DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            text = f"BT /F1 22 Tf 50 730 Td ({title}) Tj /F1 16 Tf 0 -45 Td ({body}) Tj ET\n"
            stream.set_data((text + drawing).encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
        result = io.BytesIO()
        writer.write(result)
        return result.getvalue()

    guide = pdf([
        ("Orion Programme", "The intake semester is Autumn.", ""),
        ("Rowan Biography", "Dr Rowan joined in 2011.", ""),
        ("Vega Workshop", "The workshop carries 3 credits.", ""),
        ("Lyra Office", "The office is located in Block C.", ""),
        ("Atlas Permit", "The permit must be renewed after 60 days.", ""),
        ("Comet Award", "The minimum qualifying score is 72.", ""),
    ])
    return {"guide.pdf": guide}
