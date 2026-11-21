"""把部署文档 Markdown 转成 Word，保持标题/代码块/表格/列表。

用法：python deploy_md_to_docx.py <input.md> <output.docx>
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def style(run, bold=False, size=None, color=None, mono=False):
    run.bold = bold
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    if mono:
        run.font.name = "Consolas"
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        rfonts.set(qn("w:ascii"), "Consolas")
        rfonts.set(qn("w:hAnsi"), "Consolas")
        rfonts.set(qn("w:eastAsia"), "Consolas")


def shade(cell, fill):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def parse_inline(paragraph, text):
    """解析 **bold** 和 `code`，其余按普通文本。"""
    # 拆分 **bold** 和 `code`
    pattern = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            run = paragraph.add_run(text[pos:m.start()])
            style(run, size=10.5, color="17212B")
        token = m.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            style(run, bold=True, size=10.5, color="17212B")
        else:
            run = paragraph.add_run(token[1:-1])
            style(run, size=9.5, color="A23B3B", mono=True)
        pos = m.end()
    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        style(run, size=10.5, color="17212B")


def add_code(doc, lines):
    table = doc.add_table(rows=1, cols=1)
    table.autofit = True
    table.alignment = WD_ALIGN_PARAGRAPH.LEFT
    cell = table.cell(0, 0)
    shade(cell, "F4F6F8")
    # 代码的边框
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = OxmlElement("w:tcBorders")
    for side in ("top", "bottom", "left", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), "D5DEE7")
        tcBorders.append(el)
    tcPr.append(tcBorders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run("\n".join(lines))
    style(run, size=9.0, color="142B43", mono=True)


def add_table(doc, header_row, data_rows):
    # 清洗：去掉末尾空 cell（Markdown |a|b| 会 split 成 ['a','b','']）
    header_row = [c for c in header_row if c != ""]
    data_rows = [[c for c in row if c != ""] for row in data_rows]
    n_cols = len(header_row)
    table = doc.add_table(rows=1 + len(data_rows), cols=n_cols)
    table.style = "Table Grid"
    # 表头
    for i, h in enumerate(header_row):
        cell = table.rows[0].cells[i]
        shade(cell, "EAF0F7")
        p = cell.paragraphs[0]
        run = p.add_run(h.strip())
        style(run, bold=True, size=9.5, color="142B43")
    # 数据
    for ri, row in enumerate(data_rows, start=1):
        # 列数不够补空，多余的丢掉
        row = (row + [""] * n_cols)[:n_cols]
        for ci, val in enumerate(row):
            cell = table.rows[ri].cells[ci]
            p = cell.paragraphs[0]
            parse_inline(p, val.strip())
    # 首行重复 + 行不跨页
    hdr_trPr = table.rows[0]._tr.get_or_add_trPr()
    hdr = OxmlElement("w:tblHeader")
    hdr.set(qn("w:val"), "true")
    hdr_trPr.append(hdr)
    for r in table.rows:
        trPr = r._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)


def convert(md_text, out_path):
    doc = Document()
    # 页边距
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2)
        section.right_margin = Cm(2)
    # 字体
    for name, size in (("Heading 1", 18), ("Heading 2", 14), ("Heading 3", 12), ("Body Text", 10.5)):
        try:
            st = doc.styles[name]
            st.font.name = "微软雅黑"
            st.font.size = Pt(size)
        except Exception:
            pass
    doc.styles["Normal"].font.name = "微软雅黑"
    doc.styles["Normal"].font.size = Pt(10.5)

    lines = md_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]

        # 分隔线
        if re.match(r"^-{3,}\s*$", line):
            i += 1
            continue

        # 代码块
        if line.strip().startswith("```"):
            lang = line.strip()[3:].strip()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # 跳过 ```
            add_code(doc, code_lines)
            continue

        # 表格（需要下一行是 |---|）
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1]):
            header_row = [c.strip() for c in line.strip("|").split("|")]
            i += 2  # 跳过分隔行
            data_rows = []
            while i < len(lines) and lines[i].startswith("|"):
                data_rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            add_table(doc, header_row, data_rows)
            continue

        # 标题
        h = re.match(r"^(#{1,6})\s+(.+)$", line)
        if h:
            level = min(len(h.group(1)), 3)
            text = h.group(2).strip()
            doc.add_heading(text, level=level)
            i += 1
            continue

        # 列表（有序 / 无序）
        li = re.match(r"^(\s*)([-*]|\d+\.)\s+(.+)$", line)
        if li:
            indent = len(li.group(1)) // 2
            p = doc.add_paragraph(style="List Bullet" if li.group(2) in ("-", "*") else "List Number")
            if indent > 0:
                p.paragraph_format.left_indent = Cm(1.27 * (indent + 1))
            parse_inline(p, li.group(3))
            i += 1
            continue

        # 引用
        if line.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.6)
            run = p.add_run(line[2:].strip())
            style(run, size=10.5, color="5F6B7A")
            i += 1
            continue

        # 空行
        if not line.strip():
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph()
        parse_inline(p, line)
        i += 1

    doc.save(str(out_path))
    print(f"saved {out_path}")


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    convert(src.read_text(encoding="utf-8"), dst)
