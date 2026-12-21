# DriveGuard: YOLO-based pothole detection and reporting

CSC649 group project. Citizens upload a road photo and a location; a YOLO model detects potholes; reports are merged, prioritised and shown to the authority in a dashboard, with an optional Telegram notification.

**Group members:**
1. AZZALEA BINTI ABD RAZAK
2. NUR IMAN AMIRA BINTI SHAMSULHUDA
3. SYAFIQAH BINTI SUHAIMI

## Features
- Pothole detection (YOLOv8s, single class) with confidence slider and a 2D severity estimate
- Map (OpenStreetMap via Leaflet): click to pin, place search, "Use my location"
- Reports with photo evidence; nearby open reports (default 30 m) are merged and raise priority
- Authority dashboard: priority ranking, status (New / In progress / Fixed), CSV export, optional admin PIN
- Telegram notification, simple help chatbot (optional LLM API key)

## Run locally (Windows)
```
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env      (then edit .env)
python app.py
```
Open http://127.0.0.1:5000. Without `weights/best.pt` the app shows a clearly labelled demo detection.

## Training and experiments
The Colab notebook in `notebooks/` trains and evaluates the models:
- Data: RDD2022 (Czech and India subsets), pothole class D40. Dataset is **not** included; download it from the RDD2022 release (arXiv:2209.08538) and check its licence before redistributing.
- Split 70:15:15 from the labelled training data (the public test set has no labels), with near-duplicate images grouped by perceptual hash.
- Same split, 60 epochs, seed 0: YOLOv8s baseline, YOLOv8s + brightness augmentation, YOLO11s + brightness augmentation.
- Confidence threshold chosen on validation (max F1), then evaluated on the test split.

### Test results (379 images, 552 potholes)
| Model | Threshold | Precision | Recall | F1 | mAP@0.5 | mAP@0.5:0.95 |
|---|---|---|---|---|---|---|
| YOLOv8s baseline | 0.247 | 0.541 | 0.409 | 0.466 | 0.420 | 0.149 |
| YOLOv8s + brightness aug. | 0.256 | 0.558 | 0.408 | 0.471 | 0.436 | 0.150 |
| YOLO11s + brightness aug. | 0.217 | 0.578 | 0.402 | 0.474 | 0.413 | 0.151 |

The differences are very small and come from one seed, so no model is claimed to be better. The deployed model (YOLOv8s + brightness aug.) was selected on validation mAP@0.5:0.95.

## Limitations
- Training data is dominated by India (most positive images); not evaluated on Malaysian roads.
- Many potholes are small; recall is about 0.40 and precision about 0.55 at the chosen threshold.
- Severity is a 2D estimate from box size, not depth, and is not validated against inspectors.
- No user login (optional admin PIN only). Uploaded photos may show faces or number plates; do not publish `static/uploads`.

## Security notes
- Never commit `.env` (API keys, Telegram token). Revoke any token that was exposed.
- Run only on a trusted network; do not expose the development server to the internet.

## Credits
RDD2022 dataset; Ultralytics YOLO; Leaflet; map data (c) OpenStreetMap contributors.
