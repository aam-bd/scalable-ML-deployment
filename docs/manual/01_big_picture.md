# Chapter 1: The Big Picture (What This Project Does)

If you know nothing about cloud servers, Kubernetes, or AI deployment, start here.

## What Problem Does This Project Solve?

Training an image classification AI model on a laptop is only half the story. In the real world:
- Hundreds of people might upload photos at the same second.
- One single process can freeze, run out of CPU, or drop users while updating model weights.
- Opening your home/lab network directly to the public internet without safety checks invites abuse.

This project takes a trained **6-class scene image classifier** (`MobileNetV2`) and turns it into a **fault-tolerant, measurable, self-scaling service** running across multiple virtual servers, protected behind a safe public web gateway, and watched by two live dashboards.

## How a Single Photo Flows Through the System

![End-to-End Request Flow](assets/diagram_01_system_overview.svg)

Follow the numbers in the diagram:
1. **Visitor uploads a photo:** A user (on a phone via Cloudflare Tunnel, or locally via `http://127.0.0.1:8091`) selects a JPEG or PNG photo (max 5 MB).
2. **Safety Gateway checks the request:** FastAPI rejects huge files (`HTTP 413`), fake images (`HTTP 400`), or spam bursts (`HTTP 429`), converts valid image bytes to Base64 text, and forwards a small JSON request to the cluster. Uploaded images are **never** saved or logged.
3. **Cluster Door (`NodePort :30501`):** Any node in the Proxmox K3s cluster receives the traffic on `10.13.130.137:30501` and routes it only to **Ready** AI Pods.
4. **AI Model Pods (`TF Serving`):** Between `1` and `5` copies of TensorFlow Serving resize the image to `160x160` RGB inside the model graph, run `MobileNetV2`, and answer in roughly `9–30 ms` under normal load.
5. **Prediction returned:** The browser shows the top predicted scene (`buildings`, `forest`, `glacier`, `mountain`, `sea`, or `street`) plus confidence percentages.

## Why There Are Two Dashboards

During development and live evaluation, two complementary tools were built:
- **Full Technical Dashboard (`dashboard/`, port `8080`):** Deep engineering telemetry with 6 synchronized `uPlot` graphs, custom open/closed-loop load shapes, safe cluster actions (opt-in), and offline session replay (`demo_recordings/`). Ideal for deep engineering analysis.
- **Simple Live Dashboard (`dashboard_lite/`, port `8090` + classifier page `8091`):** Created specifically so anyone—including a first-time viewer in a 2-minute viva—can immediately see cluster health (`GREEN / YELLOW / RED`), which nodes hold which pods, live `Serving` pulses, 4 plain graphs, `Light / Medium / Heavy` demo load, and plain-English logs.

---

**বাংলা সংক্ষেপ (Chapter 1):**
এই প্রজেক্টে একটি ছবি-চেনার AI মডেলকে ল্যাপটপ থেকে তুলে কয়েকটি ভার্চুয়াল সার্ভারের (K3s ক্লাস্টার) ওপর বসানো হয়েছে। ভিজিটর ছবি আপলোড করলে Safety Gateway হয়ে সেটি সুস্থ Pod-গুলোতে যায়, উত্তর দেয় এবং দুইটি ড্যাশবোর্ডের মাধ্যমে পুরো সিস্টেম লাইভ দেখা যায়।
