"""Read a spoken or typed shop order without AI: product names from the product list, numbers in digits or Bangla
words ("দুই কেস", "আড়াইশো", "সাড়ে তিন"). Deterministic, no cost. Only for the order memo; anything it cannot place is
reported, and the caller then asks the AI (if the company allows it) or shows the sender what is missing.

Example: "মেমো ৪৫, রহিম স্টোর, Coke 250ml দুই কেস, Sprite এক কেস ৫৫০ টাকা দরে"
  -> memo 45, party "রহিম স্টোর", Coke 250ml qty 2 (rate from the product list), Sprite qty 1 rate 550.
"""
import difflib
import re
from decimal import Decimal

from .ai import BN_DIGITS

REPORT_TYPE = "order_memo"
WORDS = {  # shortcut: common words only, not every Bangla number 1-99; extend when real recordings show gaps
    "এক": 1, "দুই": 2, "দু": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6, "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9, "নয়": 9,
    "দশ": 10, "এগারো": 11, "বারো": 12, "তেরো": 13, "চৌদ্দ": 14, "পনেরো": 15, "ষোল": 16, "ষোলো": 16, "সতেরো": 17,
    "আঠারো": 18, "উনিশ": 19, "বিশ": 20, "কুড়ি": 20, "পঁচিশ": 25, "ত্রিশ": 30, "তিরিশ": 30, "চল্লিশ": 40,
    "পঞ্চাশ": 50, "ষাট": 60, "সত্তর": 70, "আশি": 80, "নব্বই": 90, "দেড়": 1.5, "দেড়": 1.5, "আড়াই": 2.5, "আড়াই": 2.5,
    "ek": 1, "dui": 2, "tin": 3, "char": 4, "pach": 5, "pas": 5, "choy": 6, "sat": 7, "noy": 9, "dosh": 10,
}
HUNDRED, THOUSAND, HALF_MORE = ("শো", "শ", "শত"), ("হাজার", "hajar"), ("সাড়ে", "সাড়ে", "sare")
SUFFIX = re.compile(r"(টা|টি|খানা|টো)$")
SHOP = re.compile(r"স্টোর|দোকান|ট্রেডার্স|এন্টারপ্রাইজ|ফার্মেসি|মার্ট|ভ্যারাইটিজ|store|shop|traders|enterprise|mart",
                  re.I)
MEMO = re.compile(r"(?:মেমো|memo)\s*(?:নং|নম্বর|no\.?|number)?\s*[:#]?\s*([0-9A-Za-z/-]+)", re.I)
RATE = re.compile(r"টাকা|দরে|দাম|rate|tk", re.I)
FILLER = {"কেস", "case", "পিস", "piece", "pcs", "প্যাকেট", "packet", "কার্টন", "carton", "বক্স", "box", "টাকা", "দরে",
          "দাম", "rate", "tk", "আর", "and", "করে", "মোট", "অর্ডার", "order"}
MATCH_CUTOFF = 0.75


def _number(tokens: list[str]) -> Decimal | None:
    """One number from a run of tokens: digits, or words like 'দুই হাজার পাঁচশো' / 'সাড়ে তিন'.
    'সাড়ে' adds a half to the number right after it, before শো/হাজার: সাড়ে পাঁচশো = 550, সাড়ে তিন হাজার = 3500."""
    total, current, half, seen = Decimal(0), Decimal(0), False, False

    def unit(v) -> Decimal:
        nonlocal half
        v = Decimal(str(v)) + (Decimal("0.5") if half else 0)
        half = False
        return v

    for tok in tokens:
        tok = SUFFIX.sub("", tok)
        if re.fullmatch(r"\d+(?:\.\d+)?", tok.replace(",", "")):
            current += unit(tok.replace(",", "")); seen = True
        elif tok in HALF_MORE:
            half = seen = True
        elif tok in THOUSAND:
            total += (current or 1) * 1000; current = Decimal(0); seen = True
        elif tok in HUNDRED:
            current = (current or 1) * 100; seen = True
        elif tok in WORDS:
            current += unit(WORDS[tok]); seen = True
        elif tok.endswith(HUNDRED) and (head := next((tok[:-len(h)] for h in HUNDRED if tok.endswith(h)), "")) in WORDS:
            current += unit(WORDS[head]) * 100; seen = True  # "পাঁচশো", "আড়াইশো", and "সাড়ে পাঁচশো" = 550
        else:
            return None
    if not seen or half:  # a lone "সাড়ে" with no number after it is not a number
        return None
    return total + current


