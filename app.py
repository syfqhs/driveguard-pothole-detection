import hmac, os, csv, io, json, time, uuid, base64, math, zipfile
from pathlib import Path
import numpy as np, cv2, requests
from flask import Flask, request, jsonify, render_template, abort, Response
from dotenv import load_dotenv
load_dotenv()
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
WEIGHTS = Path("weights/best.pt")          # fine-tuned YOLOv8 weights
DB = Path("reports.json")
UP = Path("static/uploads"); UP.mkdir(parents=True, exist_ok=True)
DUP_M = float(os.getenv("DUPLICATE_RADIUS_M", 30))   # reports closer than this (metres) are merged
PRIV = Path("private_uploads"); PRIV.mkdir(exist_ok=True)   # raw photos kept outside /static (used for the review export)
REVIEWS = ("Pending", "Correct", "Partly correct", "False alarm")
W = {"Low": 1, "Medium": 2, "High": 3}
STATUSES = ("New", "In progress", "Fixed")
model = None
if WEIGHTS.exists():
    from ultralytics import YOLO
    model = YOLO(str(WEIGHTS))

def severity(w, h, W_, H_):
    r = (w * h) / (W_ * H_)                # 2D proxy only (no depth); not validated against inspectors
    return "High" if r > .08 else "Medium" if r >= .02 else "Low"

def priority(r):                           # simple heuristic: severity + citizen reports + potholes in image
    if r.get("review") == "False alarm": return 0
    return W.get(r.get("severity"), 1) * 10 + min(r.get("count", 1), 10) * 3 + min(r.get("n", 1), 10)

def save(rows): DB.write_text(json.dumps(rows[:1000]))

def load():
    rows = json.loads(DB.read_text()) if DB.exists() else []
    changed = False
    for r in rows:
        if "id" not in r: r["id"] = uuid.uuid4().hex[:8]; changed = True
        r.setdefault("status", "New"); r.setdefault("count", 1); r.setdefault("review", "Pending"); r.setdefault("created", r.get("time"))
    if changed: save(rows)
    return rows

def num(v):
    try: return float(v) if v is not None else None
    except (TypeError, ValueError): return None

def haversine(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(x))

def save_photo(data):
    if not isinstance(data, str) or not data.startswith("data:image/jpeg;base64,"): return None
    try: raw = base64.b64decode(data.split(",", 1)[1])
    except Exception: return None
    if len(raw) > 1_500_000 or cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) is None: return None
    name = uuid.uuid4().hex[:12] + ".jpg"; (UP / name).write_bytes(raw)
    return "/static/uploads/" + name

def save_raw(data):
    if not isinstance(data, str) or not data.startswith("data:image/jpeg;base64,"): return None
    try: raw = base64.b64decode(data.split(",", 1)[1])
    except Exception: return None
    if len(raw) > 1_500_000 or cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) is None: return None
    name = uuid.uuid4().hex[:12] + ".jpg"; (PRIV / name).write_bytes(raw)
    return name

def clean_boxes(b):                        # normalised [x, y, w, h, conf], at most 20 boxes
    out = []
    if isinstance(b, list):
        for t in b[:20]:
            try:
                x, y, w, h, c = [float(v) for v in t[:5]]
                x, y = min(max(x, 0), 1), min(max(y, 0), 1)
                w, h = min(max(w, 0), 1 - x), min(max(h, 0), 1 - y)
                if w > 0 and h > 0: out.append([x, y, w, h, min(max(c, 0), 1)])
            except (TypeError, ValueError): pass
    return out

def check_pin(pin):
    want = os.getenv("ADMIN_PIN", "")
    if not want or not hmac.compare_digest(pin.encode(), want.encode()): abort(403)   # no PIN set = locked

def notify(text, photo=None):
    t, c = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (t and c): return False
    api = f"https://api.telegram.org/bot{t}/"; f = Path(photo.lstrip("/")) if photo else None
    try:
        if f and f.exists():
            with f.open("rb") as fh: return requests.post(api + "sendPhoto", data=dict(chat_id=c, caption=text[:1024]), files=dict(photo=fh), timeout=20).ok
        return requests.post(api + "sendMessage", data=dict(chat_id=c, text=text), timeout=10).ok
    except requests.RequestException: return False

@app.route("/")
def index(): return render_template("index.html")

