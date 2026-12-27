"""
Cách tạo file .docx:
    1. Truy cập thư mục `report`: cd report/
    2. Tạo file template: python make_template.py
    3. Tạo file báo cáo: pandoc report.md --reference-doc=template.docx -o report.docx
"""

import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

MAIN_FONT = "Times New Roman"
SANS_FONT = "DejaVu Sans"

MAIN_SIZE = "24"  # 12pt (divided by 2)
CODE_SIZE = "20"  # 10pt (divided by 2)

subprocess.run(
    ["pandoc", "-o", "base.docx", "--print-default-data-file", "reference.docx"],
    check=True,
)

with zipfile.ZipFile("base.docx", "r") as z:
    z.extractall("tmp_docx")

styles_path = "tmp_docx/word/styles.xml"
ET.register_namespace("w", "http://schemas.openxmlformats.org/wordprocessingml/2006/main")
tree = ET.parse(styles_path)
root = tree.getroot()
ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def set_font(rPr, font_name):
    rFonts = rPr.find("w:rFonts", ns)
    if rFonts is None:
        rFonts = ET.SubElement(rPr, f"{W}rFonts")
    for theme_attr in ["asciiTheme", "hAnsiTheme", "cstheme", "eastAsiaTheme"]:
        rFonts.attrib.pop(f"{W}{theme_attr}", None)
    for attr in ["ascii", "hAnsi", "cs", "eastAsia"]:
        rFonts.set(f"{W}{attr}", font_name)


def set_size(rPr, half_points):
    for tag in ["sz", "szCs"]:
        el = rPr.find(f"w:{tag}", ns)
        if el is None:
            el = ET.SubElement(rPr, f"{W}{tag}")
        el.set(f"{W}val", half_points)


def set_bold(rPr):
    for tag in ["b", "bCs"]:
        el = rPr.find(f"w:{tag}", ns)
        if el is None:
            el = ET.SubElement(rPr, f"{W}{tag}")
        el.attrib.pop(f"{W}val", None)


def set_align(style_el, align_val):
    if style_el.get(f"{W}type") != "paragraph":
        return
    pPr = style_el.find("w:pPr", ns)
    if pPr is None:
        pPr = ET.SubElement(style_el, f"{W}pPr")
    jc = pPr.find("w:jc", ns)
    if jc is None:
        jc = ET.SubElement(pPr, f"{W}jc")
    jc.set(f"{W}val", align_val)


doc_defaults = root.find(".//w:docDefaults/w:rPrDefault/w:rPr", ns)
if doc_defaults is not None:
    set_font(doc_defaults, MAIN_FONT)
    set_size(doc_defaults, MAIN_SIZE)

# Mặc định căn đều hai bên (Justify) cho văn bản thường
p_defaults = root.find(".//w:docDefaults/w:pPrDefault/w:pPr", ns)
if p_defaults is None:
    p_default_wrapper = root.find(".//w:docDefaults/w:pPrDefault", ns)
    if p_default_wrapper is not None:
        p_defaults = ET.SubElement(p_default_wrapper, f"{W}pPr")
if p_defaults is not None:
    jc = p_defaults.find("w:jc", ns)
    if jc is None:
        jc = ET.SubElement(p_defaults, f"{W}jc")
    jc.set(f"{W}val", "both")

heading_ids = {"Title", "Subtitle"} | {f"Heading{i}" for i in range(1, 10)}
figure_ids = {"CaptionedFigure", "ImageCaption", "Caption", "Figure"}

for style in root.findall("w:style", ns):
    style_id = style.get(f"{W}styleId", "")
    based_on_el = style.find("w:basedOn", ns)
    based_on = based_on_el.get(f"{W}val", "") if based_on_el is not None else ""

    rPr = style.find("w:rPr", ns)
    if rPr is None:
        rPr = ET.SubElement(style, f"{W}rPr")

    if (
        style_id.endswith("Tok")
        or based_on in {"SourceCode", "VerbatimChar"}
        or style_id in {"SourceCode", "VerbatimChar"}
    ):
        set_font(rPr, SANS_FONT)
        set_size(rPr, CODE_SIZE)
        set_align(style, "left")
    elif style_id in heading_ids:
        set_font(rPr, MAIN_FONT)
        set_bold(rPr)
        set_align(style, "left")
    elif style_id in figure_ids:
        set_font(rPr, MAIN_FONT)
        set_size(rPr, MAIN_SIZE)
        set_align(style, "center")
    else:
        set_font(rPr, MAIN_FONT)
        if style_id in {"Normal", "BodyText", "FirstParagraph", "Compact"}:
            set_size(rPr, MAIN_SIZE)
            set_align(style, "both")

# Đảm bảo các style cho Code, Hình ảnh và Caption luôn tồn tại
extra_styles = [
    ("SourceCode", "Source Code", "paragraph", "Normal", SANS_FONT, CODE_SIZE, "left"),
    (
        "VerbatimChar",
        "Verbatim Char",
        "character",
        "DefaultParagraphFont",
        SANS_FONT,
        CODE_SIZE,
        None,
    ),
    (
        "CaptionedFigure",
        "Captioned Figure",
        "paragraph",
        "Normal",
        MAIN_FONT,
        MAIN_SIZE,
        "center",
    ),
    (
        "ImageCaption",
        "Image Caption",
        "paragraph",
        "Normal",
        MAIN_FONT,
        MAIN_SIZE,
        "center",
    ),
    ("Caption", "Caption", "paragraph", "Normal", MAIN_FONT, MAIN_SIZE, "center"),
]

for style_id, style_name, style_type, based_on, font, size, align in extra_styles:
    style = root.find(f"w:style[@w:styleId='{style_id}']", ns)
    if style is None:
        style = ET.SubElement(root, f"{W}style", {f"{W}type": style_type, f"{W}styleId": style_id})
        ET.SubElement(style, f"{W}name", {f"{W}val": style_name})
        ET.SubElement(style, f"{W}basedOn", {f"{W}val": based_on})
    rPr = style.find("w:rPr", ns)
    if rPr is None:
        rPr = ET.SubElement(style, f"{W}rPr")
    set_font(rPr, font)
    set_size(rPr, size)
    if align is not None:
        set_align(style, align)

tree.write(styles_path, encoding="utf-8", xml_declaration=True)

with zipfile.ZipFile("template.docx", "w", zipfile.ZIP_DEFLATED) as z:
    for folder, _, files in os.walk("tmp_docx"):
        for f in files:
            full_path = os.path.join(folder, f)
            z.write(full_path, os.path.relpath(full_path, "tmp_docx"))

shutil.rmtree("tmp_docx")
os.remove("base.docx")
print("Done: Centered images and captions added to template.docx.")
