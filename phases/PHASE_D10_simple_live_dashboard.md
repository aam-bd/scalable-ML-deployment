# Phase D10: Second (simple) dashboard and complete project manual

> **Mode:** Plan first. Select `/plan` in Antigravity, then paste this whole file. Write the plan and wait for my approval before writing any code or documents.
> **Two parts:** Part A builds the simple dashboard. Part B writes the complete manual. If the session gets long, run Part B in a fresh session after Part A is finished.

---

## 1. Goal

**Part A.** Build a **second, separate, very simple, live-only dashboard** that I can explain to a viva board in two minutes. The existing dashboard stays exactly as it is. The new one shows:

1. Is the cluster healthy right now?
2. Which nodes are up, and which pods (running copies of the model) are on each node?
3. Which pod and node are serving requests right now, and how many hits each received?
4. A few easy live graphs.
5. **Two logs side by side:** a **System log** (instance up or down, pod activity, status, issues) and a **User activity log** (a visitor opens the classifier page and uses it, shown live and saved).
6. A simple demo load panel to make the graphs move.

**Part B.** Write a complete manual for the whole project and both dashboards, for a reader who knows nothing (see section 12).

---

## 2. Protected scope (DO NOT CHANGE ANYTHING EXISTING)

This work is **additive only**. Everything new is a new file.

| Protected | Rule |
|---|---|
| **The existing dashboard (`dashboard/`, its RBAC, its recordings, its ports, its running processes)** | **Stays exactly as it is.** Do not edit, restart, stop, rename, import from, or "improve" it. Do not reuse its port. Copy any snippet you need into the new folder. The two dashboards must be able to run at the same time |
| Core project (`serving/`, `k8s/`, `loadtest/`, `infra/`, `demo/`, models, images) | No edits, no renames, no deletes |
| D1 to D9 results, charts, README, existing docs | Read only |
| `PROGRESS.md` and any progress or log file | **Do not touch.** This work is not recorded there |
| Cluster state: Deployments, HPA, Services, Nodes, overlays, replica counts, permissions | No `kubectl apply/edit/patch/scale/delete/drain/cordon`. Read-only commands only. No new ServiceAccounts, Roles or tokens |
| Proxmox, VMs, tunnel, registry, the existing public demo gateway | Do not touch |

New files go only here:
- `dashboard_lite/` (the simple dashboard and its classifier page)
- `docs/manual/` (the manual)

**Evidence required in the final report:** `git status` and `git diff --stat` showing **no modified tracked file** (only new untracked files), and a before and after listing of the Deployment, HPA and Service (name, replica counts, resourceVersion) showing the dashboard did not change them.

---

## 3. Tokens

Use the **token(s) already saved** from the existing setup (the read-only Kubernetes token and whatever the existing demo load already uses), read-only, from the existing `.env`. Copy the value into `dashboard_lite/.env` (git-ignored) or point to the existing file path.

- **No new token is needed.** Do not create, rotate or regenerate tokens or ServiceAccounts.
- If the existing token does not work, **stop and tell me.** Do not fix it by creating a new one.

---

## 4. Scope

### IN (build exactly this)

| # | Feature |
|---|---|
| 1 | Health banner (green, yellow, red) with one plain sentence |
| 2 | Summary numbers: nodes up, pods ready, requests per second, response time, errors |
| 3 | Node cards with the pods inside, each pod showing state, hits and a "serving now" indicator |
| 4 | Four live graphs, last 10 minutes |
| 5 | **System log** in plain English (section 7) |
| 6 | **User activity log** plus a small classifier page for visitors (section 8) |
| 7 | Demo load: three preset buttons and a stop button (section 9) |
| 8 | The complete manual (Part B) |

### OUT (do not build, even if it seems useful)

Recording or replay, history database, viewer mode or tunnel, login screens, pod delete / scale / restart buttons, rollout views, custom load patterns, image upload for the demo load, Locust validation, time-window selectors, pause, detail panels, log filters, exports, presentation-mode toggle, multiple run modes.

If you think something OUT is needed, list it as a question in the plan. Do not build it.

---

## 5. Screen layout (dashboard, single page, no scrolling on 1080p)

