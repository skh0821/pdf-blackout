"""스토어·시작 메뉴·작업 표시줄에 쓰는 아이콘들을 만든다(한 번 만들어 Assets 에 저장해 둠).

모양은 프로그램 아이콘과 같다: 흰 종이 + 회색 글 줄 + 검은 가림 막대.
필요할 때만 다시 실행한다: python msix/make_assets.py  (Pillow 필요)
"""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
OUT = HERE / "Assets"
BIG = 1024


def page(size: int, margin: float = 0.08) -> Image.Image:
    """정사각형 투명 바탕 위의 종이 그림. 작은 크기에서는 글 줄을 줄여 또렷하게."""
    S = BIG
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ph = S * (1 - 2 * margin)
    pw = ph * 0.78
    x0, y0 = (S - pw) / 2, (S - ph) / 2
    r = S * 0.045
    d.rounded_rectangle((x0 + S * .025, y0 + S * .035, x0 + pw + S * .025, y0 + ph + S * .035), r,
                        fill=(150, 158, 168, 150))                                  # 그림자
    d.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), r, fill=(255, 255, 255, 255),
                        outline=(160, 168, 178, 255), width=int(S * 0.016))
    small = size <= 32
    rows = [(0.62, "line"), (0, "bar"), (0.80, "line")] if small else \
           [(0.62, "line"), (0, "bar"), (0.80, "line"), (0.70, "line"), (0.55, "line")]
    step = ph / (len(rows) + 1.2)
    y = y0 + step * 0.95
    lh = S * (0.07 if small else 0.045)
    for frac, kind in rows:
        if kind == "bar":
            d.rectangle((x0 + pw * .11, y - step * .30, x0 + pw * .89, y + step * .30), fill=(0, 0, 0, 255))
        else:
            d.rounded_rectangle((x0 + pw * .14, y - lh / 2, x0 + pw * .14 + pw * .72 * frac, y + lh / 2),
                                lh / 2, fill=(190, 197, 207, 255))
        y += step
    return im.resize((size, size), Image.LANCZOS)


def on_canvas(w: int, h: int, icon: int) -> Image.Image:
    """가로로 긴 타일: 가운데에 종이 그림."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    p = page(icon)
    im.alpha_composite(p, ((w - icon) // 2, (h - icon) // 2))
    return im


def main() -> None:
    OUT.mkdir(exist_ok=True)
    jobs = {}
    for scale in (100, 200):
        k = scale / 100
        jobs[f"Square44x44Logo.scale-{scale}.png"] = page(int(44 * k), 0.04)
        jobs[f"Square71x71Logo.scale-{scale}.png"] = page(int(71 * k), 0.14)
        jobs[f"Square150x150Logo.scale-{scale}.png"] = page(int(150 * k), 0.18)
        jobs[f"StoreLogo.scale-{scale}.png"] = page(int(50 * k), 0.04)
        jobs[f"Wide310x150Logo.scale-{scale}.png"] = on_canvas(int(310 * k), int(150 * k), int(110 * k))
    for t in (16, 24, 32, 48, 256):                       # 작업 표시줄·탐색기용(바탕 판 없음)
        jobs[f"Square44x44Logo.targetsize-{t}.png"] = page(t, 0.02)
        jobs[f"Square44x44Logo.targetsize-{t}_altform-unplated.png"] = page(t, 0.02)
    for name, im in jobs.items():
        im.save(OUT / name, optimize=True)
    print(f"아이콘 {len(jobs)}개 → {OUT}")


if __name__ == "__main__":
    main()
