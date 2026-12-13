"""Write benchmark metadata with JSON escaping on Linux and WSL."""

import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def host_name(kernel: str) -> str:
    kernel = kernel.lower()
    if "wsl2" in kernel or "microsoft-standard" in kernel:
        return "WSL2"
    return "WSL" if "microsoft" in kernel else "Linux"


def command(*args: str) -> str:
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL,
                                       env=dict(os.environ, LC_ALL="C")).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def metadata(commit: str, dirty: bool, config: dict | None) -> dict:
    cpu = {key: value.strip() for line in command("lscpu").splitlines()
           for key, sep, value in [line.partition(":")] if sep}
    memory = {line.split(":")[0]: int(line.split()[1]) * 1024
              for line in Path("/proc/meminfo").read_text().splitlines()
              if line.startswith(("MemTotal:", "MemAvailable:"))}
    kernel = platform.release()
    result = {
        "schema": "hplf-benchmark-environment-v1" if config is None else
                  "hplf-benchmark-environment-v2",
        "commit": commit, "dirty": dirty, "environment": host_name(kernel),
        "kernel": kernel, "architecture": platform.machine(),
        "logical_cpus": os.cpu_count(), "page_size": os.sysconf("SC_PAGE_SIZE"),
        "memory_bytes": memory["MemTotal"], "cpu_model": cpu.get("Model name"),
        "compiler": "gcc-" + command("gcc", "-dumpfullversion"),
        "build_type": "Release",
    }
    if config is None:
        result["virtualized"] = host_name(kernel).startswith("WSL")
        return result

    cache = Path(__file__).resolve().parents[1] / "build/release/CMakeCache.txt"
    flags = next((line.partition("=")[2] for line in cache.read_text().splitlines()
                  if line.startswith("CMAKE_C_FLAGS_RELEASE:STRING=")), None)
    governor = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    try:
        policy = governor.read_text().strip()
    except OSError:
        policy = "unavailable"
    cores = int(cpu.get("Core(s) per socket", 0)) * int(cpu.get("Socket(s)", 0))
    result.update({
        "physical_cores": cores or None,
        "threads_per_core": int(cpu.get("Thread(s) per core", 0)) or None,
        "numa_nodes": int(cpu.get("NUMA node(s)", 0)) or None,
        "available_bytes": memory.get("MemAvailable"),
        "c_flags_release": flags,
        "jemalloc_package": command("dpkg-query", "-W", "-f=${Version}", "libjemalloc2"),
        "glibc_tunables": config["GLIBC_TUNABLES"] or "default",
        "malloc_conf": config["MALLOC_CONF"] or "default",
        "hplf_tunables": "compile-time defaults",
        "affinity": sorted(os.sched_getaffinity(0)), "governor": policy,
        "load_average_start": os.getloadavg(),
    })
    for key in ("repetitions", "warmup_seconds", "measured_seconds",
                "live_slots", "burst_slots", "sample_every"):
        result[key] = config[key]
    return result


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    path = directory / "run-config.json"
    config = json.loads(path.read_text()) if path.exists() else None
    data = metadata(sys.argv[2], sys.argv[3] == "true", config)
    (directory / "environment.json").write_text(json.dumps(data) + "\n", encoding="utf-8")
    print(data["environment"])
