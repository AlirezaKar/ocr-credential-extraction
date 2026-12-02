import os
import cv2
import re
import math
import itertools

DEBUG = False   # True: چاپ ویژگی‌های هر شکل + ذخیره‌ی تصویر debug_*.png

# ------------------------------------------------------------------
# تبدیل همه‌ی ارقام (فارسی ۰-۹ ، عربی ٠-٩) به ASCII
# ------------------------------------------------------------------
DIGIT_MAP = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹',
                          '01234567890123456789')


def normalize_digits(text):
    return text.translate(DIGIT_MAP)


# ------------------------------------------------------------------
# استخراج شکل هر کاراکتر (کانتور بیرونی + سوراخ‌های داخلی)
# ------------------------------------------------------------------
def get_shapes(image_crop):
    if image_crop is None or image_crop.size == 0:
        return []

    if len(image_crop.shape) == 3:
        gray = cv2.cvtColor(image_crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = image_crop

    # متن سفید، پس‌زمینه مشکی
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # حاشیه‌ی مشکی تا کاراکترهای چسبیده به لبه بسته بمانند
    th = cv2.copyMakeBorder(th, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)

    # RETR_CCOMP: سطح ۱ = کانتور بیرونی، سطح ۲ = سوراخ‌ها
    contours, hierarchy = cv2.findContours(th, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []
    hierarchy = hierarchy[0]

    raw = []
    for i, cnt in enumerate(contours):
        if hierarchy[i][3] != -1:      # سوراخ است، رد شو
            continue
        area = cv2.contourArea(cnt)
        x, y, w, h = cv2.boundingRect(cnt)
        if area < 12 or w < 3 or h < 3:
            continue
        raw.append((i, cnt, area, x, y, w, h))

    if not raw:
        return []

    # --- حذف نویز پس‌زمینه: شکل‌هایی که نسبت به بزرگ‌ترین شکل خیلی ریزند ---
    max_area = max(r[2] for r in raw)
    raw = [r for r in raw if r[2] >= 0.04 * max_area]
    max_h = max(r[6] for r in raw)
    raw = [r for r in raw if r[6] >= 0.25 * max_h]

    shapes = []
    for i, cnt, area, x, y, w, h in raw:
        per = cv2.arcLength(cnt, True)
        outer_circ = 4 * math.pi * area / (per ** 2) if per > 0 else 0.0

        has_hole = False
        hole_circ = 0.0
        for j, child in enumerate(contours):
            if hierarchy[j][3] == i:
                ha = cv2.contourArea(child)
                if ha < max(4, 0.02 * area):   # سوراخ‌های نویزی
                    continue
                hp = cv2.arcLength(child, True)
                if hp > 0:
                    has_hole = True
                    hole_circ = max(hole_circ, 4 * math.pi * ha / (hp ** 2))

        shapes.append({
            'x': x, 'y': y, 'w': w, 'h': h,
            'rel_h': h / max_h,               # قد نسبت به بلندترین شکل
            'aspect': w / h,
            'fill': area / float(w * h),
            'outer_circ': outer_circ,         # گردی کل شکل
            'has_hole': has_hole,
            'hole_circ': hole_circ,           # گردی سوراخ داخلی
        })

    shapes.sort(key=lambda s: s['x'])
    return shapes


# ------------------------------------------------------------------
# قانون تشخیص صفر / پنج
# ------------------------------------------------------------------
def classify_zero_five(s):
    round_outer = s['outer_circ'] > 0.70 and 0.65 <= s['aspect'] <= 1.5

    # ۱) صفر فارسی دایره‌ی کوچک است؛ پنج هم‌قد بقیه‌ی ارقام است
    if s['rel_h'] < 0.70 and 0.5 <= s['aspect'] <= 1.8:
        return '0'

    # ۲) داخلش خالی و دایره‌ای، و کل شکل گرد => صفر
    #    (مثلاً وقتی همه‌ی ارقام خط صفر هستند و قدها برابرند)
    if s['has_hole'] and s['hole_circ'] > 0.65 and round_outer:
        return '0'

    # ۳) بلند است و سوراخش دایره نیست (قلبی) => پنج
    return '5'


def looks_like_slash(s):
    return (not s['has_hole']) and s['aspect'] < 0.5 and s['fill'] < 0.6


# ------------------------------------------------------------------
# نسبت دادن شکل‌ها به کاراکترهای OCR
# ------------------------------------------------------------------
def match_shapes(text, shapes):
    n = len(text)

    # حالت ایده‌آل: تعداد برابر
    if len(shapes) == n:
        return list(shapes)

    # حالت اسلش: شکل اسلش‌ها را کنار بگذار
    plain = text.replace('/', '')
    if len(plain) != n:
        digit_shapes = [s for s in shapes if not looks_like_slash(s)]
        if len(digit_shapes) == len(plain):
            it = iter(digit_shapes)
            return [None if c == '/' else next(it) for c in text]

    # حالت کلی: تطبیق موقعیتی (مقاوم در برابر شکل اضافه/کم)
    x0 = min(s['x'] for s in shapes)
    x1 = max(s['x'] + s['w'] for s in shapes)
    slot = (x1 - x0) / float(n)

    mapping = []
    for k in range(n):
        cx = x0 + (k + 0.5) * slot
        best = min(shapes, key=lambda s: abs(s['x'] + s['w'] / 2.0 - cx))
        dist = abs(best['x'] + best['w'] / 2.0 - cx)
        mapping.append(best if dist <= 0.75 * slot else None)
    return mapping


# ------------------------------------------------------------------
# اصلاح ۰ و ۵ در یک بلوک متنی OCR
# ------------------------------------------------------------------
def fix_persian_digits(image_crop, ocr_text):
    text = re.sub(r'[^0-9/]', '', normalize_digits(ocr_text))
    if not text:
        return ""

    shapes = get_shapes(image_crop)
    if DEBUG:
        print(f"  OCR: {text} | shapes: {len(shapes)}")

    if not shapes:
        return text.replace('/', '')

    mapping = match_shapes(text, shapes)

    chars = list(text)
    for idx, ch in enumerate(chars):
        s = mapping[idx]
        if ch in ('0', '5') and s is not None:
            new = classify_zero_five(s)
            if DEBUG:
                print(f"  #{idx} ocr={ch} -> {new} | hole={s['has_hole']} "
                      f"hole_circ={s['hole_circ']:.2f} outer_circ={s['outer_circ']:.2f} "
                      f"rel_h={s['rel_h']:.2f} aspect={s['aspect']:.2f}")
            chars[idx] = new

    return "".join(chars).replace('/', '')


def save_debug_image(thresh, blocks, image_path):
    """blocks: لیست (x_min, y_min, crop) ؛ کادر و برچسب هر شکل را می‌کشد"""
    vis = cv2.cvtColor(thresh, cv2.COLOR_GRAY2BGR)
    for x_min, y_min, crop in blocks:
        _, th = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        for s in get_shapes(crop):
            # 4 = حاشیه‌ای که در get_shapes اضافه شده
            x = x_min + s['x'] - 4
            y = y_min + s['y'] - 4
            label = classify_zero_five(s)
            color = (0, 160, 0) if label == '0' else (0, 0, 255)
            cv2.rectangle(vis, (x, y), (x + s['w'], y + s['h']), color, 2)
            cv2.putText(vis, label, (x, max(12, y - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    out = "debug_" + os.path.basename(image_path)
    cv2.imwrite(out, vis)
    print("  debug image saved:", out)


# ------------------------------------------------------------------
# اعتبارسنجی کد ملی ایران + رفع ابهام ۰/۵ با چک‌سام (پشتیبان)
# ------------------------------------------------------------------
def is_valid_national_id(code):
    if len(code) != 10 or not code.isdigit():
        return False
    if len(set(code)) == 1:
        return False
    s = sum(int(code[i]) * (10 - i) for i in range(9))
    r = s % 11
    check = r if r < 2 else 11 - r
    return int(code[9]) == check


def resolve_national_id(code):
    if is_valid_national_id(code):
        return code

    idx = [i for i, c in enumerate(code) if c in '05']
    best = None
    for combo in itertools.product('05', repeat=len(idx)):
        cand = list(code)
        for i, c in zip(idx, combo):
            cand[i] = c
        cand = ''.join(cand)
        if is_valid_national_id(cand):
            dist = sum(a != b for a, b in zip(cand, code))
            if best is None or dist < best[0]:
                best = (dist, cand)

    return best[1] if best else code


# ------------------------------------------------------------------
# اصلاح فاصله‌های اضافه در متن فارسی (مثل «علیر ضا» → «علیرضا»)
# ------------------------------------------------------------------
# حروفی که به حرف بعدی نمی‌چسبند و OCR بعدشان فاصله‌ی اشتباه می‌گذارد
NON_JOINING = set('اآأإدذرزژوؤة')

# نام‌های مرکب رایج که باید سرهم نوشته شوند
COMPOUND_NAMES = [
    'علیرضا', 'محمدرضا', 'غلامرضا', 'حمیدرضا', 'امیررضا', 'احمدرضا',
    'سیدرضا', 'حسینرضا', 'مهدیرضا', 'آرشرضا',
    'محمدعلی', 'امیرعلی', 'امیرحسین', 'محمدحسین', 'محمدمهدی', 'امیرمحمد',
    'محمدجواد', 'محمدامین', 'محمدحسن', 'محمدصادق', 'محمدهادی', 'امیرعباس',
    'عبدالله', 'عبدالرضا', 'عبدالحسین', 'عبدالرحیم', 'عبدالرحمن', 'عبدالمجید',
    'نصرالله', 'فتح‌الله', 'حبیب‌الله', 'روح‌الله', 'ذبیح‌الله', 'اسدالله',
    'فاطمه‌زهرا', 'زهراسادات', 'فاطمه‌سادات',
]


def normalize_persian_text(t):
    # ي و ك عربی → ی و ک فارسی
    t = t.replace('ي', 'ی').replace('ك', 'ک').replace('ى', 'ی')
    return re.sub(r'\s+', ' ', t).strip()


def fix_persian_spacing(text):
    text = normalize_persian_text(text)

    # ۱) نام‌های مرکب شناخته‌شده: هر فاصله‌ای بین حروفشان حذف شود
    for name in COMPOUND_NAMES:
        letters = name.replace('\u200c', '')
        pattern = r'\s*'.join(re.escape(ch) for ch in letters)
        text = re.sub(pattern, name, text)

    # ۲) قانون حرف نچسب: اگر کلمه به حرف نچسب ختم شود و تکه‌ی بعدی
    #    خیلی کوتاه باشد (۱ یا ۲ حرف، که کلمه‌ی مستقل نیست) => بچسبان
    tokens = text.split(' ')
    merged = []
    for tok in tokens:
        if (merged and merged[-1] and merged[-1][-1] in NON_JOINING
                and len(tok) <= 2 and tok not in ('و',)):
            merged[-1] += tok
        else:
            merged.append(tok)
    return ' '.join(merged)


def join_persian_words(words):
    """words: لیست (متن، x_min، x_max، ارتفاع)
    کلمات را راست‌به‌چپ مرتب می‌کند و اگر فاصله‌ی واقعی بین کادرها
    کوچک بود، بدون فاصله به هم می‌چسباند."""
    words = sorted(words, key=lambda w: -w[2])   # از راست به چپ
    result = words[0][0]
    prev = words[0]
    for cur in words[1:]:
        gap = prev[1] - cur[2]                    # فاصله‌ی افقی بین دو کادر
        h = max(1.0, (prev[3] + cur[3]) / 2.0)
        if gap < 0.25 * h:                        # فاصله‌ی داخل کلمه
            result += cur[0]
        else:                                     # فاصله‌ی واقعی بین دو کلمه
            result += ' ' + cur[0]
        prev = cur
    return fix_persian_spacing(result)


# ------------------------------------------------------------------
# OCR
# ------------------------------------------------------------------
_reader = None


def get_reader():
    global _reader
    if _reader is None:
        try:
            import easyocr
        except ImportError as exc:
            raise RuntimeError("EasyOCR is required for the web OCR stage; install dococr[web]") from exc
        _reader = easyocr.Reader(['fa', 'en'], gpu=False)
    return _reader


DIGIT_ALLOW = '0123456789/۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'


def make_variants(cropped_img):
    """چند نسخه‌ی پیش‌پردازش‌شده از یک تصویر (اولی همان روش اصلی است)"""
    gray = cv2.cvtColor(cropped_img, cv2.COLOR_BGR2GRAY)
    variants = []

    # ۱) Otsu ×۲ (روش اصلی)
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(('otsu2x', cv2.resize(otsu, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))

    # ۲) خاکستری با افزایش کنتراست (بدون باینری، رقم‌های نازک خراب نمی‌شوند)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
    variants.append(('clahe3x', cv2.resize(clahe, None, fx=3, fy=3, interpolation=cv2.INTER_LANCZOS4)))

    # ۳) آستانه‌ی تطبیقی (در برابر سایه و نویز پس‌زمینه مقاوم‌تر)
    ad = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                               cv2.THRESH_BINARY, 31, 10)
    variants.append(('adaptive2x', cv2.resize(ad, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))

    # ۴) کانال قرمز (متن تیره روی پس‌زمینه‌ی سبز کنتراست بهتری دارد)
    red = cropped_img[:, :, 2]
    _, red_otsu = cv2.threshold(red, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(('red3x', cv2.resize(red_otsu, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)))

    # ۵) خاکستری ساده ×۲
    variants.append(('gray2x', cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)))
    return variants


def ocr_digits_variant(img, reader, mag=1.5):
    """یک تصویر را می‌خواند و اصلاح ۰/۵ را اعمال می‌کند.
    خروجی: (متن اصلاح‌شده، بلوک‌ها برای debug، میانگین اطمینان)"""
    results = reader.readtext(img, allowlist=DIGIT_ALLOW, mag_ratio=mag, detail=1)
    results.sort(key=lambda r: min(p[0] for p in r[0]))   # چپ به راست

    TH, TW = img.shape[:2]
    pad = 4
    out = ""
    blocks = []
    confs = []
    for bbox, text, prob in results:
        x_min = max(0, int(min(p[0] for p in bbox)) - pad)
        x_max = min(TW, int(max(p[0] for p in bbox)) + pad)
        y_min = max(0, int(min(p[1] for p in bbox)) - pad)
        y_max = min(TH, int(max(p[1] for p in bbox)) + pad)

        crop = img[y_min:y_max, x_min:x_max]
        blocks.append((x_min, y_min, crop))
        out += fix_persian_digits(crop, text)
        confs.append(prob)

    conf = sum(confs) / len(confs) if confs else 0.0
    return out, blocks, conf


def vote_digits(candidates):
    """candidates: لیست (رشته‌ی ارقام، وزن).
    فقط نتایج ۸ یا ۱۰ رقمی را می‌پذیرد و برای هر جایگاه، رقمی را که
    بیشترین وزن را دارد انتخاب می‌کند (مثلاً ۶ در برابر ۲)."""
    valid = [(d, w) for d, w in candidates if len(d) in (8, 10)]
    if not valid:
        return None

    len_weight = {}
    for d, w in valid:
        len_weight[len(d)] = len_weight.get(len(d), 0.0) + w
    target = max(len_weight, key=len_weight.get)

    group = [(d, w) for d, w in valid if len(d) == target]
    result = ""
    for pos in range(target):
        tally = {}
        for d, w in group:
            tally[d[pos]] = tally.get(d[pos], 0.0) + w
        result += max(tally, key=tally.get)
    return result


def extract_info(image_path, crop_ratio=0.65):
    print(f"\nدر حال پردازش تصویر: {image_path} ...")

    img = cv2.imread(image_path)
    if img is None:
        return "تصویر پیدا نشد. مسیر را چک کنید."

    h, w = img.shape[:2]
    cropped_img = img[0:h, 0:max(1, int(w * crop_ratio))]

    reader = get_reader()

    variants = make_variants(cropped_img)

    # --- پاس اصلی (همان روش قبلی) ---
    name0, img0 = variants[0]
    corrected_text, debug_blocks, conf0 = ocr_digits_variant(img0, reader)
    primary_digits = re.sub(r'[^0-9]', '', normalize_digits(corrected_text))

    if DEBUG:
        save_debug_image(img0, debug_blocks, image_path)
        print(f"  [{name0}] {primary_digits} (conf={conf0:.2f})")

    digits_only = primary_digits

    # --- اگر عدد به نظر می‌رسد (نه نام)، با چند پیش‌پردازش دیگر هم بخوان و رأی بگیر ---
    if len(primary_digits) >= 6:
        candidates = [(primary_digits, conf0 + 0.1)]   # پاس اصلی کمی وزن بیشتر
        for name, vimg in variants[1:]:
            try:
                txt, _, conf = ocr_digits_variant(vimg, reader)
            except Exception as e:
                if DEBUG:
                    print(f"  [{name}] error: {e}")
                continue
            d = re.sub(r'[^0-9]', '', normalize_digits(txt))
            if DEBUG:
                print(f"  [{name}] {d} (conf={conf:.2f})")
            candidates.append((d, conf))

        voted = vote_digits(candidates)
        if voted:
            if DEBUG and voted != primary_digits:
                print(f"  vote result: {voted} (primary was {primary_digits})")
            digits_only = voted

    # ================= شماره ملی (۱۰ رقم) =================
    if len(digits_only) == 10:
        national_id = resolve_national_id(digits_only)
        return f"شماره ملی : {national_id}\nNational ID: {national_id}"

    # ================= تاریخ (۸ رقم) =================
    elif len(digits_only) == 8:
        year = digits_only[0:4]
        month = digits_only[4:6]
        day = digits_only[6:8]

        # رقم اول ماه فقط ۰ یا ۱ و رقم اول روز فقط ۰ تا ۳ می‌تواند باشد
        if month[0] == '5':
            month = '0' + month[1]
        if day[0] == '5':
            day = '0' + day[1]

        formatted_date = f"{year}/{month}/{day}"
        return f"تاریخ : {formatted_date}\nDate: Year: {year}, Month: {month}, Day: {day}"

    # ================= متن (نام و نام خانوادگی) =================
    else:
        print("عددی با طول صحیح یافت نشد. تلاش برای خواندن متن...")

        text_gray = cv2.cvtColor(cropped_img, cv2.COLOR_BGR2GRAY)
        gaussian = cv2.GaussianBlur(text_gray, (0, 0), 2.0)
        sharpened = cv2.addWeighted(text_gray, 1.5, gaussian, -0.5, 0)
        text_img = cv2.resize(sharpened, None, fx=3, fy=3, interpolation=cv2.INTER_LANCZOS4)

        results_text = reader.readtext(text_img, mag_ratio=2.0)

        words = []   # (متن، x_min، x_max، ارتفاع)
        for bbox, raw_text, confidence in results_text:
            clean_txt = re.sub(r'[^\w\s\u0600-\u06FF]', '', raw_text.strip())
            if len(clean_txt) > 0 and re.search(r'[\u0600-\u06FF]', clean_txt) and confidence > 0.1:
                xs = [p[0] for p in bbox]
                ys = [p[1] for p in bbox]
                words.append((clean_txt, min(xs), max(xs), max(ys) - min(ys)))

        if words:
            final_text = join_persian_words(words)
            return f"متن : {final_text}\nText: {final_text}"
        else:
            return f"خطا: فرمت ناشناخته. (متن خام: {corrected_text})"


# --- تست برنامه ---
if __name__ == "__main__":
    print(extract_info('birth_date.png'))
    print(extract_info('national_code.png'))
    print(extract_info('expiry_date.png'))
    print(extract_info('father_name.png'))
    print(extract_info('last_name.png'))
    print(extract_info('first_name.png'))


PERSIAN_DIGITS = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')


def extract_field(image_path, field):
    """Extract one of the six saved field crops using the supplied EasyOCR logic."""
    report = extract_info(image_path, crop_ratio=1.0)
    if not isinstance(report, str):
        return {"value": None, "raw": None, "status": "unreadable"}
    if field == "national_code":
        match = re.search(r"National ID:\s*([0-9۰-۹٠-٩]{10})", report)
        value = normalize_digits(match.group(1)) if match else None
    elif field in ("birth_date", "expiry_date"):
        match = re.search(r"تاریخ :\s*([0-9۰-۹٠-٩]{4}/[0-9۰-۹٠-٩]{2}/[0-9۰-۹٠-٩]{2})", report)
        value = normalize_digits(match.group(1)) if match else None
    else:
        match = re.search(r"Text:\s*(.+)", report)
        value = match.group(1).strip() if match else None
    if value and field in ("national_code", "birth_date", "expiry_date"):
        value = value.translate(PERSIAN_DIGITS)
    return {"value": value, "raw": report, "status": "ok" if value else "not_found"}