def _numbers(words: list[str]) -> tuple[list[Decimal], list[str]]:
    """Numbers in order of appearance, and the words that are not numbers."""
    nums, rest, run = [], [], []

    def flush():
        n = _number(run)
        (rest.extend(run) if n is None else nums.append(n))  # a lone "সাড়ে" stays a word
        run.clear()

    for w in words:
        if run and re.fullmatch(r"[\d,.]+", w) and run[-1] not in HALF_MORE:
            flush()  # "২ ১২০" is a quantity and a rate, not 122
        if w in HALF_MORE or _number(run + [w]) is not None:
            run.append(w)
            continue
        if run:
            flush()
        if _number([w]) is not None:
            run.append(w)
        else:
            rest.append(w)
    if run:
        flush()
    return nums, rest


def _s(d: Decimal) -> str:
    return format(d.normalize(), "f")


def _segments(text: str) -> list[str]:
    text = text.translate(BN_DIGITS)
    return [s.strip() for s in re.split(r"[,،।;\n]+|\s+(?:আর|and)\s+", text) if s.strip()]


def read(text: str, skus: list[dict]) -> dict:
    """{"memo_no", "party", "rows": [...], "unplaced": [segments not understood], "unclear": [{"row", "field"}]}.
    skus: [{"code", "name", "unit_price"}]."""
    names = {}
    for s in skus:
        names[s["name"].casefold()] = s
        names[s["code"].casefold()] = s
    memo, party, rows, unplaced, unclear = "", "", [], [], []
    for seg in _segments(text):
        if m := MEMO.search(seg):
            memo = m.group(1)
            seg = (seg[:m.start()] + seg[m.end():]).strip()
            if not seg:
                continue
        if SHOP.search(seg) and not party:
            party = re.sub(r"^(?:দোকান(?:ের নাম)?|shop)\s*[:：]?\s*", "", seg, flags=re.I).strip()
            continue
        # a product name said in full is taken out first, so the "100" in "Bath soap 100 g" is not a quantity
        said = seg.casefold()
        whole = next((n for n in sorted(names, key=len, reverse=True)
                      if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said)), None)
        if whole:
            said = re.sub(rf"(?<!\w){re.escape(whole)}(?!\w)", " ", said, count=1)
        nums, rest = _numbers(said.split())
        phrase = " ".join(w for w in rest if w not in FILLER)
        sku = names[whole] if whole else names.get(phrase)
        fuzzy = False
        if not sku and phrase:
            close = difflib.get_close_matches(phrase, list(names), n=1, cutoff=MATCH_CUTOFF)
            if not close:  # "Sprite" for "Sprite 250ml": the said words are all in exactly one product name
                close = list({id(names[n]): n for n in names if set(phrase.split()) <= set(n.split())}.values())
                close = close if len(close) == 1 else []
            sku, fuzzy = (names[close[0]], True) if close else (None, False)
        if not sku or not nums:
            unplaced.append(seg)
            continue
        qty = nums[0]
        rate = nums[1] if len(nums) > 1 else (Decimal(str(sku["unit_price"])) if sku.get("unit_price") else None)
        if len(nums) == 1 and RATE.search(seg):  # "৫৫০ টাকা দরে" with the quantity said elsewhere is not a quantity
            unplaced.append(seg)
            continue
        row = {"sku": sku["code"], "qty": _s(qty), "rate": _s(rate) if rate is not None else "",
               "amount": str((qty * rate).quantize(Decimal("0.01"))) if rate is not None else ""}
        rows.append(row)
        if fuzzy:
            unclear.append({"row": len(rows), "field": "sku"})
        if len(nums) < 2:
            unclear.append({"row": len(rows), "field": "rate"})  # the rate came from the list, not from the sender
    for r in rows:
        r.update({"memo_no": memo, "party": party})
    return {"memo_no": memo, "party": party, "rows": rows, "unplaced": unplaced, "unclear": unclear}


def complete(result: dict) -> bool:
    """Everything said was placed, and the memo has a shop and at least one line."""
    return bool(result["rows"]) and not result["unplaced"] and bool(result["party"])
