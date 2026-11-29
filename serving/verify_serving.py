"""Equivalence verification between Phase 4 .keras model and exported SavedModel.

Verifies:
1. Top-1 prediction agreement across at least 200 images from seg_test (must be 100%).
2. Maximum absolute probability difference between .keras, serving_default, and serving_tensor.
Outputs results to results/raw/d1_equivalence.json.
"""

import argparse
import glob
import json
import os
import random
import numpy as np
import tensorflow as tf
import keras


def run_verification(model_path: str, saved_model_path: str, test_dir: str, num_samples: int = 240, output_json: str = "results/raw/d1_equivalence.json"):
    print("=" * 70)
    print("PHASE D1: EQUIVALENCE VERIFICATION")
    print("=" * 70)

    # 1. Load models
    print(f"Loading reference Keras model from {model_path}...")
    keras_model = keras.models.load_model(model_path, compile=False)

    print(f"Loading exported SavedModel from {saved_model_path}...")
    saved_model = tf.saved_model.load(saved_model_path)
    fn_default = saved_model.signatures["serving_default"]
    fn_tensor = saved_model.signatures["serving_tensor"]

    # 2. Collect sample images
    class_dirs = [d for d in glob.glob(os.path.join(test_dir, "*")) if os.path.isdir(d)]
    if not class_dirs:
        raise FileNotFoundError(f"No class subdirectories found in {test_dir}")

    samples_per_class = max(1, num_samples // len(class_dirs))
    all_image_paths = []
    for cd in sorted(class_dirs):
        imgs = glob.glob(os.path.join(cd, "*.jpg")) + glob.glob(os.path.join(cd, "*.jpeg")) + glob.glob(os.path.join(cd, "*.png"))
        random.seed(42)
        random.shuffle(imgs)
        selected = imgs[:samples_per_class]
        all_image_paths.extend(selected)

    print(f"Collected {len(all_image_paths)} test images across {len(class_dirs)} classes.")

    # 3. Iterate and verify
    mismatches_default = 0
    mismatches_tensor = 0
    max_diff_default = 0.0
    max_diff_tensor = 0.0
    diffs_default = []
    diffs_tensor = []

    for idx, img_path in enumerate(all_image_paths):
        raw_bytes = tf.io.read_file(img_path)
        
        # Reference decode & call
        decoded = tf.io.decode_image(raw_bytes, channels=3, expand_animations=False)
        resized = tf.image.resize(decoded, [160, 160], method="bilinear")
        clipped = tf.clip_by_value(tf.cast(resized, tf.float32), 0.0, 255.0)
        tensor_input = tf.expand_dims(clipped, axis=0)

        ref_probs = keras_model(tensor_input, training=False).numpy()[0]

        # SavedModel serving_default (bytes)
        bytes_input = tf.constant([raw_bytes.numpy()])
        out_default = fn_default(bytes=bytes_input)["output_0"].numpy()[0]

        # SavedModel serving_tensor (float tensor)
        out_tensor = fn_tensor(input_rgb=tensor_input)["output_0"].numpy()[0]

        # Check top-1
        ref_pred = int(np.argmax(ref_probs))
        def_pred = int(np.argmax(out_default))
        tens_pred = int(np.argmax(out_tensor))

        if ref_pred != def_pred:
            mismatches_default += 1
            print(f"MISMATCH default on {img_path}: ref={ref_pred}, def={def_pred}")
        if ref_pred != tens_pred:
            mismatches_tensor += 1
            print(f"MISMATCH tensor on {img_path}: ref={ref_pred}, tens={tens_pred}")

        # Differences
        diff_def = float(np.max(np.abs(ref_probs - out_default)))
        diff_tens = float(np.max(np.abs(ref_probs - out_tensor)))

        max_diff_default = max(max_diff_default, diff_def)
        max_diff_tensor = max(max_diff_tensor, diff_tens)

        diffs_default.append(diff_def)
        diffs_tensor.append(diff_tens)

        if (idx + 1) % 50 == 0 or (idx + 1) == len(all_image_paths):
            print(f"Evaluated {idx + 1}/{len(all_image_paths)} images...")

    total_images = len(all_image_paths)
    agreement_default = ((total_images - mismatches_default) / total_images) * 100.0
    agreement_tensor = ((total_images - mismatches_tensor) / total_images) * 100.0

    print("\n" + "=" * 70)
    print("EQUIVALENCE RESULTS SUMMARY")
    print("=" * 70)
    print(f"Images tested:                       {total_images}")
    print(f"Top-1 agreement (serving_default):   {agreement_default:.2f}% ({total_images - mismatches_default}/{total_images})")
    print(f"Top-1 agreement (serving_tensor):    {agreement_tensor:.2f}% ({total_images - mismatches_tensor}/{total_images})")
    print(f"Max abs prob diff (serving_default): {max_diff_default:.6e}")
    print(f"Mean abs prob diff (serving_default):{float(np.mean(diffs_default)):.6e}")
    print(f"Max abs prob diff (serving_tensor):  {max_diff_tensor:.6e}")
    print(f"Mean abs prob diff (serving_tensor): {float(np.mean(diffs_tensor)):.6e}")
    print("=" * 70)

    # 4. Save results
    os.makedirs(os.path.dirname(output_json), exist_ok=True)
    report = {
        "num_images_tested": total_images,
        "classes_tested": [os.path.basename(cd) for cd in class_dirs],
        "top1_agreement_default_pct": agreement_default,
        "top1_agreement_tensor_pct": agreement_tensor,
        "max_abs_diff_default": max_diff_default,
        "mean_abs_diff_default": float(np.mean(diffs_default)),
        "max_abs_diff_tensor": max_diff_tensor,
        "mean_abs_diff_tensor": float(np.mean(diffs_tensor)),
        "status": "PASSED" if (mismatches_default == 0 and mismatches_tensor == 0 and max_diff_default < 1e-4) else "FAILED",
    }

    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Saved equivalence report to {output_json}")

    if mismatches_default > 0 or mismatches_tensor > 0:
        raise ValueError(f"Equivalence failed: {mismatches_default} default mismatches, {mismatches_tensor} tensor mismatches")
    if max_diff_default >= 1e-4:
        raise ValueError(f"Max difference {max_diff_default} exceeds tolerance 1e-4")

    print("GATE CHECK PASSED: 100% Top-1 agreement and negligible probability difference!")


def main():
    parser = argparse.ArgumentParser(description="Verify serving equivalence against .keras model")
    parser.add_argument("--model-path", default="artifacts/intel_mobilenetv2.keras")
    parser.add_argument("--saved-model-path", default="models/classifier/1")
    parser.add_argument("--test-dir", default="E:/SICIP/final_project/dataset/archive/seg_test/seg_test")
    parser.add_argument("--count", type=int, default=240)
    parser.add_argument("--output", default="results/raw/d1_equivalence.json")
    args = parser.parse_args()

    run_verification(args.model_path, args.saved_model_path, args.test_dir, args.count, args.output)


if __name__ == "__main__":
    main()