```text
+--------------------------------------------------------------------+
| CLUSTER HEALTH: [GREEN] HEALTHY                                     |
| "4 of 4 nodes ready, 3 of 3 pods ready, answering in 38 ms"         |
+--------------------------------------------------------------------+
| Nodes up | Pods ready | Requests/sec | Response time | Errors        |
|   4/4    |    3/3     |     42       |    38 ms      |   0           |
+--------------------------------------------------------------------+
| NODES AND PODS                                                      |
| [k3s-worker-1]      [k3s-worker-2]      [k3s-worker-3]   [k3s-server]|
|  Ready              Ready               Ready            Ready      |
|  pod-a  Running     pod-b  Running      pod-c  Running   (control   |
|   hits: 1,240        hits: 1,198         hits: 1,251      plane)    |
|   (pulsing = serving now)                                           |
+--------------------------------------------------------------------+
| GRAPHS (last 10 min)                                                |
| [Requests/sec per pod]     [Response time (ms)]                     |
| [CPU % per pod]            [Number of ready pods]                   |
+--------------------------------------------------------------------+
| DEMO LOAD: [Light][Medium][Heavy][Stop]  Demo load: Medium, 42 s left|
+---------------------------------+----------------------------------+
| SYSTEM LOG (newest first)       | USER ACTIVITY (newest first)      |
| 12:04:10 OK  Pod B started on   | 12:05:11 Visitor A3F2 got: forest |
|          worker-2               |          94.7%, 41 ms             |
| 12:04:02 INFO Autoscaler 1 -> 3 | 12:05:09 Visitor A3F2 uploaded a  |
| 12:03:55 WARN Pod C not ready   |          JPEG (84 KB)             |
| 12:03:20 ISSUE Node worker-3    | 12:05:02 Visitor A3F2 opened the  |
|          went down              |          classifier page          |
|                                 | Visitors: 3  Predictions: 17      |
+---------------------------------+----------------------------------+
| Classifier page for visitors: http://<laptop-ip>:8091               |
| Caption: "CPU updates about every 15 s (Kubernetes limit)"          |
+--------------------------------------------------------------------+
```

Each section has a one-line caption in plain words (for example: "Requests/sec: how many predictions the cluster is answering per second").

---

## 6. What each number means and where it comes from

| Shown on screen | Definition (keep it this simple) | Source | Refresh |
|---|---|---|---|
| Health | GREEN: all nodes Ready, at least one pod Ready, probe succeeds. YELLOW: service answers but a node or pod is not Ready. RED: probe fails or no pod is Ready | Rules computed from the items below | 2 s |
| Nodes up | Nodes whose condition Ready is true / total | Kubernetes API | 2 s |
| Pods ready | Serving pods with Ready true / total | Kubernetes API | 2 s |
| Pod state | Running, Starting (Pending or ContainerCreating), Stopping (Terminating), Failed | Kubernetes API | 2 s |
| Hits per pod | Total prediction requests that pod has received (TF Serving request counter) | TF Serving monitoring endpoint through the API server pod proxy | 5 s |
| Requests/sec | Sum over pods of the counter increase per second (server-side, so it also counts load from Locust, the demo load or visitors) | Same counters | 5 s |
| Serving now | A pod whose counter increased in the last 5 s. A node is "serving" if any of its pods is | Same counters | 5 s |
| Response time | Time for one small prediction request through the real Service | Built-in probe, one request every 2 s | 2 s |
| Errors | Probe, demo load and visitor failures in the last minute | Probe, demo load, classifier page | 2 s |
| CPU % per pod | Pod CPU use / its CPU request | metrics-server | about 15 s, say so |
| Autoscaler line | HPA desired vs current replicas | Kubernetes API | 2 s |

If a source is unreachable, show "no data" on that item and a small banner. **Never show invented or estimated numbers.**

---

## 7. System log (instances, pods, status, issues)

Plain English, last 50 lines, newest first, 24 h time of day. Each line has a severity shown by **icon and word**: OK, INFO, WARN, ISSUE.

| Kind | Example line | Severity |
|---|---|---|
| Pod started / ready | "Pod `b` started on `k3s-worker-2`" / "Pod `b` is ready" | OK |
| Pod stopped | "Pod `b` stopped" | INFO |
| Autoscaler | "Autoscaler changed pods from 1 to 3 (reason: CPU)" | INFO |
| Node up / down | "Node `k3s-worker-3` went down" / "Node `k3s-worker-3` is back" | ISSUE / OK |
| Pod not ready | "Pod `c` is not ready yet" | WARN |
| Restart | "Pod `c` restarted (count 1 -> 2)" | WARN |
| Crash or kill | "Pod `c` was killed (out of memory)" or "Pod `c` keeps crashing" | ISSUE |
| Cannot place a pod | "A pod could not be placed on any node" | ISSUE |
| Health check failing | "Pod `c` is failing its health check" | WARN |
| Service probe failing | "The service is not answering" / "The service is answering again" | ISSUE / OK |
| Data source unreachable | "Cannot reach the Kubernetes API" | ISSUE |
| Demo load | "Demo load started: Medium" / "Demo load stopped" | INFO |

