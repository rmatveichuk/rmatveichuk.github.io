import math
import os
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

SITE_DIR = Path(__file__).resolve().parent.parent
IMAGES_DIR = SITE_DIR / "images"
INDEX_HTML = SITE_DIR / "index.html"
OUT_DIR = Path(__file__).resolve().parent

BG = (248, 248, 244)
CARD_BG = (255, 255, 255)
TEXT = (28, 28, 26)
MUTED = (108, 108, 102)
ACCENT = (168, 72, 42)
UNUSED_BG = (232, 110, 48)
ALT_BG = (68, 102, 148)
BORDER = (224, 224, 218)


def get_font(size, bold=False):
    candidates = [
        r"C:\Windows\Fonts\segoeui.ttf" if not bold else r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arial.ttf" if not bold else r"C:\Windows\Fonts\arialbd.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def thumb_path(src: str) -> Path:
    name = Path(src).name
    stem, ext = os.path.splitext(name)
    cand960 = IMAGES_DIR / f"{stem}-960{ext}"
    if cand960.exists():
        return cand960
    return IMAGES_DIR / name


def parse_index_layout():
    html = INDEX_HTML.read_text(encoding="utf-8")
    # Extract main section
    main_m = re.search(r"<main[^>]*>(.*?)</main>", html, re.S)
    main_html = main_m.group(1) if main_m else html

    rows = []
    # Find hero figure
    hero_m = re.search(r'<figure class="hero"[^>]*id="([^"]+)"[^>]*>(.*?)</figure>', main_html, re.S)
    if hero_m:
        fid, body = hero_m.group(1), hero_m.group(2)
        src_m = re.search(r'<img[^>]*src="([^"]+)"', body)
        title_m = re.search(r'data-title="([^"]+)"', body)
        if src_m:
            rows.append(("HERO", [(fid, title_m.group(1) if title_m else fid, src_m.group(1), False)]))

    # Walk remainder inside <div class="remainder">...</div>
    rem_m = re.search(r'<div class="remainder">(.*)</div>\s*</section>', main_html, re.S)
    rem_html = rem_m.group(1) if rem_m else ""

    # Tokenize pairs and standalone panoramas in document order
    pattern = re.compile(
        r'(<div class="pair">.*?</div>|<figure id="[^"]+" class="panorama">.*?</figure>)',
        re.S,
    )
    pair_num = 0
    pano_num = 0
    alt_files = set()
    used_files = set()

    for m in pattern.finditer(rem_html):
        block = m.group(1)
        if block.startswith('<div class="pair">'):
            pair_num += 1
            items = []
            for fm in re.finditer(r'<figure id="([^"]+)"[^>]*>(.*?)</figure>', block, re.S):
                fid, body = fm.group(1), fm.group(2)
                src_m = re.search(r'<img[^>]*src="([^"]+)"', body)
                title_m = re.search(r'<span class="work-title"[^>]*>([^<]+)</span>', body)
                alt_m = re.search(r'class="alternate-view[^>]*href="([^"]+)"', body)
                if src_m:
                    src = src_m.group(1)
                    used_files.add(Path(src).name)
                    items.append((fid, title_m.group(1) if title_m else fid, src, alt_m.group(1) if alt_m else None))
                    if alt_m:
                        alt_files.add(Path(alt_m.group(1)).name)
            rows.append((f"PAIR {pair_num}", items))
        else:
            pano_num += 1
            fm = re.search(r'<figure id="([^"]+)"[^>]*>(.*?)</figure>', block, re.S)
            if fm:
                fid, body = fm.group(1), fm.group(2)
                src_m = re.search(r'<img[^>]*src="([^"]+)"', body)
                title_m = re.search(r'<span class="work-title"[^>]*>([^<]+)</span>', body)
                if src_m:
                    src = src_m.group(1)
                    used_files.add(Path(src).name)
                    rows.append((f"PANORAMA {pano_num}", [(fid, title_m.group(1) if title_m else fid, src, None)]))

    if hero_m:
        src_m = re.search(r'<img[^>]*src="([^"]+)"', hero_m.group(2))
        if src_m:
            used_files.add(Path(src_m.group(1)).name)

    return rows, used_files, alt_files


def draw_fit(canvas: Image.Image, img_path: Path, box, bg=CARD_BG):
    x, y, w, h = box
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x, y, x + w, y + h], fill=bg, outline=BORDER, width=1)
    with Image.open(img_path) as im:
        im = im.convert("RGB")
        contained = ImageOps.contain(im, (w, h), Image.Resampling.LANCZOS)
        ox = x + (w - contained.width) // 2
        oy = y + (h - contained.height) // 2
        canvas.paste(contained, (ox, oy))


