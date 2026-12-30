"""Read a photo of a known paper form (an invoice, memo or challan layout saved once) without any AI.

1. Match: ORB features of each saved sample against the photo; the sample with the most RANSAC inliers wins.
2. Straighten: the homography maps the photo onto the sample's frame, so every box lands where it was marked.
3. Read: Tesseract (Bangla + English) on each marked box; for the table, words are grouped into lines and put into
   columns by their x position, until a line with a stop word ("Total", "মোট").

Boxes are fractions of the sample's width and height: [x, y, w, h].
"""
import csv
import difflib
import io
import re
import subprocess

import os

# a small JPEG can claim a huge size and take gigabytes to decode: refuse past 40 megapixels (a phone photo is 12-50,
# so 50 MP phones are first scaled down on the phone side or rejected), and work on at most MAX_SIDE pixels a side
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(40_000_000))
import cv2  # noqa: E402  (after the limit: OpenCV reads it once, at import)
import numpy as np  # noqa: E402

MAX_SIDE = 3000

MIN_INLIERS = 25          # below this the photo is not that layout (tuned on the synthetic memos and challans)
CONFIDENT = 60            # Tesseract word confidence below this marks the cell "check"
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def decode(data: bytes) -> np.ndarray:
    try:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as e:  # over the pixel limit
        raise ValueError("image too large") from e
    if img is None:
        raise ValueError("not an image, or larger than 40 megapixels")
    side = max(img.shape[:2])
    if side > MAX_SIDE:  # more pixels add time, not accuracy; keeps memory and CPU per photo bounded
        img = cv2.resize(img, None, fx=MAX_SIDE / side, fy=MAX_SIDE / side, interpolation=cv2.INTER_AREA)
    return img


def _features(gray: np.ndarray):
    return cv2.ORB_create(3000).detectAndCompute(gray, None)