Source: Kubernetes events plus the changes the dashboard notices between refreshes, translated by a small table in the code. Drop noisy events (for example repeated "Pulled" lines). Do not show raw Kubernetes wording.

**Pod container logs (optional):** only if the existing read-only permission already allows reading pod logs. If it does not, do **not** change permissions. Ask me in the plan.

---

## 8. User activity log and classifier page

**Purpose:** show live what visitors do: someone opens the classifier page, uploads an image, and gets a result.

### Where the visitors go (decide in the plan, default shown)

- **Default:** a small **classifier page built into the new project** (`dashboard_lite/`), on its own port **8091**, separate from the dashboard port 8090. Nothing existing is touched.
- **Alternative (only with my approval in the plan):** also show activity from the existing public demo gateway. This is allowed **only read-only** (for example reading logs it already writes) and **only if the gateway already records the fields needed**. The gateway must not be modified. If this cannot be done read-only, say so and keep the default.

### Classifier page (very small)

- One page: file chooser, a "Classify" button, the result (class name, a bar for each of the six classes, response time), and a note that confidence is a softmax score, not a calibrated probability.
- It sends the image to the existing TF Serving Service (`serving_default`, base64 JPEG/PNG) and shows the answer.
- Validate that it is a real JPEG or PNG (Pillow), limit size (5 MB), rate-limit per visitor, no stack traces to the user, CORS off.
- A visible notice: "This demo logs your usage (anonymous ID, result, time). Images are not saved."
- Binding: port 8091 listens on `127.0.0.1` by default. An environment variable (`TRY_BIND=0.0.0.0`) lets people on the same network use it. **The dashboard on port 8090 must always listen on `127.0.0.1` only.**

### What is logged

| Event | Example line |
|---|---|
| Opened the page | "Visitor A3F2 opened the classifier page" |
| Uploaded an image | "Visitor A3F2 uploaded a JPEG (84 KB)" |
| Got a result | "Visitor A3F2 got: forest, 94.7% confident, 41 ms" |
| Rejected or failed | "Visitor A3F2: upload rejected (not an image)" / "service did not answer" |

- Visitor ID = a short code from a salted hash (salt random at each start). Never store raw IP addresses, image contents or file names.
- Shown live (last 100 lines) and also **saved** to `dashboard_lite/data/user_activity.jsonl` (git-ignored, rotated at 5 MB, keep 3 files). This saved file is the only thing the dashboard writes to disk.
- Small counters above the log: visitors since start, predictions made, last predicted class.

---

## 9. Demo load (as simple as possible)

| Item | Rule |
|---|---|
| Controls | Buttons: Light, Medium, Heavy, Stop. Nothing else |
| What it sends | Prediction requests using the sample images already in `loadtest/payloads` (copy, do not move), base64 JPEG signature, spread across the six classes |
| Presets | Propose three concurrency numbers from the D4 results: Light is easy for one pod, Medium is about half of what one pod can handle, Heavy is enough to make the autoscaler add pods but stays under the safety cap. Show numbers and reasoning in the plan and wait for my approval |
| Duration | Fixed 60 seconds, then it stops by itself |
| Safety | One test at a time. Stop works at any moment. Auto-stop if more than 20% of requests fail for 10 seconds. Hard cap on concurrency from an environment variable. Dashboard on `127.0.0.1` only |
| Display | One line: "Demo load: Medium, running, 42 s left, 38 requests/sec sent, 0 failed". Labeled "DEMO LOAD, not a benchmark" |

The four graphs are the live view of what the load does. The demo load has no charts of its own. Demo load requests appear in System log lines (started, stopped) but **not** in the User activity log.

---

## 10. Simplicity rules

1. **Plain words.** Use "pod (running copy of the model)" once in a caption, then just "pod". No jargon on screen such as ReplicaSet, taints or resourceVersion.
2. **Colors and icons together.** Never color alone.
3. **Large readable text,** good contrast, works on a projector. One theme only.
4. **Small code.** Aim for about 500 lines of backend and 500 of frontend in total, readable and commented, so a student can explain it line by line. Prefer plain loops over clever abstractions.
5. **Plain JavaScript, no framework, no build step.** Charts drawn by hand (canvas or SVG) or by one tiny library vendored locally. No CDN, no external fonts. It must work offline.
6. **Plain polling.** The browser asks `/api/state` every 2 seconds. No streaming, no websockets.
7. **Graph history in memory only,** last 10 minutes, lost on restart (intended). The only saved data is the user activity file.
8. **No database, no settings screen.** Settings in `dashboard_lite/.env`.

