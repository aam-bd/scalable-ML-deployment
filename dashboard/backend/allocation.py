"""Deterministic Kubernetes resource quantity parsing and allocation math.

All CPU values normalize to millicores (m).
All Memory values normalize to Mebibytes (MiB).
"""

import re
from typing import Any, Dict, List, Optional

_BINARY_MEM_FACTORS_MIB = {
    "Ki": 1.0 / 1024.0,
    "Mi": 1.0,
    "Gi": 1024.0,
    "Ti": 1024.0 * 1024.0,
    "Pi": 1024.0 * 1024.0 * 1024.0,
    "Ei": 1024.0 * 1024.0 * 1024.0 * 1024.0,
}

_DECIMAL_MEM_FACTORS_MIB = {
    "k": 1e3 / (1024.0 * 1024.0),
    "K": 1e3 / (1024.0 * 1024.0),
    "M": 1e6 / (1024.0 * 1024.0),
    "G": 1e9 / (1024.0 * 1024.0),
    "T": 1e12 / (1024.0 * 1024.0),
    "P": 1e15 / (1024.0 * 1024.0),
}


def parse_cpu_millicores(quantity: Any) -> float:
    """Converts Kubernetes CPU quantity strings (e.g. '500m', '3', '250000n') to millicores."""
    if quantity is None or quantity == "":
        return 0.0
    if isinstance(quantity, (int, float)):
        return round(float(quantity) * 1000.0, 3)

    s = str(quantity).strip()
    if s.endswith("n"):
        return round(float(s[:-1]) / 1_000_000.0, 3)
    if s.endswith("u"):
        return round(float(s[:-1]) / 1_000.0, 3)
    if s.endswith("m"):
        return round(float(s[:-1]), 3)
    return round(float(s) * 1000.0, 3)


def parse_memory_mib(quantity: Any) -> float:
    """Converts Kubernetes memory quantity strings (e.g. '4052992Ki', '384Mi', '4Gi') to MiB."""
    if quantity is None or quantity == "":
        return 0.0
    if isinstance(quantity, (int, float)):
        return round(float(quantity) / (1024.0 * 1024.0), 2)

    s = str(quantity).strip()
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*([A-Za-z]+)?$", s)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2) or ""

    if unit in _BINARY_MEM_FACTORS_MIB:
        return round(val * _BINARY_MEM_FACTORS_MIB[unit], 2)
    if unit in _DECIMAL_MEM_FACTORS_MIB:
        return round(val * _DECIMAL_MEM_FACTORS_MIB[unit], 2)
    if unit == "":
        return round(val / (1024.0 * 1024.0), 2)
    return 0.0


def mask_ip(ip_str: Optional[str]) -> Optional[str]:
    """Masks IPv4 addresses for public viewer mode (e.g. '10.13.130.179' -> '10.13.xxx.xxx')."""
    if not ip_str:
        return ip_str
    parts = ip_str.split(".")
    if len(parts) == 4:
        return f"{parts[0]}.{parts[1]}.xxx.xxx"
    return "masked"


def compute_pod_spec_resources(pod_obj: Dict[str, Any]) -> Dict[str, float]:
    """Computes effective pod requests and limits following Kubernetes scheduling rules:
    effective = max(sum(app containers), max(init containers)).
    """
    spec = pod_obj.get("spec", {})
    containers = spec.get("containers", []) or []
    init_containers = spec.get("initContainers", []) or []

    req_cpu = sum(parse_cpu_millicores((c.get("resources", {}).get("requests") or {}).get("cpu")) for c in containers)
    req_mem = sum(parse_memory_mib((c.get("resources", {}).get("requests") or {}).get("memory")) for c in containers)
    lim_cpu = sum(parse_cpu_millicores((c.get("resources", {}).get("limits") or {}).get("cpu")) for c in containers)
    lim_mem = sum(parse_memory_mib((c.get("resources", {}).get("limits") or {}).get("memory")) for c in containers)

    for ic in init_containers:
        res = ic.get("resources", {})
        req_cpu = max(req_cpu, parse_cpu_millicores((res.get("requests") or {}).get("cpu")))
        req_mem = max(req_mem, parse_memory_mib((res.get("requests") or {}).get("memory")))
        lim_cpu = max(lim_cpu, parse_cpu_millicores((res.get("limits") or {}).get("cpu")))
        lim_mem = max(lim_mem, parse_memory_mib((res.get("limits") or {}).get("memory")))

    return {
        "requests_cpu_m": round(req_cpu, 2),
        "requests_mem_mib": round(req_mem, 2),
        "limits_cpu_m": round(lim_cpu, 2),
        "limits_mem_mib": round(lim_mem, 2),
    }


