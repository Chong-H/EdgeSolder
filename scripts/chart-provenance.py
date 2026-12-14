"""Add readable provenance to newly authored embedded chart workbooks.

Preserves the native chart ranges and numeric values. This is an authoring step,
before the separate presentation finalizer validates the candidate package.
"""
from __future__ import annotations
import io
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ET.register_namespace("x", NS)
q = lambda s: f"{{{NS}}}{s}"

def xml_bytes(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)

def cell(row, reference, value, style=None):
    attrs={"r":reference,"t":"inlineStr"}
    if style is not None:
        attrs["s"]=str(style)
    c=ET.SubElement(row,q("c"),attrs)
    ET.SubElement(ET.SubElement(c,q("is")),q("t")).text=value

def annotate(data, source, family):
    with zipfile.ZipFile(io.BytesIO(data)) as zin:
        files={n:zin.read(n) for n in zin.namelist()}
    styles=ET.fromstring(files["xl/styles.xml"])
    for f in styles.find(q("fonts")):
        for tag, value in [("name",family),("sz","11")]:
            e=f.find(q(tag))
            if e is None: e=ET.SubElement(f,q(tag))
            e.set("val",value)
    xfs=styles.find(q("cellXfs"))
    note_style=len(xfs)
    xf=ET.SubElement(xfs,q("xf"),{"fontId":"0","applyAlignment":"1"})
    ET.SubElement(xf,q("alignment"),{"vertical":"top","wrapText":"1"})
    xfs.set("count",str(len(xfs)))
    files["xl/styles.xml"]=xml_bytes(styles)
    sheet=ET.fromstring(files["xl/worksheets/sheet1.xml"])
    cols=sheet.find(q("cols"))
    if cols is None:
        cols=ET.Element(q("cols")); sheet.insert(0,cols)
    else:
        cols.clear()
    ET.SubElement(cols,q("col"),{"min":"1","max":"1","width":"24","customWidth":"1"})
    ET.SubElement(cols,q("col"),{"min":"2","max":"2","width":"80","customWidth":"1"})
    rows=sheet.find(q("sheetData"))
    first=rows.find(q("row"))
    if first is not None and first.get("r")=="1" and not any(c.get("r")=="A1" for c in first):
        c=ET.Element(q("c"),{"r":"A1","t":"inlineStr"})
        ET.SubElement(ET.SubElement(c,q("is")),q("t")).text="控制架构"
        first.insert(0,c)
    row=ET.SubElement(rows,q("row"),{"r":"5","ht":"75","customHeight":"1"})
    cell(row,"A5","Source",note_style)
    cell(row,"B5",source,note_style)
    files["xl/worksheets/sheet1.xml"]=xml_bytes(sheet)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zout:
        for name, contents in files.items(): zout.writestr(name,contents)
    return out.getvalue()

def main():
    target=Path(sys.argv[1]); source=sys.argv[2]; family=sys.argv[3]
    with zipfile.ZipFile(target) as zin:
        files={n:zin.read(n) for n in zin.namelist()}
    names=[n for n in files if n.endswith(".xlsx")]
    if len(names)!=1: raise RuntimeError(f"Expected one authored chart workbook, got {names}")
    for n in names: files[n]=annotate(files[n],source,family)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zout:
        for name, data in files.items(): zout.writestr(name,data)
    target.write_bytes(out.getvalue())
    print("Embedded chart provenance and typography authored")

if __name__ == "__main__": main()
