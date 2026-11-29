# Exported Model Artifacts — Intel Image Classification (MobileNetV2)

This directory contains the exported, inference-ready MobileNetV2 classifier and all supporting metadata produced from `checkpoints/stage2_best.keras` (no retraining or weight modifications after Phase 3 evaluation).

## Artifact Inventory

- `intel_mobilenetv2.keras` — Complete Keras 3 model (`2,265,670` parameters; zero `Lambda` layers; requires no custom objects).
- `saved_model/` — TensorFlow Serving SavedModel exported via `model.export(...)`.
- `class_names.json` — Fixed 6-class index-to-label mapping.
- `preprocessing_config.json` — Input dimensions, pixel range, in-model rescaling specification, and SavedModel signature details.
- `training_config.json` — Seeds, split sizes, resolution probe rationale, Stage 1 & Stage 2 hyperparameters, and exact library versions.
- `evaluation_metrics.json` — Phase 2 validation metrics and Phase 3 single-run `seg_test` evaluation metrics (in separate sections).

## Input Requirements

- **Resolution:** `160 x 160`
- **Channels & Order:** `3` channels, `RGB`
- **Data Type & Range:** `float32` raw pixel values in `[0.0, 255.0]`
- **Rescaling:** Handled **inside** the model by `Rescaling(scale=1/127.5, offset=-1.0)` (maps `[0, 255]` to `[-1.0, 1.0]`). Do **not** apply `tf.keras.applications.mobilenet_v2.preprocess_input` externally.
- **Confidence Note:** Softmax outputs are uncalibrated model confidence scores, not calibrated probabilities.

## Class List (Index Order)

```json
["buildings", "forest", "glacier", "mountain", "sea", "street"]
```

## TensorFlow Serving Signature (`saved_model/`)

- **Available signatures:** `serve`, `serving_default`
- **Serving signature name:** `serving_default`
- **Input tensor:** name `input_rgb`, shape `[None, 160, 160, 3]`, dtype `float32`
- **Output tensor:** name `output_0`, shape `[None, 6]`, dtype `float32`

## Example Loading & Inference

### Option 1: Load `.keras` Model (Keras 3 / TensorFlow 2.21)

```python
import json
import numpy as np
import tensorflow as tf

class_names = json.loads(open("artifacts/class_names.json", encoding="utf-8").read())
model = tf.keras.models.load_model("artifacts/intel_mobilenetv2.keras", compile=False)

raw = tf.io.read_file("dataset/archive/seg_pred/seg_pred/10004.jpg")
img = tf.image.decode_jpeg(raw, channels=3)
img = tf.image.resize(tf.cast(img, tf.float32), (160, 160), method="bilinear")
img = tf.clip_by_value(img, 0.0, 255.0)

scores = model(tf.expand_dims(img, axis=0), training=False).numpy()[0]
pred_idx = int(np.argmax(scores))
print(f"Predicted class: {class_names[pred_idx]} ({scores[pred_idx] * 100:.1f}%)")
```

### Option 2: Load `SavedModel` (`saved_model/`)

```python
import json
import numpy as np
import tensorflow as tf

class_names = json.loads(open("artifacts/class_names.json", encoding="utf-8").read())
loaded = tf.saved_model.load("artifacts/saved_model")
infer = loaded.signatures["serving_default"]

raw = tf.io.read_file("dataset/archive/seg_pred/seg_pred/10004.jpg")
img = tf.image.decode_jpeg(raw, channels=3)
img = tf.image.resize(tf.cast(img, tf.float32), (160, 160), method="bilinear")
img = tf.clip_by_value(img, 0.0, 255.0)

outputs = infer(input_rgb=tf.expand_dims(img, axis=0))
scores = outputs["output_0"].numpy()[0]
pred_idx = int(np.argmax(scores))
print(f"Predicted class: {class_names[pred_idx]} ({scores[pred_idx] * 100:.1f}%)")
```

## Verified Parity (`outputs/metrics/export_verification.json`)

Verified in an independent Python process with zero `src.*` imports and no `custom_objects`:
- `.keras` vs `checkpoints/stage2_best.keras`: `max_abs_diff = 0.0` (`atol = 1e-5`, `rtol = 1e-5`)
- `saved_model/` vs `.keras`: `max_abs_diff = 1.371e-6` (`atol = 1e-5`, `rtol = 1e-5`)
