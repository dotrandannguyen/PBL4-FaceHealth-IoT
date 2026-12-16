from __future__ import annotations
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

def _memory_bytes():
    if sys.platform == "win32":
        import ctypes
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        value = MEMORYSTATUSEX()
        value.dwLength = ctypes.sizeof(value)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(value)):
            return {"total_bytes": int(value.ullTotalPhys), "available_bytes": int(value.ullAvailPhys)}
        return {"total_bytes": None, "available_bytes": None}
    if sys.platform.startswith("linux"):
        values = {}
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                key, raw = line.split(":", 1)
                if key in {"MemTotal", "MemAvailable"}:
                    values[key] = int(raw.strip().split()[0]) * 1024
            return {"total_bytes": values.get("MemTotal"), "available_bytes": values.get("MemAvailable")}
        except (OSError, ValueError, IndexError):
            pass
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        return {"total_bytes": int(os.sysconf("SC_PHYS_PAGES") * page_size),
                "available_bytes": int(os.sysconf("SC_AVPHYS_PAGES") * page_size)}
    except (ValueError, OSError, AttributeError):
        return {"total_bytes": None, "available_bytes": None}

def _cpu_model():
    if sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            with key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            return None
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.lower().startswith(("model name", "hardware")):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return None

def _nvidia_smi():
    executable = shutil.which("nvidia-smi")
    if not executable:
        return {"path": None, "devices": [], "status": "not_found_in_path"}
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.total,memory.free",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True)
        devices = []
        for line in result.stdout.splitlines():
            fields = [part.strip() for part in line.split(",")]
            if len(fields) == 3:
                devices.append({"name": fields[0],
                                "memory_total_mib": int(fields[1]),
                                "memory_free_mib": int(fields[2])})
        return {"path": executable, "devices": devices, "status": "queried"}
    except Exception as exc:
        return {"path": executable, "devices": [],
                "status": f"query_failed:{type(exc).__name__}"}

def environment_report(project_root: str | Path | None = None) -> dict:
    root = Path(project_root or Path(__file__).resolve().parents[2]).resolve()
    packages = {}
    for name in ("torch", "onnx", "onnxruntime", "insightface", "opencv-python",
                 "numpy", "Pillow", "PyYAML", "matplotlib", "pytest"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    try:
        import torch
        cuda = {
            "available": bool(torch.cuda.is_available()),
            "version": torch.version.cuda,
            "device_count": torch.cuda.device_count(),
            "devices": [
                {"name": torch.cuda.get_device_name(index),
                 "memory_bytes": int(torch.cuda.get_device_properties(index).total_memory)}
                for index in range(torch.cuda.device_count())
            ],
        }
    except ImportError:
        cuda = {"available": False, "version": None, "device_count": 0, "devices": []}
    try:
        disk_free = int(shutil.disk_usage(root).free)
    except OSError:
        disk_free = None
    return {
        "python": platform.python_version(), "executable": sys.executable,
        "platform": platform.platform(), "packages": packages, "cuda": cuda,
        "hardware": {
            "logical_cpu_count": os.cpu_count(),
            "cpu_model": _cpu_model(),
            "ram": _memory_bytes(),
            "project_disk_free_bytes": disk_free,
            "nvidia_smi": _nvidia_smi(),
            "physical_gpu_inventory_note": (
                "CUDA devices are listed above; nvidia-smi is an independent NVIDIA inventory check. "
                "If neither can report a device, physical GPU model is unverified."
            ),
        },
    }
