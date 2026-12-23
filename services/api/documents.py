import shutil, subprocess, tempfile, re
from pathlib import Path
from io import BytesIO
from docx import Document
from lxml import etree
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi import HTTPException, Response
from functools import lru_cache


@lru_cache(maxsize=128)
def math_xml(expr):
    # Only a bounded TeX math fragment reaches the converter, never a document or filename.
    if len(expr) > 800 or re.search(
        r"[\x00-\x1f$]|\\(?:input|include|write|read|open|usepackage)", expr
    ):
        return None
    if not shutil.which("pandoc"):
        return None
    try:
        content = subprocess.run(
            ["pandoc", "--sandbox", "--from=markdown+tex_math_dollars", "--to=docx"],
            input=("$" + expr + "$").encode(),
            capture_output=True,
            check=True,
            timeout=6,
        ).stdout
        math = Document(BytesIO(content)).element.find(".//" + qn("m:oMath"))
        if math is not None:
            return etree.tostring(math)
    except (subprocess.SubprocessError, ValueError):
        pass
    return None


def write_formula(p, text):
    from docx.oxml import parse_xml

    for i, part in enumerate(str(text).split("$")):
        if i % 2 == 0:
            p.add_run(part)
            continue
        xml = math_xml(part)
        if xml:
            p._p.append(parse_xml(xml))
            continue
        math = OxmlElement("m:oMath")
        run = OxmlElement("m:r")
        txt = OxmlElement("m:t")
        txt.text = part
        run.append(txt)
        math.append(run)
        p._p.append(math)


def download(doc, filename, pdf):
    buf = BytesIO()
    doc.save(buf)
    data = buf.getvalue()
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if pdf:
        if not shutil.which("soffice"):
            raise HTTPException(503, "未安装 LibreOffice，可下载 Word")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "paper.docx"
            path.write_bytes(data)
            try:
                subprocess.run(
                    [
                        "soffice",
                        "--headless",
                        "-env:UserInstallation=" + (folder / "profile").as_uri(),
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        tmp,
                        str(path),
                    ],
                    timeout=45,
                    capture_output=True,
                    check=True,
                )
                data = path.with_suffix(".pdf").read_bytes()
            except (subprocess.SubprocessError, OSError):
                raise HTTPException(503, "预览转换失败，请下载 Word")
            mime = "application/pdf"
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Disposition": ("inline" if pdf else "attachment")
            + "; filename="
            + filename
            + (".pdf" if pdf else ".docx"),
            "Cache-Control": "no-store",
        },
    )
