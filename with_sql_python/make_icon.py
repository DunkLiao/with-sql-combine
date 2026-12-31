# -*- coding: utf-8 -*-
"""產生程式圖示 app.ico（酒紅底 + 金色資料庫，呼應 WITH 指令組成工具的配色）。"""
from PIL import Image, ImageDraw, ImageFont

WINE_TOP = (138, 36, 50)      # #8A2432
WINE_BOTTOM = (92, 19, 31)    # #5C131F
GOLD = (212, 175, 55)         # #D4AF37
GOLD_DARK = (168, 133, 30)    # #A8851E
GOLD_LIGHT = (240, 214, 122)  # #F0D67A


def _vertical_gradient(size):
    img = Image.new("RGB", size, WINE_TOP)
    d = ImageDraw.Draw(img)
    w, h = size
    for y in range(h):
        t = y / (h - 1)
        c = tuple(int(WINE_TOP[i] + (WINE_BOTTOM[i] - WINE_TOP[i]) * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    return img


def build(size):
    S = size * 4  # 高解析度繪圖再縮小，達到反鋸齒
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 圓角方形底 + 漸層
    margin = int(S * 0.02)
    grad = _vertical_gradient((S, S))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [margin, margin, S - margin, S - margin], radius=int(S * 0.20), fill=255)
    img.paste(grad, (0, 0), mask)

    # 金色描邊
    d.rounded_rectangle(
        [margin, margin, S - margin, S - margin],
        radius=int(S * 0.20), outline=GOLD, width=max(2, int(S * 0.025)))

    def cx(): return S / 2
    cy_center = S * 0.52

    # 資料庫圓柱（金色）
    top_y = int(S * 0.26)
    bot_y = int(S * 0.80)
    cyl_cx = cx()
    cyl_rx = int(S * 0.26)
    cyl_ry = int(S * 0.085)
    body_ry = cyl_ry

    # 本體
    d.ellipse([cyl_cx - cyl_rx, top_y - cyl_ry, cyl_cx + cyl_rx, top_y + cyl_ry],
              fill=GOLD_LIGHT)
    d.ellipse([cyl_cx - cyl_rx, bot_y - cyl_ry, cyl_cx + cyl_rx, bot_y + cyl_ry],
              fill=GOLD_DARK)
    d.rectangle([cyl_cx - cyl_rx, top_y, cyl_cx + cyl_rx, bot_y], fill=GOLD)

    # 上蓋（略深橢圓）
    d.ellipse([cyl_cx - cyl_rx, top_y - int(cyl_ry * 0.55),
               cyl_cx + cyl_rx, top_y + int(cyl_ry * 1.35)],
              fill=GOLD_DARK, outline=GOLD_LIGHT, width=max(1, int(S * 0.012)))

    # 本體中段高光
    d.line([(cyl_cx - int(cyl_rx * 0.55), int(top_y + cyl_ry * 0.6)),
            (cyl_cx - int(cyl_rx * 0.55), int(bot_y - cyl_ry * 0.6))],
           fill=(255, 240, 200, 255), width=max(2, int(S * 0.02)))

    # 本體兩條橫弧線（表示資料列）
    for i in (0.38, 0.62):
        yy = top_y + (bot_y - top_y) * i
        d.arc([cyl_cx - cyl_rx, yy - cyl_ry, cyl_cx + cyl_rx, yy + cyl_ry],
              start=0, end=180, fill=GOLD_DARK, width=max(1, int(S * 0.01)))

    # 「WITH」文字（金色，放在底部）
    try:
        fpath = None
        for p in ("C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/arialbd.ttf",
                  "C:/Windows/Fonts/msyhbd.ttc"):
            try:
                ImageFont.truetype(p, int(S * 0.12))
                fpath = p
                break
            except OSError:
                continue
        font = ImageFont.truetype(fpath, int(S * 0.12)) if fpath else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()
    text = "WITH"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text((cx() - tw / 2 - bbox[0], S * 0.86 - th), text,
           font=font, fill=(255, 244, 214, 255))

    # 縮小回目標尺寸
    out = img.resize((size, size), Image.LANCZOS)
    return out


def main():
    sizes = [256, 128, 64, 48, 32, 24, 16]
    images = [build(s) for s in sizes]
    images[0].save("app.ico", format="ICO", sizes=[(s, s) for s in sizes],
                   append_images=images[1:])
    print("app.ico 已建立")


if __name__ == "__main__":
    main()