---

## 11. Technical decisions and Part A workflow

| Item | Decision |
|---|---|
| Folder | `dashboard_lite/` with `app.py`, `static/` (`index.html`, `app.js`, `style.css`), `classifier_page/` (its page), `requirements.txt`, `.env.example`, `.gitignore`, `README.md` |
| Backend | Python and FastAPI. Dashboard app on `127.0.0.1:8090`, classifier page on port `8091`. May be one process with two listeners. State the design in the plan |
| Dashboard endpoints (at most six) | `GET /`, `GET /api/state` (everything the page needs, including graph history and both logs), `POST /api/load/start`, `POST /api/load/stop`, `GET /api/health` |
| Cluster access | Read-only, with the existing token (section 3) |
| Run | `python dashboard_lite/app.py`, then open `http://127.0.0.1:8090`. Ports must not clash with the existing dashboard |
| Tunnel and public access | None |

### Step 0: Plan (now)
Read `00_DEPLOYMENT_SPEC.md`, `PROGRESS.md` (read only), and `docs/DASHBOARD.md` if it exists, to find the namespace, deployment and service names, token location and node names. Then write a plan with: the file list, a small data-flow diagram, the demo load preset numbers with reasoning from D4, the decision on where visitors go (section 8), how the two ports and the 127.0.0.1 rule are implemented, risks, and open questions (including the pod-logs permission question). Wait for my approval.

### Stage 1: Status page
Collectors (nodes, pods, autoscaler, per-pod hits, probe) and the top half of the page: health banner, summary numbers, node and pod cards with "serving now". **Stop and show me.**

### Stage 2: Graphs and system log
The four graphs and the System log. **Stop and show me.**

### Stage 3: Classifier page, user activity log and demo load
Then stop. Part A is done when the verification in section 13 passes.

---

## 12. Part B: complete manual

### My original request (follow it fully)

> Create detailed notes (docs, md or pdf; English, Bangla or mixed) on the project, architecture, terms, definitions and so on. Assume someone has the full project but knows nothing about it, not even the underlying technology, and has no idea about the frontend. He wants to know everything about the project. Include screenshots, maps, graphs, visuals (SVG, images) or anything that explains it easily. Define all terms such as p50/p95/p99, HPA, K3s/K8s, SSE, TF, and every term, technology and stack used in the project. Also explain the frontend: how to run it, how it runs, how to tweak something if required, what each option in the frontend means, and why it matters.

### Rules

1. **Location:** `docs/manual/` only. Do not edit any existing file. Copy existing charts into `docs/manual/assets/` (do not move them).
2. **Format:** Markdown source (one file per chapter plus `README.md` as the table of contents), a **single-file HTML** version with inline SVG and CSS that opens offline, and a PDF **only if a converter is already available** (ask before installing anything). State the choice in the plan.
3. **Language:** state your proposal in the plan. Default: clear simple English, with a short Bangla explanation for each chapter summary and each glossary term. I will confirm.
4. **Accuracy:** read the real files. Every number, path, command and setting in the manual must come from a file or a command that actually ran. If something is not in the project, write "not found in the project". Do not guess. Mark any command you could not test as "not tested".
5. **Audience test:** a term must be defined before or where it first appears. At the end, scan the chapters and fix any term used before it is defined.
6. **Do not change the running system:** only read-only commands. If a screenshot needs a dashboard that is not running, tell me what to start; do not restart the existing one.

### Chapters (adjust in the plan if you find a better order)