@app.route("/predict", methods=["POST"])
def predict():
    img = cv2.imdecode(np.frombuffer(request.files["image"].read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None: return jsonify(error="Not an image"), 400
    H, W_ = img.shape[:2]
    if model is None:
        return jsonify(demo=True, width=W_, height=H, boxes=[dict(x=W_*.3, y=H*.6, w=W_*.15, h=H*.1, conf=.8, severity="Medium")])
    res = model.predict(img, conf=0.05, iou=float(os.getenv("NMS_IOU", 0.7)), verbose=False)[0]
    boxes = []
    for b in res.boxes:
        x1, y1, x2, y2 = b.xyxy[0].tolist()
        boxes.append(dict(x=x1, y=y1, w=x2-x1, h=y2-y1, conf=float(b.conf[0]), severity=severity(x2-x1, y2-y1, W_, H)))
    return jsonify(demo=False, width=W_, height=H, boxes=boxes, threshold=float(os.getenv("CONF_THRESHOLD", .5)))

@app.route("/report", methods=["POST"])
def report():
    d = request.get_json(force=True) or {}
    sev = d.get("severity") if d.get("severity") in W else "Low"
    n = max(1, min(int(num(d.get("n")) or 1), 99))
    lat, lng = num(d.get("lat")), num(d.get("lng"))
    rows = load(); dup = None
    if lat is not None and lng is not None:
        for r in rows:
            if r.get("lat") is not None and r["status"] != "Fixed" and r["review"] != "False alarm" and haversine(lat, lng, r["lat"], r["lng"]) <= DUP_M:
                dup = r; break
    photo = save_photo(d.get("photo")); raw = save_raw(d.get("raw_photo")); boxes = clean_boxes(d.get("boxes")); now = time.strftime("%Y-%m-%d %H:%M")
    if dup:
        dup["count"] += 1; dup["n"] = max(dup["n"], n); dup["time"] = now
        if W[sev] > W[dup["severity"]]: dup["severity"] = sev
        if photo and not dup.get("photo"): dup["photo"] = photo
        if raw and not dup.get("raw"): dup["raw"] = raw; dup["boxes"] = boxes
        rid, count = dup["id"], dup["count"]
    else:
        rid, count = uuid.uuid4().hex[:8], 1
        rows.insert(0, dict(id=rid, time=now, created=now, n=n, severity=sev, location=str(d.get("location", ""))[:200],
                            lat=lat, lng=lng, status="New", count=1, photo=photo, review="Pending", raw=raw, boxes=boxes))
    save(rows)
    maps = f"https://www.google.com/maps?q={lat},{lng}" if lat is not None and lng is not None else ""
    sent = notify(f"DriveGuard report {rid} ({'duplicate x'+str(count) if dup else 'new'})\n{str(d.get('location',''))[:200]}\nPotholes: {n} | Severity: {sev}\n{maps}", photo)
    return jsonify(ok=True, id=rid, duplicate=bool(dup), count=count, notified=sent)

@app.route("/reports")
def reports():
    rows = load()
    pin = request.headers.get("X-Admin-Pin")
    if pin is None:                        # public: only what the maps need
        keys = ("id", "lat", "lng", "severity", "status", "count", "location", "photo", "claims")
        return jsonify([{k: r.get(k) for k in keys} for r in rows if r["review"] != "False alarm"])
    check_pin(pin)
    for r in rows: r["priority"] = priority(r)
    return jsonify(rows)

@app.route("/report/<rid>/status", methods=["POST"])
def set_status(rid):
    check_pin(request.headers.get("X-Admin-Pin", ""))
    st = (request.get_json(force=True) or {}).get("status")
    if st not in STATUSES: return jsonify(error="bad status"), 400
    rows = load()
    for r in rows:
        if r["id"] == rid:
            changed = r["status"] != st; r["status"] = st
            if changed: r["claims"] = 0
            save(rows)
            if changed: notify(f"DriveGuard {rid}: status is now {st}\n{r.get('location','')}", r.get("photo"))
            return jsonify(ok=True)
    return jsonify(error="not found"), 404

@app.route("/report/<rid>/review", methods=["POST"])
def set_review(rid):
    check_pin(request.headers.get("X-Admin-Pin", ""))
    rv = (request.get_json(force=True) or {}).get("review")
    if rv not in REVIEWS: return jsonify(error="bad review"), 400
    rows = load()
    for r in rows:
        if r["id"] == rid: r["review"] = rv; save(rows); return jsonify(ok=True)
    return jsonify(error="not found"), 404

@app.route("/report/<rid>/claim_fixed", methods=["POST"])
def claim_fixed(rid):                      # public hint only; an admin still decides the status
    rows = load()
    for r in rows:
        if r["id"] == rid and r["status"] != "Fixed":
            r["claims"] = r.get("claims", 0) + 1; save(rows)
            if r["claims"] == 1: notify(f"DriveGuard {rid}: a user says this is fixed. Please verify.\n{r.get('location','')}", r.get("photo"))
            return jsonify(ok=True)
    return jsonify(error="not found"), 404

@app.route("/track/<rid>")
def track(rid):                            # public: no photo or coordinates
    for r in load():
        if r["id"] == rid.strip().lower():
            return jsonify({k: r.get(k) for k in ("id", "status", "severity", "count", "created")})
    return jsonify(error="not found"), 404

def safe(v):                               # avoid spreadsheet formula injection
    v = "" if v is None else str(v)
    return "'" + v if v and v[0] in "=+-@" else v

@app.route("/export.csv")
def export():
    check_pin(request.args.get("pin", ""))
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["id", "time", "status", "severity", "priority", "potholes", "citizen_reports", "location", "lat", "lng", "photo"])
    for r in sorted(load(), key=lambda r: -priority(r)):
        w.writerow([safe(r.get(k)) for k in ("id", "time", "status", "severity")] + [priority(r), r["n"], r["count"],
                    safe(r.get("location")), r.get("lat"), r.get("lng"), safe(r.get("photo"))])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=driveguard_reports.csv"})

@app.route("/export_feedback.zip")
def export_feedback():
    check_pin(request.args.get("pin", ""))
    buf = io.BytesIO(); manifest = [["id", "verdict", "time", "location", "file"]]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in load():
            f = PRIV / Path(r.get("raw") or "x").name
            if r.get("review") not in ("Correct", "False alarm") or not f.exists(): continue
            z.write(f, f"images/{r['id']}.jpg")
            lines = [f"0 {x+w/2:.6f} {y+h/2:.6f} {w:.6f} {h:.6f}" for x, y, w, h, _c in r.get("boxes", [])] if r["review"] == "Correct" else []
            z.writestr(f"labels/{r['id']}.txt", "\n".join(lines))
            manifest.append([r["id"], r["review"], r["time"], safe(r.get("location")), f"images/{r['id']}.jpg"])
        mo = io.StringIO(); csv.writer(mo).writerows(manifest); z.writestr("manifest.csv", mo.getvalue())
        z.writestr("README.txt", "Officer-reviewed reports in YOLO format (class 0 = pothole).\n"
            "Correct: labels are the model's boxes that the reviewer approved.\n"
            "False alarm: empty label (assumed no pothole in the photo; check before use).\n"
            "Partly correct and Pending reports are not exported. Boxes of missed potholes are not labelled.\n"
            "Photos may show faces or number plates: blur them and obtain consent before sharing or training.\n")
    return Response(buf.getvalue(), mimetype="application/zip", headers={"Content-Disposition": "attachment; filename=driveguard_review_data.zip"})

FAQ = {"photo": "Take the photo from a safe place, in daylight if possible, with the whole pothole and some road around it.",
       "safe": "Never stop or stand on a live road. Report from the roadside or from a passenger seat."}

@app.route("/chat", methods=["POST"])
def chat():
    q = (request.get_json(force=True) or {}).get("message", "")
    key = os.getenv("LLM_API_KEY")
    if key:
        try:
            r = requests.post(os.getenv("LLM_URL"), headers={"Authorization": f"Bearer {key}"}, timeout=30, json=dict(
                model=os.getenv("LLM_MODEL", "deepseek-chat"), messages=[
                {"role": "system", "content": "You help the public report potholes with the DriveGuard app in Malaysia. Be brief. Explain: take a clear photo, pin the location on the map, check the detection, send the report. Never advise stopping on a live road."},
                {"role": "user", "content": q}]))
            return jsonify(reply=r.json()["choices"][0]["message"]["content"])
        except Exception: pass
    for k, v in FAQ.items():
        if k in q.lower(): return jsonify(reply=v)
    return jsonify(reply="Steps: 1) upload a clear photo, 2) pin the location on the map, 3) check the detected boxes, 4) press Send report.")

if __name__ == "__main__": app.run(debug=True)