def compute_node_allocations(
    nodes: Dict[str, Dict[str, Any]],
    pods: Dict[str, Dict[str, Any]],
    node_metrics: Dict[str, Dict[str, Any]],
    mask_ips: bool = False,
) -> List[Dict[str, Any]]:
    """Computes allocatable, requested, limited, and used CPU/memory per node."""
    # Group non-terminal scheduled pods by nodeName
    pods_by_node: Dict[str, List[Dict[str, Any]]] = {}
    for pod in pods.values():
        phase = pod.get("status", {}).get("phase", "")
        node_name = pod.get("spec", {}).get("nodeName")
        if node_name and phase not in ("Succeeded", "Failed"):
            pods_by_node.setdefault(node_name, []).append(pod)

    result = []
    for node_name in sorted(nodes.keys()):
        node = nodes[node_name]
        meta = node.get("metadata", {})
        status = node.get("status", {})
        allocatable = status.get("allocatable", {})
        capacity = status.get("capacity", {})

        alloc_cpu = parse_cpu_millicores(allocatable.get("cpu"))
        alloc_mem = parse_memory_mib(allocatable.get("memory"))
        cap_cpu = parse_cpu_millicores(capacity.get("cpu"))
        cap_mem = parse_memory_mib(capacity.get("memory"))

        node_pods = pods_by_node.get(node_name, [])
        req_cpu_sum = 0.0
        req_mem_sum = 0.0
        lim_cpu_sum = 0.0
        lim_mem_sum = 0.0
        for p in node_pods:
            r = compute_pod_spec_resources(p)
            req_cpu_sum += r["requests_cpu_m"]
            req_mem_sum += r["requests_mem_mib"]
            lim_cpu_sum += r["limits_cpu_m"]
            lim_mem_sum += r["limits_mem_mib"]

        # Ready status
        ready = False
        for cond in status.get("conditions", []) or []:
            if cond.get("type") == "Ready":
                ready = cond.get("status") == "True"
                break

        # Roles
        labels = meta.get("labels", {}) or {}
        roles = [k.split("/")[-1] for k in labels if k.startswith("node-role.kubernetes.io/")]
        if not roles:
            roles = ["worker"]

        # Internal IP
        internal_ip = None
        for addr in status.get("addresses", []) or []:
            if addr.get("type") == "InternalIP":
                internal_ip = addr.get("address")
                break
        if mask_ips and internal_ip:
            internal_ip = mask_ip(internal_ip)

        nm = node_metrics.get(node_name, {})
        used_cpu = parse_cpu_millicores(nm.get("cpu"))
        used_mem = parse_memory_mib(nm.get("memory"))

        result.append({
            "name": node_name,
            "ready": ready,
            "roles": roles,
            "internal_ip": internal_ip,
            "capacity_cpu_m": cap_cpu,
            "capacity_mem_mib": cap_mem,
            "allocatable_cpu_m": alloc_cpu,
            "allocatable_mem_mib": alloc_mem,
            "requests_cpu_m": round(req_cpu_sum, 2),
            "requests_mem_mib": round(req_mem_sum, 2),
            "limits_cpu_m": round(lim_cpu_sum, 2),
            "limits_mem_mib": round(lim_mem_sum, 2),
            "used_cpu_m": used_cpu,
            "used_mem_mib": used_mem,
            "requests_cpu_pct": round(100.0 * req_cpu_sum / alloc_cpu, 1) if alloc_cpu > 0 else 0.0,
            "requests_mem_pct": round(100.0 * req_mem_sum / alloc_mem, 1) if alloc_mem > 0 else 0.0,
            "used_cpu_pct": round(100.0 * used_cpu / alloc_cpu, 1) if alloc_cpu > 0 else 0.0,
            "used_mem_pct": round(100.0 * used_mem / alloc_mem, 1) if alloc_mem > 0 else 0.0,
            "pod_count": len(node_pods),
            "metrics_timestamp": nm.get("timestamp"),
        })
    return result


_PRIVATE_IPV4_RE = re.compile(r"\b(10\.\d+|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b")


def mask_ips_in_text(text: Optional[str]) -> Optional[str]:
    """Masks RFC1918 IPv4 literals inside image tags and event messages in viewer mode."""
    if text is None:
        return None
    return _PRIVATE_IPV4_RE.sub(r"\1.xxx.xxx", str(text))