| # | Chapter | Must contain |
|---|---|---|
| 0 | How to use this manual | Two reading paths: a 15 minute path for the viva and the full path |
| 1 | The project in plain words | The problem, the goal, what was built, the research question, results at a glance |
| 2 | Big picture | Architecture map (SVG): laptop, Proxmox server, VMs, cluster, dashboards. The journey of one prediction request, step by step |
| 3 | Technology primer | Every technology explained from zero, with a simple analogy: container, Docker, image, registry, Kubernetes, K3s vs K8s, node, pod, Deployment, Service, NodePort, probes, HPA, metrics-server, Kustomize, Proxmox, VM, Cloudflare Tunnel, TensorFlow, Keras, SavedModel, TF Serving, REST, gRPC, JSON, base64, FastAPI, SQLite, polling vs SSE vs WebSocket, Locust |
| 4 | The model | Dataset, MobileNetV2, transfer learning, training and evaluation (real numbers and charts), export, verification |
| 5 | Serving | The two signatures, the Docker image, example requests and responses, how preprocessing lives inside the model |
| 6 | The cluster | VM layout, K3s, each manifest explained line by line in simple terms, the three resource tiers |
| 7 | Measuring performance | Plain definitions with worked examples of RPS, latency, **p50, p95, p99**, throughput, saturation, SLO, scaling efficiency, warm-up, repeats; how to read every result chart |
| 8 | Autoscaling, rollouts and failure | HPA loop diagram, timeline of a scale-out, rolling update and rollback, what happens when a node goes down |
| 9 | Demo gateway and tunnel | What the public page does, what is and is not exposed and why |
| 10 | **Existing dashboard (D9)** | Documented as it is (read only): every panel, button and option, what each means, why it matters, data sources, run modes, safety limits, how to run it, how it works inside, how to tweak it (settings, files, what each change does, what is safe and risky), troubleshooting |
| 11 | **Simple dashboard (D10)** | Same depth: every panel, both logs, the classifier page, the demo load, how to run, how it works, how to tweak, troubleshooting |
| 12 | Run everything from scratch | Ordered commands, expected output, common errors and fixes |
| 13 | Glossary A to Z | **Every** term, technology and abbreviation used anywhere in the project, found by scanning the repo, with a one-line definition, a simple example and where it appears |
| 14 | Appendices | File map of the repo, settings reference table (name, default, meaning, effect of changing it), where each number in the manual comes from, limitations and known issues |
| 15 | Viva quick sheet | One to two pages: the two-minute explanation, a 3 minute demo script for the simple dashboard, and likely questions with short answers based on what was really built (mark anything "not tested live") |

### Visuals

Include SVG diagrams (architecture, request journey, pod and node layout, HPA loop, rollout stages, how each dashboard gets its data), the existing result charts, and screenshots of both dashboards if a headless browser is available. If screenshots cannot be captured, draw clearly labeled schematic SVGs ("schematic, not a screenshot") and tell me which screenshots to add by hand.

### Part B steps

- **B0 Plan:** inventory of files and terms found, outline, format and language proposal. Wait for approval.
- **B1:** chapters 0 to 5. Stop and show me.
- **B2:** chapters 6 to 9. Stop and show me.
- **B3:** chapters 10 to 15 (write chapter 11 from the finished new dashboard). Stop and show me.
- **B4:** build the HTML (and PDF if possible), run the checks in section 13, report.

---

## 13. Verification (read-only, no cluster changes)

### Part A

| Check | How |
|---|---|
| Existing dashboard untouched | It still runs and behaves as before, both dashboards run together on different ports, and `git diff --stat` shows no modified tracked file |
| Numbers are right | Compare node and pod status and CPU with `kubectl get nodes`, `kubectl get pods -o wide` and `kubectl top` at the same moment |
| Hits are right | Run a short demo load, then compare each pod's hit increase on the dashboard with the counter increase read directly from the pod |
| Serving indicator | Pods pulse only while their counter increases, and stop within about 10 seconds after the load stops |
| System log | Use the **Heavy** demo load so the existing autoscaler reacts by itself, then check the log lines and the pod graph against `kubectl get hpa` and `kubectl get pods`. Test the issue lines (node down, crash, probe failing) with fixtures. **Do not stop or kill any VM or pod** |
| User activity log | Use the classifier page: open it, upload a valid image, a non-image and an oversized file. Check each log line, the saved file, rotation, and that no raw IP, image or file name is stored |
| Network binding | Port 8090 refuses connections from another machine. Port 8091 follows `TRY_BIND` |
| Offline | Open both pages with the laptop's internet disconnected |
| Safety | Stop button, 60 second auto-stop, error auto-stop (fixture), concurrency cap, upload limits, rate limit |
| Nothing changed in the cluster | Before and after listing of Deployment, HPA and Service |

### Part B

| Check | How |
|---|---|
| Terms | No term used before it is defined. The glossary covers every term found by scanning the repo |
| Facts | Every number, path and command traced to a file or a command that ran. Untested items marked "not tested" |
| Links and files | All internal links and all images resolve. The HTML opens offline |
| Existing dashboard chapter | Matches the real code and settings. Nothing in it describes a feature that is not there |
| Nothing changed | `git diff --stat` shows no modified tracked file |

---

## 14. Final report (give me exactly this)

1. What was built (a short list), how to run both dashboards, and the classifier page address
2. The verification tables with real results (pass or fail, and how each was checked)
3. The "nothing changed" evidence from section 2
4. Anything not tested or not found, stated plainly
5. The list of new files with paths

Do not update `PROGRESS.md` or any log file. Never invent numbers: every figure shown or reported must come from a command that actually ran.
