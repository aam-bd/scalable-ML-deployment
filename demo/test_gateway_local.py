import os
import sys
import unittest
from fastapi.testclient import TestClient
from PIL import Image
import io

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from demo.gateway.main import app, MAX_FILE_SIZE_BYTES

class TestGatewayLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_01_index_page(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Intel Image Classifier", resp.text)
        self.assertIn("MobileNetV2", resp.text)

    def test_02_healthz(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data.get("status"), "ok")
        self.assertEqual(data.get("tf_serving"), "healthy")

    def test_03_predict_valid_image(self):
        # Create a small valid test JPEG
        img = Image.new("RGB", (160, 160), color=(73, 109, 137))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        buf.seek(0)

        resp = self.client.post("/predict", files={"file": ("test.jpg", buf, "image/jpeg")})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("predicted_class", data)
        self.assertIn("confidence", data)
        self.assertIn("probabilities", data)
        self.assertIn("latency_ms", data)
        self.assertIn("disclaimer", data)
        self.assertEqual(len(data["probabilities"]), 6)

    def test_04_predict_invalid_image(self):
        # Fake corrupt image
        buf = io.BytesIO(b"NotARealImageBinaryDataAtAll")
        resp = self.client.post("/predict", files={"file": ("bad.jpg", buf, "image/jpeg")})
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertIn("detail", data)

    def test_05_predict_oversized_image(self):
        # Synthetic oversized payload (5MB + 10KB)
        oversized = b"0" * (MAX_FILE_SIZE_BYTES + 10240)
        buf = io.BytesIO(oversized)
        resp = self.client.post("/predict", files={"file": ("huge.jpg", buf, "image/jpeg")})
        self.assertEqual(resp.status_code, 413)

if __name__ == "__main__":
    unittest.main()
