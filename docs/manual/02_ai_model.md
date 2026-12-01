# Chapter 2: The AI Model Inside (MobileNetV2 & TF Serving)

## What the Model Actually Predicts

From `model_source/class_names.json`, the classifier separates any photo into **6 outdoor/urban scene categories**:

`buildings` · `forest` · `glacier` · `mountain` · `sea` · `street`

## Source Model Numbers (Measured Facts)

All metrics come directly from `model_source/evaluation_metrics.json`:
- **Backbone architecture:** `MobileNetV2` (`2,265,670` total parameters; `1,847,302` trainable during Stage 2 fine-tuning across `52` frozen BatchNorm layers).
- **Input size:** `160 x 160` RGB pixels (`float32` values in `[0.0, 255.0]`).
- **Stage 1 validation accuracy (feature extraction):** `91.26%` (`0.912631` at epoch 6).
- **Stage 2 validation accuracy (fine-tuning):** `92.12%` (`0.921178` at epoch 14).
- **Held-out test set (`seg_test`, 3,000 photos):** **`92.50%` accuracy** (`2,775` correct, `225` misclassified), macro F1 = `0.9264`.
- **Per-class performance highlight:** `forest` reaches `99.16%` F1; `buildings` reaches `92.06%` F1.

> **Important honesty note on "Confidence":** The percentages shown on the web UI (e.g., `forest 99.9%`) come from a **softmax layer**. Softmax always distributes `100%` across the 6 classes—even if you upload a photo of a cat or coffee cup! It shows relative preference among these 6 classes, not calibrated real-world probability.

## How `serving/export_serving_model.py` Prepares the Model

Normally, a Python app uses Pillow or OpenCV before calling Keras. Here, **preprocessing lives inside the TensorFlow graph itself**:
- File exported: `models/classifier/1/` (`variables.data-00000-of-00001` = `18,189,989` bytes, preserving all `263` variables including non-trainable BatchNorm statistics).
- Verification (`results/raw/d1_equivalence.json`): Across `240` `seg_test` images, the exported TF Serving model matched the original Keras model with **`100.00%` top-1 agreement** (`240/240`) and max probability difference of only **`2.384e-6`**.

### Two Ways to Call the Model (Dual Signatures)

| Signature Name | Input Format | Average Payload Size | 1-Pod Sustainable Speed | Best Used For |
| :--- | :--- | :---: | :---: | :--- |
| **`serving_default`** | Compressed JPEG/PNG image wrapped in Base64 text | **`19.25 KB`** (`19,712` bytes) | **`93.04 RPS`** (`p95 = 84.0 ms`) | Web gateways & REST HTTP APIs |
| **`serving_tensor`** | Uncompressed `76,800` float numbers in JSON text | **`538.70 KB`** (`551,633` bytes — **27.98x bigger**) | **`65.98 RPS`** (`p95 = 75.0 ms` @ 4 users; peak `-22.4%` to `-29.1%` slower) | Binary gRPC clients (not JSON REST) |

Because sending half a megabyte of ASCII numbers in JSON forces TF Serving to parse `76,800` text strings per image, **every web client in this project uses `serving_default`**.

---

**বাংলা সংক্ষেপ (Chapter 2):**
আমাদের AI মডেলটি হলো `MobileNetV2`, যা ৬ ধরনের দৃশ্য (`buildings`, `forest`, `glacier`, `mountain`, `sea`, `street`) ৯২.৫০% নির্ভুলতায় চিনতে পারে। ছবি রিসাইজ করার কাজ মডেলের ভেতরেই যুক্ত করা হয়েছে। HTTP JSON-এ বিশাল ফ্লোট অ্যারে না পাঠিয়ে ছোট Base64 JPEG (`serving_default`) পাঠানো হয় বলে স্পিড অনেক বেশি পাওয়া যায়।
