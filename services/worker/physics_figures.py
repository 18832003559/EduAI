from PIL import Image, ImageDraw, ImageFont


def render(kind, n, path, answer=False):
    im = Image.new("RGB", (660, 360), "white")
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 19)
    except OSError:
        font = ImageFont.load_default()

    def line(*xy):
        d.line(xy, fill="#143650", width=3)

    def text(x, y, t):
        d.text((x, y), str(t), font=font, fill="black")

    if kind == "尺":
        line(30, 190, 630, 190)
        for j in range(101):
            x = 30 + j * 6
            line(x, 190, x, 190 + (32 if j % 10 == 0 else 20 if j % 5 == 0 else 10))
            if j % 10 == 0:
                text(x - 7, 224, j // 10)
        text(600, 260, "cm")
        d.rectangle((90, 142, 90 + 60 * n, 188), fill="#398873")
    elif kind == "镜":
        line(30, 180, 630, 180)
        text(590, 190, "M")
        x = 110 + 70 * n
        d.ellipse((x - 5, 85, x + 5, 95), fill="black")
        text(x + 8, 65, "S")
        if answer:
            for j in range(90, 270, 12):
                line(x, j, x, j + 6)
            d.ellipse((x - 5, 265, x + 5, 275), fill="black")
            text(x + 8, 250, "S'")
    elif kind == "图":
        line(70, 30, 70, 310, 610, 310)
        text(5, 7, "s/m")
        text(605, 315, "t/s")
        for j in range(7):
            line(65, 310 - 40 * j, 70, 310 - 40 * j)
            text(30, 296 - 40 * j, 2 * j)
            line(70 + j * 85, 310, 70 + j * 85, 316)
            text(63 + j * 85, 320, j)
        line(70, 310, 240, 310 - 40 * n, 410, 310 - 40 * n)
    else:
        raise ValueError(kind)
    im.save(path, format="PNG")
