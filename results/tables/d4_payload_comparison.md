# Phase D4: Payload Format Comparison Analysis

Comparison between **Base64-encoded JPEG** (`serving_default` signature) and **Raw Float Tensor JSON** (`serving_tensor` signature) measured on Tier 2 (1 replica, 500m/1000m CPU limit) across identical test images.

## 1. Payload Serialization & Wire Size

| Metric | Base64 JPEG (`serving_default`) | Raw Float32 Tensor (`serving_tensor`) | Delta / Overhead Ratio |
|:---|:---:|:---:|:---:|
| **Sample Image Format** | JPEG compressed ($160 \times 160 \times 3$) | Raw float array ($160 \times 160 \times 3$, 76,800 floats) | Uncompressed ASCII float representation |
| **Average Request Payload Size** | **19,712 bytes (19.25 KB)** | **551,633 bytes (538.70 KB)** | **+2,698.5% (27.98x larger)** |
| **HTTP Request Headers** | `Content-Type: application/json` | `Content-Type: application/json` | Identical |
| **In-Memory Pre-Caching** | Pre-encoded at client startup | Pre-sized NumPy array converted to list | Zero client-side image I/O |

---

## 2. Empirical Performance Comparison (1 Replica, Tier 2)

| User Concurrency | Base64 JPEG RPS | Float Tensor RPS | Throughput Penalty | Base64 p50 (ms) | Tensor p50 (ms) | Latency Overhead (p50) | Base64 p95 (ms) | Tensor p95 (ms) |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **1 User** | 78.04 | 35.92 | **-54.0%** | 9.0 | 27.0 | **+200.0% (3.0x)** | 34.0 | 30.0 |
| **2 Users** | 86.75 | 62.71 | **-27.7%** | 12.0 | 29.0 | **+141.7% (2.4x)** | 54.0 | 45.0 |
| **4 Users** | 93.04 | 65.98 | **-29.1%** | 21.0 | 54.0 | **+157.1% (2.6x)** | 84.0 | 75.0 |
| **8 Users** | 93.99 | 70.28 | **-25.2%** | 91.0 | 100.0 | **+9.9%** | 170.0 | 130.0 |
| **16 Users** | 93.41 | 72.51 | **-22.4%** | 180.0 | 190.0 | **+5.6%** | 290.0 | 300.0 |
| **32 Users** | 93.87 | 70.83 | **-24.5%** | 310.0 | 360.0 | **+16.1%** | 470.0 | 510.0 |

---

## 3. Key Observations & Architectural Trade-offs

1. **Wire Transmission Bottleneck:**
   Sending raw floats via JSON expands the payload by **27.98x** (from 19.25 KB to over half a megabyte per image). Over 1,000 requests, this transfers 538 MB instead of 19 MB.
2. **Server-Side JSON Parsing Overhead:**
   TensorFlow Serving must parse 76,800 floating-point numbers from ASCII string tokens into IEEE 754 float32 memory representations. This computational overhead reduces peak sustainable throughput from **93.87 RPS down to 72.51 RPS** (-22.8% drop).
3. **Latency Profile:**
   At low load, base processing latency triples from **9.0 ms to 27.0 ms** due strictly to JSON deserialization.
4. **Recommendation:**
   For REST interfaces, client-side Base64 compression (`serving_default`) is overwhelmingly superior. Raw tensor inputs should be reserved strictly for binary gRPC protocols (`protobuf`), where float serialization is zero-copy and compact.
