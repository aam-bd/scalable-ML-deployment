"""Export MobileNetV2 model to TensorFlow Serving SavedModel with dual signatures.

Signatures:
1. serving_default: accepts batch of raw byte strings (JPEG/PNG bytes), decodes, resizes to (160, 160),
   casts to float32 [0.0, 255.0], and passes through the backbone.
2. serving_tensor: accepts batch of float32 tensors [batch, 160, 160, 3] in [0.0, 255.0].

Ensures all 263 variables (weights, biases, and non-trainable BatchNormalization statistics)
are fully tracked and exported into variables.data.
"""

import argparse
import os
import shutil
import tensorflow as tf
import keras


class DualSignatureWrapper(tf.Module):
    def __init__(self, base_saved_model):
        super().__init__()
        self.base_saved_model = base_saved_model
        # Use signature callable directly
        if "serving_default" in base_saved_model.signatures:
            self.infer = base_saved_model.signatures["serving_default"]
        elif "serve" in base_saved_model.signatures:
            self.infer = base_saved_model.signatures["serve"]
        else:
            first_sig = list(base_saved_model.signatures.keys())[0]
            self.infer = base_saved_model.signatures[first_sig]
        # Explicitly register variables so tf.saved_model.save packages all variables
        self._all_variables = base_saved_model.variables

    @tf.function(input_signature=[tf.TensorSpec(shape=[None], dtype=tf.string, name="bytes")])
    def serving_default(self, bytes):
        def _decode_and_preprocess(raw_bytes):
            img = tf.io.decode_image(raw_bytes, channels=3, expand_animations=False)
            img = tf.image.resize(img, [160, 160], method="bilinear")
            img = tf.clip_by_value(tf.cast(img, tf.float32), 0.0, 255.0)
            img.set_shape([160, 160, 3])
            return img

        images = tf.map_fn(_decode_and_preprocess, bytes, fn_output_signature=tf.float32)
        images.set_shape([None, 160, 160, 3])
        return self.infer(input_rgb=images)

    @tf.function(input_signature=[tf.TensorSpec(shape=[None, 160, 160, 3], dtype=tf.float32, name="input_rgb")])
    def serving_tensor(self, input_rgb):
        return self.infer(input_rgb=input_rgb)


def export_model(model_source: str, export_dir: str):
    temp_export = "scratch/temp_keras_export"
    if model_source.endswith(".keras"):
        print(f"Loading Keras 3 model from {model_source}...")
        keras_model = keras.models.load_model(model_source, compile=False)
        print("Exporting Keras 3 model to temporary full SavedModel...")
        if os.path.exists(temp_export):
            shutil.rmtree(temp_export)
        keras_model.export(temp_export, format="tf_saved_model")
        base_saved_model = tf.saved_model.load(temp_export)
    else:
        print(f"Loading base SavedModel from {model_source}...")
        base_saved_model = tf.saved_model.load(model_source)

    print(f"Base model loaded. Variable count: {len(base_saved_model.variables)}")
    serving_module = DualSignatureWrapper(base_saved_model)

    signatures = {
        "serving_default": serving_module.serving_default.get_concrete_function(
            tf.TensorSpec(shape=[None], dtype=tf.string, name="bytes")
        ),
        "serving_tensor": serving_module.serving_tensor.get_concrete_function(
            tf.TensorSpec(shape=[None, 160, 160, 3], dtype=tf.float32, name="input_rgb")
        ),
    }

    if os.path.exists(export_dir):
        print(f"Removing existing export directory {export_dir}...")
        shutil.rmtree(export_dir)

    os.makedirs(export_dir, exist_ok=True)
    print(f"Exporting SavedModel to {export_dir} with dual signatures...")
    tf.saved_model.save(serving_module, export_dir, signatures=signatures)
    
    # Clean up temp export
    if os.path.exists(temp_export):
        shutil.rmtree(temp_export)

    var_size = os.path.getsize(os.path.join(export_dir, "variables", "variables.data-00000-of-00001"))
    print(f"Successfully saved SavedModel to {export_dir} (variables.data: {var_size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description="Export serving SavedModel with dual signatures")
    parser.add_argument("--model-source", default="artifacts/saved_model", help="Path to input SavedModel or .keras model")
    parser.add_argument("--export-dir", default="models/classifier/1", help="Export target directory")
    args = parser.parse_args()

    export_model(args.model_source, args.export_dir)


if __name__ == "__main__":
    main()