def align(sample: np.ndarray, photo: np.ndarray) -> tuple[np.ndarray | None, int]:
    """The photo warped onto the sample's frame, and how many feature matches agreed (0 = no match)."""
    gs, gp = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY), cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY)
    ks, ds = _features(gs)
    kp, dp = _features(gp)
    if ds is None or dp is None or len(ks) < 10 or len(kp) < 10:
        return None, 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(dp, ds, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 10:
        return None, 0
    src = np.float32([kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst = np.float32([ks[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    h, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if h is None:
        return None, 0
    inliers = int(mask.sum())
    return cv2.warpPerspective(photo, h, (sample.shape[1], sample.shape[0])), inliers


def _crop(img: np.ndarray, box: list[float]) -> np.ndarray:
    hgt, wid = img.shape[:2]
    x, y, w, h = box
    x0, y0 = max(0, int(x * wid)), max(0, int(y * hgt))
    return img[y0:min(hgt, int((y + h) * hgt)), x0:min(wid, int((x + w) * wid))]


DIGITS = "0123456789০১২৩৪৫৬৭৮৯.,"


def _no_lines(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Grey 2x image with ruled lines removed (they make Tesseract misread), and the mask of horizontal lines."""
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    ink = 255 - cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    span = max(40, g.shape[1] // 12)
    horiz = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (span, 1)))
    vert = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, g.shape[0] // 12))))
    lines = cv2.dilate(cv2.add(horiz, vert), np.ones((3, 3), np.uint8))
    return 255 - cv2.subtract(ink, lines), horiz


def words(img: np.ndarray, psm: int = 6, digits: bool = False) -> list[dict]:
    """Tesseract's words with their box (in the given image's pixels) and confidence. digits: numbers only."""
    clean, _ = _no_lines(img)
    ok, png = cv2.imencode(".png", cv2.copyMakeBorder(clean, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255))
    extra = ["-c", f"tessedit_char_whitelist={DIGITS}"] if digits else []
    out = subprocess.run(["tesseract", "stdin", "stdout", "-l", "ben+eng", "--psm", str(psm), *extra, "tsv"],
                         input=png.tobytes(), capture_output=True, timeout=60, check=True).stdout.decode("utf-8")
    found = []
    for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (r.get("text") or "").strip()
        if text and float(r["conf"]) >= 0:
            found.append({"text": text.translate(BN_DIGITS), "conf": float(r["conf"]),
                          "x": (int(r["left"]) - 10) / 2, "y": (int(r["top"]) - 10) / 2, "w": int(r["width"]) / 2,
                          "h": int(r["height"]) / 2})
    return found


def clean(value: str, kind: str) -> str:
    if kind in ("number", "integer"):
        digits = re.sub(r"[^\d.\-]", "", value.replace(",", ""))
        return digits.strip(".")
    return value.strip(" |:;")


def _is_label(word: str, label: str) -> bool:
    """A printed label read slightly wrong still counts ("Dete" for "Date"); short labels must match exactly."""
    w, lab = word.lower().strip(":.;|"), label.lower().strip(":")
    return w == lab or (len(lab) >= 4 and difflib.SequenceMatcher(None, w, lab).ratio() >= 0.7)


def between(text: str, after: str | None, before: str | None) -> str:
    """The words of a printed line between two labels, e.g. after "Shop" and before "DSR"."""
    ws = text.split()
    if after:
        i = next((k for k, w in enumerate(ws) if _is_label(w, after) or w.lower().startswith(after.lower())), None)
        if i is None:
            return ""
        ws = ws[i + 1:]
        if ws and ws[0] in (":", "-"):
            ws = ws[1:]
    if before:
        j = next((k for k, w in enumerate(ws) if _is_label(w, before)), None)
        if j is not None:
            ws = ws[:j]
    return " ".join(ws)


def read_box(img: np.ndarray, field: dict, kind: str) -> tuple[str, bool]:
    ws = words(_crop(img, field["box"]), psm=7)
    value = clean(between(" ".join(w["text"] for w in ws), field.get("after"), field.get("before")), kind)
    return value, bool(value) and min(w["conf"] for w in ws) >= CONFIDENT


def _lines(ws: list[dict]) -> list[list[dict]]:
    """Words grouped into lines by their vertical centre (Tesseract's own lines split table cells apart)."""
    rows: list[list[dict]] = []
    for w in sorted(ws, key=lambda w: w["y"] + w["h"] / 2):
        mid = w["y"] + w["h"] / 2
        first = rows[-1][0] if rows else None
        if first and abs(mid - (first["y"] + first["h"] / 2)) < max(8, first["h"] * 0.6):
            rows[-1].append(w)
        else:
            rows.append([w])
    return rows


def _bands(horiz: np.ndarray) -> list[tuple[int, int]]:
    """Row bands between ruled lines, from the horizontal-line mask (2x pixels). The box's own top and bottom
    count as edges, so a row just inside the box is not lost."""
    ys = np.where(horiz.sum(axis=1) > 0.4 * 255 * horiz.shape[1])[0]
    if not len(ys):
        return []
    groups, start = [], ys[0]
    for a, b in zip(ys, ys[1:]):
        if b - a > 1:
            groups.append((int(start), int(a)))
            start = b
    groups.append((int(start), int(ys[-1])))
    bands, prev = [], 0
    for top, bottom in groups:
        if top - prev > 40:
            bands.append((prev, top))
        prev = bottom
    if horiz.shape[0] - prev > 40:
        bands.append((prev, horiz.shape[0]))
    return bands


def _cell(region: np.ndarray, x0: float, x1: float, y0: float, y1: float, kind: str) -> tuple[str, float]:
    pad = 3
    cell = region[int(y0) + pad:int(y1) - pad, int(x0) + pad:int(x1) - pad]
    if cell.size == 0:
        return "", 100.0
    ws = words(cell, psm=7, digits=kind in ("number", "integer"))
    return " ".join(w["text"] for w in ws), min((w["conf"] for w in ws), default=100.0)


def read_table(img: np.ndarray, table: dict, kinds: dict) -> tuple[list[dict], list[tuple[int, str]], str | None]:
    """Rows of the table, the (row, field) cells read with low confidence, and the value on the stop line."""
    region = _crop(img, table["box"])
    tw = region.shape[1]
    tx = table["box"][0]
    cols = [(c["name"], (c["x0"] - tx) / table["box"][2] * tw, (c["x1"] - tx) / table["box"][2] * tw)
            for c in table["columns"]]
    stops = [s.lower() for s in table.get("stop_words", [])]
    rows, unsure, stop_value = [], [], None
    _, horiz = _no_lines(region)
    bands = _bands(horiz)
    if len(bands) >= 1:  # a ruled table: read cell by cell
        for top, bottom in bands:
            y0, y1 = top / 2, bottom / 2
            # the label of a total line can sit in any column: look at the whole line first
            label = [w["text"] for w in words(region[int(y0):int(y1)], psm=7)]
            if stops and any(_is_label(w, s) for w in label for s in stops):
                col = table.get("stop_column")
                if col:
                    name, x0, x1 = next(c for c in cols if c[0] == col)
                    stop_value = clean(_cell(region, x0, x1, y0, y1, "number")[0], "number")
                break
            row, low = {}, []
            for name, x0, x1 in cols:
                text, conf = _cell(region, x0, x1, y0, y1, kinds.get(name, "text"))
                row[name] = clean(text, kinds.get(name, "text"))
                if row[name] and conf < CONFIDENT:
                    low.append(name)
            if any(row.values()):
                unsure += [(len(rows) + 1, n) for n in low]
                rows.append(row)
        return rows, unsure, stop_value
    for line in _lines(words(region, psm=6)):
        text = " ".join(w["text"] for w in line).lower()
        cells: dict[str, list[dict]] = {}
        for w in line:
            centre = w["x"] + w["w"] / 2
            name = next((n for n, x0, x1 in cols if x0 <= centre <= x1), None)
            if name:
                cells.setdefault(name, []).append(w)
        if stops and any(s in text for s in stops):
            col = table.get("stop_column")
            if col and cells.get(col):
                stop_value = clean(" ".join(w["text"] for w in cells[col]), "number")
            break
        row = {n: clean(" ".join(w["text"] for w in sorted(ws, key=lambda w: w["x"])), kinds.get(n, "text"))
               for n, ws in cells.items()}
        if not any(row.values()):
            continue
        for n, ws in cells.items():
            if min(w["conf"] for w in ws) < CONFIDENT:
                unsure.append((len(rows) + 1, n))
        rows.append(row)
    return rows, unsure, stop_value


def read(photo: bytes, templates: list[dict], kinds: dict | None = None) -> dict:
    """templates: [{"id", "sample": bytes, "spec": {...}}]. Returns the best layout's reading, or no match."""
    img = decode(photo)
    best = (None, None, 0)
    for t in templates:
        warped, inliers = align(decode(t["sample"]), img)
        if inliers > best[2]:
            best = (t, warped, inliers)
    t, warped, inliers = best
    if t is None or inliers < MIN_INLIERS:
        return {"template": None, "inliers": inliers}
    spec, kinds = t["spec"], {**(t.get("kinds") or {}), **(kinds or {})}
    header, unsure_fields = {}, []
    for f in spec.get("fields", []):
        value, sure = read_box(warped, f, kinds.get(f["name"], "text"))
        header[f["name"]] = value
        if value and not sure:
            unsure_fields.append(f["name"])
    rows, unsure_cells, stop_value = read_table(warped, spec["table"], kinds) if spec.get("table") else ([], [], None)
    if not rows:
        rows = [{}]
    first_only = set(spec.get("first_row_only", []))
    stop_field = (spec.get("table") or {}).get("stop_field")
    for i, row in enumerate(rows):
        for name, value in header.items():
            if name not in first_only or i == 0:
                row.setdefault(name, value)
        if stop_field and stop_value and i == 0:
            row[stop_field] = stop_value
    unclear = [{"row": r, "field": f} for r, f in unsure_cells] + \
              [{"row": i + 1, "field": f} for f in unsure_fields for i in range(len(rows))
               if f not in first_only or i == 0]
    return {"template": t["id"], "inliers": inliers, "rows": rows, "unclear": unclear}