def build_site_order(rows):
    W = 1100
    PAD = 36
    INNER = W - PAD * 2
    GAP = 24
    CAP_H = 42
    LABEL_H = 26

    font_title = get_font(26, bold=True)
    font_sub = get_font(15, bold=False)
    font_sec = get_font(13, bold=True)
    font_cap = get_font(15, bold=True)
    font_file = get_font(12, bold=False)

    # Calculate row heights preserving real aspect ratios
    row_layouts = []
    y = 92
    for label, items in rows:
        if len(items) == 1:
            fid, title, src, _ = items[0]
            p = thumb_path(src)
            with Image.open(p) as im:
                ratio = im.width / im.height
            w = INNER
            h = min(int(w / ratio), 520 if label == "HERO" else 420)
            row_layouts.append((label, y, h, [(fid, title, p, (PAD, y + LABEL_H, w, h), None)]))
            y += LABEL_H + h + CAP_H + 22
        else:
            # Match height across pair based on aspect ratios (like CSS flex/grid)
            ratios = []
            paths = []
            for fid, title, src, alt in items:
                p = thumb_path(src)
                paths.append(p)
                with Image.open(p) as im:
                    ratios.append(im.width / im.height)
            avail_w = INNER - GAP * (len(items) - 1)
            row_h = int(avail_w / sum(ratios))
            row_h = min(row_h, 400)
            placed = []
            cx = PAD
            for i, (fid, title, src, alt) in enumerate(items):
                cw = int(row_h * ratios[i])
                if i == len(items) - 1:
                    cw = (PAD + INNER) - cx
                placed.append((fid, title, paths[i], (cx, y + LABEL_H, cw, row_h), alt))
                cx += cw + GAP
            row_layouts.append((label, y, row_h, placed))
            y += LABEL_H + row_h + CAP_H + 22

    H = y + 20
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)
    draw.text((PAD, 24), "Portfolio site — current order", fill=TEXT, font=font_title)
    draw.text((PAD, 58), "Generated from index.html (using -960.webp previews)", fill=MUTED, font=font_sub)

    for label, ry, rh, placed in row_layouts:
        draw.text((PAD, ry + 4), label, fill=ACCENT, font=font_sec)
        for fid, title, p, box, alt in placed:
            x, y0, w, h = box
            draw_fit(canvas, p, box)
            fname = p.name.replace("-960.webp", ".webp")
            short_title = title.replace("&amp;", "&")
            draw.text((x, y0 + h + 6), short_title, fill=TEXT, font=font_cap)
            meta = f"{fname}" + (f"  [+ alt: {Path(alt).name}]" if alt else "")
            draw.text((x, y0 + h + 24), meta, fill=MUTED, font=font_file)

    out_path = OUT_DIR / "site_order_preview.jpg"
    canvas.save(out_path, "JPEG", quality=82, optimize=True)
    return out_path, canvas.size, out_path.stat().st_size


def build_all_pool(used_files, alt_files):
    all_full = sorted(
        p for p in IMAGES_DIR.glob("*.webp") if not p.name.endswith("-960.webp")
    )
    COLS = 4
    ROWS = math.ceil(len(all_full) / COLS)
    CELL_W = 260
    CELL_H = 195
    CAP_H = 44
    GAP = 18
    PAD = 28
    W = PAD * 2 + COLS * CELL_W + (COLS - 1) * GAP
    H = 92 + ROWS * (CELL_H + CAP_H + GAP) + PAD

    font_title = get_font(24, bold=True)
    font_sub = get_font(14, bold=False)
    font_file = get_font(12, bold=True)
    font_badge = get_font(11, bold=True)

    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)
    draw.text((PAD, 22), f"All images in images/ ({len(all_full)} files)", fill=TEXT, font=font_title)
    draw.text((PAD, 54), "Green = on site   Blue = alternate angle   Orange = unused", fill=MUTED, font=font_sub)

    for idx, full_p in enumerate(all_full):
        r = idx // COLS
        c = idx % COLS
        x = PAD + c * (CELL_W + GAP)
        y = 92 + r * (CELL_H + CAP_H + GAP)
        p = thumb_path(full_p.name)
        draw_fit(canvas, p, (x, y, CELL_W, CELL_H))

        if full_p.name in used_files:
            badge_text, badge_color = "ON SITE", (48, 128, 72)
        elif full_p.name in alt_files:
            badge_text, badge_color = "ALT VIEW", ALT_BG
        else:
            badge_text, badge_color = "UNUSED", UNUSED_BG

        bw = 74 if badge_text != "ALT VIEW" else 76
        draw.rectangle([x + 6, y + 6, x + 6 + bw, y + 25], fill=badge_color)
        draw.text((x + 12, y + 9), badge_text, fill=(255, 255, 255), font=font_badge)
        draw.text((x, y + CELL_H + 6), f"{idx + 1}. {full_p.name}", fill=TEXT, font=font_file)
        with Image.open(full_p) as im:
            dim = f"{im.width}×{im.height}  ({full_p.stat().st_size // 1024} KB)"
        draw.text((x, y + CELL_H + 23), dim, fill=MUTED, font=font_badge)

    out_path = OUT_DIR / "all_images_pool.jpg"
    canvas.save(out_path, "JPEG", quality=82, optimize=True)
    return out_path, canvas.size, out_path.stat().st_size


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, used_files, alt_files = parse_index_layout()
    o1, s1, b1 = build_site_order(rows)
    o2, s2, b2 = build_all_pool(used_files, alt_files)
    print(f"site_order_preview.jpg: {s1[0]}x{s1[1]}, {b1 // 1024} KB")
    print(f"all_images_pool.jpg:    {s2[0]}x{s2[1]}, {b2 // 1024} KB")
    print(f"Used: {len(used_files)}, Alt: {len(alt_files)}")


if __name__ == "__main__":
    main()
