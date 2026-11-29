# Phase D1: Serving model, custom image and local Docker test

You are starting Phase D1 of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md` (shared rules, follow every hard rule)
2. `PROGRESS.md` (confirm the Environment section is filled in; if not, stop and tell me)

Write a short plan and wait for my approval before executing. Do only this phase.

## Tasks

1. **Repo setup.** Create the structure from the spec. Copy the training inputs into `model_source/` (read-only) and record SHA-256 hashes in `PROGRESS.md`. Read `artifacts/preprocessing_config.json` and note the input resolution and pixel range.
2. **Serving export** (`serving/export_serving_model.py`). Build one SavedModel at `models/classifier/1/` with two signatures, using the Keras/TensorFlow export API that works with the installed versions (verify with `saved_model_cli show --all`):
   - `serving_default`: input is a batch of encoded JPEG/PNG **bytes**. Decode (`tf.io.decode_image`/`decode_jpeg`, 3 channels), resize to the training resolution with the same method as training, cast to float32 0-255, call the Phase 4 model. Output: six class probabilities.
   - `serving_tensor`: input is a raw float32 tensor `[batch, H, W, 3]` in 0-255, output the same six probabilities.
   Do not add any extra normalization: the model already contains `Rescaling`.
3. **Equivalence check** (`serving/verify_serving.py`). On at least 200 images from `seg_test` (used here only as inference samples, not for accuracy claims), compare the new SavedModel against the Phase 4 `.keras` model: top-1 must agree on all images, and report the maximum absolute probability difference. If anything disagrees, find out why (resize method, decode differences) and fix it. Report the measured numbers.
4. **Custom image** (`serving/Dockerfile`). `FROM tensorflow/serving:<pinned tag matching the export TensorFlow version>`, copy exactly one model version directory into `/models/classifier/`, set `MODEL_NAME=classifier`, and include `serving/monitoring.config` (Prometheus endpoint enabled) and `serving/batching.config` (present but batching **off** by default). Build and tag `classifier-serving:v1`.
5. **Local test.** Run the container locally. Test REST on `:8501` for both signatures (`signature_name` in the request body; base64 payload as `{"b64": "..."}`), and confirm the model status endpoint. Write `serving/client_test.py`: image path in, predicted class and all probabilities out, using `class_names.json`.
6. **Measurements** (for sizing the Kubernetes requests). Using `docker stats` and logs, record: image size, model load time until ready, idle memory, memory after 50 and 500 requests, and CPU per request at idle load. Also check what `GET /v1/models/classifier` returns **while the model is still loading**, because this decides the readiness probe design in D2. Save everything to `results/raw/d1_container_baseline.json`.
7. Update `PROGRESS.md` with the chosen TF Serving tag, image digest, signature names, tensor shapes, and the measured numbers.

## Do NOT

- Modify anything in the training project's `artifacts/`.
- Use `latest` tags.
- Start Kubernetes work (that is D2).

## Gate

Both signatures answer correctly from the container, equivalence results are reported with real numbers, baseline measurements are saved, and `PROGRESS.md` is updated.
