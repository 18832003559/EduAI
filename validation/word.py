"""Two independent A4 sample files. All content is synthetic."""
from io import BytesIO
from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw


def figure():
    image = Image.new("RGB", (1300, 220), "white")
    draw = ImageDraw.Draw(image)
    draw.line((50, 172, 1250, 172), "#183c50", 5)
    for x, ticks in [(130, 1), (490, 2), (1170, 3)]:
        draw.line((x, 45, x, 196), "#668093", 3)
        draw.rounded_rectangle((x-61, 88, x+61, 145), 15, "#27776e")
        for i in range(ticks):
            a = x + (i-(ticks-1)/2)*20
            draw.line((a, 102, a, 129), "white", 6)
        for a in [x-36, x+36]:
            draw.ellipse((a-17, 135, a+17, 169), "#183c50")
    data = BytesIO()
    image.save(data, "PNG")
    return data


def equation(paragraph):
    math = OxmlElement("m:oMath")
    def term(parent, value):
        run = OxmlElement("m:r")
        text = OxmlElement("m:t")
        text.text = value
        run.append(text)
        parent.append(run)
    term(math, "v = ")
    fraction = OxmlElement("m:f")
    for tag, value in [("num", "s"), ("den", "t")]:
        part = OxmlElement("m:" + tag)
        term(part, value)
        fraction.append(part)
    math.append(fraction)
    paragraph._p.append(math)


def paper(path, teacher):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Mm(20)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.25
    foot = sec.footer.paragraphs[0]
    foot.alignment = 1
    foot.add_run("EduAI    /    M0-01     ·     ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    foot._p.append(field)

    def title(label, size=13):
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        if size > 13:
            p.alignment = 1
        run = p.add_run(label)
        run.bold = True
        run.font.size = Pt(size)
        run.font.color.rgb = RGBColor.from_string("154C51")
        run._r.rPr.get_or_add_rFonts().set(qn("w:eastAsia"), "黑体")

    title("八年级物理 · 机械运动" + ("（教师卷）" if teacher else "（学生卷）"), 18)
    doc.add_paragraph("姓名   林小满　　　 日期   ____ / ____ / ____　　　 15 分钟　　满分 20 分").alignment = 1
    title("一、选择题　（4 分）")
    doc.add_paragraph("1．小车沿直轨向右行驶，以小车为参照物，固定在地面上的标志杆（　　）。")
    doc.add_paragraph("A．向右运动　　　B．向左运动　　　C．静止　　　D．不能确定")
    if teacher:
        doc.add_paragraph("答案 B（4 分）。标志杆相对小车向左移动。")
    title("二、填空题　（4 分）")
    p = doc.add_paragraph("2．根据公式 ")
    equation(p)
    p.add_run(" ，若路程为 8 m，时间为 4 s，平均速度为 ____ m/s。")
    if teacher:
        doc.add_paragraph("答案 2（4 分）。代入路程与时间，8 ÷ 4 = 2。")
    title("三、实验题　（6 分）")
    doc.add_paragraph("3．下图为小车每隔 2 s 的位置，从左至右依次为 A、B、C。已知 AB 为 3 m，BC 为 6 m。比较两段平均速度的大小并说明理由。")
    doc.add_picture(figure(), width=Mm(150))
    doc.paragraphs[-1].alignment = 1
    doc.add_paragraph("AB 段 1.5 m/s（2 分），BC 段 3 m/s（2 分）。等时内 BC 路程更长，故更快（2 分）。"
                      if teacher else "答：____________________________________________________________")
    title("四、应用题　（6 分）")
    doc.add_paragraph("4．某人先用 10 s 跑了 40 m，又用 20 s 走了 20 m。求全程平均速度。")
    doc.add_paragraph("总路程 60 m（2 分），总时间 30 s（2 分），全程平均速度 60 ÷ 30 = 2 m/s（2 分）。"
                      if teacher else "解：\n\n_______________________________________________________________")
    doc.save(path)


if __name__ == "__main__":
    from pathlib import Path
    folder = Path(__file__).resolve().parents[1] / "samples"
    folder.mkdir(exist_ok=True)
    paper(folder / "student.docx", False)
    paper(folder / "teacher.docx", True)
