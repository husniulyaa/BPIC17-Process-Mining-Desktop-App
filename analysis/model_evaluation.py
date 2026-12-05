"""Modul Evaluasi Model Process Mining (Tahap 2 - Bagian Sulthon).

Menyediakan pengujian soundness serta perhitungan metrik kualitas model
Petri net (fitness, precision, generalization, simplicity) menggunakan PM4Py
untuk model hasil discovery Alpha Miner dan Inductive Miner.

Peningkatan stabilitas Windows & CPU kelas menengah (Intel i5 Gen 10 / 4 core):
- Pembatasan thread OpenBLAS/OMP/MKL pada worker soundness agar CPU tidak 100%.
- Handshake ``started_event`` memisahkan waktu boot subprocess Windows (``spawn``)
  dari batas waktu komputasi WOFLAN sebenarnya agar model sound tidak salah
  terkena timeout saat cold-import.
- Slicing kolom wajib (3 kolom inti) sebelum TBR/Precision untuk menghemat RAM.
"""

from __future__ import annotations

import gc
import multiprocessing
import os
from typing import Any, Callable

import pandas as pd

DEFAULT_SOUNDNESS_TIMEOUT = 45.0
SUBPROCESS_STARTUP_GRACE = 35.0
_REQUIRED_LOG_COLS = ("case:concept:name", "concept:name", "time:timestamp")


def _soundness_worker(
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    started_event: Any,
    result_queue: Any,
) -> None:
    """Worker terpisah untuk menjalankan WOFLAN soundness agar bisa di-timeout."""
    try:
        # Cegah OpenBLAS/MKL/OMP menyita semua core pada laptop 4-core (i5 Gen 10)
        for env_var in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "NUMEXPR_NUM_THREADS",
        ):
            os.environ.setdefault(env_var, "1")

        from pm4py.algo.analysis.woflan import algorithm as woflan

        # Tandai bahwa proses anak sudah selesai boot & import; hitung timeout dari sini
        started_event.set()

        is_sound, diagnostics = woflan.apply(
            net,
            initial_marking,
            final_marking,
            parameters={
                "return_asap_when_not_sound": True,
                "return_diagnostics": True,
                "print_diagnostics": False,
            },
        )
        result_queue.put(
            {
                "ok": True,
                "is_sound": bool(is_sound),
                "diagnostics": diagnostics if isinstance(diagnostics, dict) else None,
            }
        )
    except Exception as exc:  # noqa: BLE001
        started_event.set()
        result_queue.put({"ok": False, "error": str(exc)})


def _safe_metric(fn: Callable[[], float | dict[str, Any]]) -> dict[str, Any]:
    """Menjalankan perhitungan metrik secara aman dengan fallback 'N/A' jika gagal."""
    try:
        raw = fn()
        if isinstance(raw, dict):
            if "log_fitness" in raw:
                val = float(raw["log_fitness"])
            elif "average_trace_fitness" in raw:
                val = float(raw["average_trace_fitness"])
            else:
                return {
                    "value": "N/A",
                    "reason": f"Format output metrik tidak dikenali: {list(raw.keys())}",
                }
        else:
            val = float(raw)

        if pd.isna(val):
            return {"value": "N/A", "reason": "Hasil perhitungan bernilai NaN."}
        return {"value": round(val, 4), "reason": None}
    except Exception as exc:  # noqa: BLE001
        return {"value": "N/A", "reason": str(exc)}


def _slim_event_log_for_conformance(event_log: pd.DataFrame | Any) -> Any:
    """Ambil hanya 3 kolom inti jika DataFrame memiliki banyak kolom atribut ekstra.

    Menghemat ~70-85% RAM saat Token-Based Replay / ETConformance pada log besar
    (seperti BPIC17 19 kolom atau Sepsis 30+ kolom) tanpa mengubah hasil metrik.
    """
    if isinstance(event_log, pd.DataFrame) and len(event_log.columns) > 3:
        if all(col in event_log.columns for col in _REQUIRED_LOG_COLS):
            return event_log.loc[:, list(_REQUIRED_LOG_COLS)]
    return event_log


def check_model_soundness(
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    timeout: float | None = DEFAULT_SOUNDNESS_TIMEOUT,
) -> dict[str, Any]:
    """Menguji soundness model Petri net menggunakan PM4Py WOFLAN dengan batas waktu.

    Pengujian dijalankan pada proses terpisah ketika ``timeout`` disetel agar
    eksekusi WOFLAN yang macet pada Petri net kompleks dapat dihentikan bersih.
    Batas waktu ``timeout`` diukur setelah subprocess selesai memuat modul WOFLAN
    sehingga laptop Windows dengan boot Python lebih lambat tidak mengalami false timeout.

    Returns:
        Dict berisi ``is_sound`` (bool | None), ``status`` ('Sound' / 'Unsound' / 'N/A'),
        ``reason`` (str | None), dan ``diagnostics`` (dict | None).
    """
    if net is None or initial_marking is None or final_marking is None:
        return {
            "is_sound": None,
            "status": "N/A",
            "reason": "Petri net, initial marking, atau final marking bernilai None.",
            "diagnostics": None,
        }

    if timeout is None:
        try:
            from pm4py.algo.analysis.woflan import algorithm as woflan

            is_sound, diagnostics = woflan.apply(
                net,
                initial_marking,
                final_marking,
                parameters={
                    "return_asap_when_not_sound": True,
                    "return_diagnostics": True,
                    "print_diagnostics": False,
                },
            )
            return {
                "is_sound": bool(is_sound),
                "status": "Sound" if is_sound else "Unsound",
                "reason": (
                    None
                    if is_sound
                    else "Model Petri net tidak memenuhi kriteria soundness (WOFLAN)."
                ),
                "diagnostics": diagnostics if isinstance(diagnostics, dict) else None,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "is_sound": None,
                "status": "N/A",
                "reason": f"Gagal menguji soundness: {exc}",
                "diagnostics": None,
            }

    if timeout <= 0:
        return {
            "is_sound": None,
            "status": "N/A",
            "reason": f"Pengujian soundness melewati batas waktu ({timeout:g} detik).",
            "diagnostics": None,
        }

    ctx = multiprocessing.get_context("spawn")
    started_event = ctx.Event()
    result_queue = ctx.Queue(maxsize=1)
    proc = ctx.Process(
        target=_soundness_worker,
        args=(net, initial_marking, final_marking, started_event, result_queue),
        daemon=True,
    )

    try:
        proc.start()

        # Tahap 1: tunggu proses anak selesai import WOFLAN (grace period boot Windows)
        if not started_event.wait(timeout=SUBPROCESS_STARTUP_GRACE):
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=1.0)
            return {
                "is_sound": None,
                "status": "N/A",
                "reason": (
                    f"Pengujian soundness melewati batas waktu ({timeout:g} detik)."
                ),
                "diagnostics": None,
            }

        # Tahap 2: terapkan batas waktu komputasi WOFLAN secara presisi
        proc.join(timeout=timeout)

        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2.0)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1.0)
            return {
                "is_sound": None,
                "status": "N/A",
                "reason": (
                    f"Pengujian soundness melewati batas waktu ({timeout:g} detik)."
                ),
                "diagnostics": None,
            }

        if result_queue.empty():
            return {
                "is_sound": None,
                "status": "N/A",
                "reason": "Proses pengujian soundness berhenti tanpa mengembalikan hasil.",
                "diagnostics": None,
            }

        payload = result_queue.get_nowait()
        if not payload.get("ok"):
            return {
                "is_sound": None,
                "status": "N/A",
                "reason": f"Gagal menguji soundness: {payload.get('error', 'Unknown error')}",
                "diagnostics": None,
            }

        is_sound = bool(payload["is_sound"])
        return {
            "is_sound": is_sound,
            "status": "Sound" if is_sound else "Unsound",
            "reason": (
                None
                if is_sound
                else "Model Petri net tidak memenuhi kriteria soundness (WOFLAN)."
            ),
            "diagnostics": payload.get("diagnostics"),
        }
    except Exception as exc:  # noqa: BLE001
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=1.0)
        return {
            "is_sound": None,
            "status": "N/A",
            "reason": f"Gagal menguji soundness: {exc}",
            "diagnostics": None,
        }
    finally:
        result_queue.close()
        result_queue.join_thread()


def evaluate_petri_net_model(
    event_log: pd.DataFrame | Any,
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    algorithm_name: str = "",
    soundness_timeout: float | None = DEFAULT_SOUNDNESS_TIMEOUT,
) -> dict[str, Any]:
    """Mengevaluasi model Petri net terhadap event log.

    Menghitung fitness, precision, generalization, dan simplicity terlebih dahulu,
    lalu menguji soundness dengan batas waktu (``soundness_timeout``) agar model
    kompleks tidak menahan metrik lainnya. Jika salah satu metrik gagal atau
    melewati batas waktu, nilainya diisi ``'N/A'`` beserta alasannya.
    """
    import pm4py

    warnings: list[str] = []
    algo_label = algorithm_name.strip() or "Unknown"

    if net is None or initial_marking is None or final_marking is None:
        reason = "Model Petri net, initial marking, atau final marking tidak lengkap (None)."
        return {
            "algorithm": algo_label,
            "soundness": {
                "is_sound": None,
                "status": "N/A",
                "reason": reason,
                "diagnostics": None,
            },
            "metrics": {
                "fitness": {"value": "N/A", "reason": reason},
                "precision": {"value": "N/A", "reason": reason},
                "generalization": {"value": "N/A", "reason": reason},
                "simplicity": {"value": "N/A", "reason": reason},
            },
            "warnings": [reason],
        }

    if event_log is None or (isinstance(event_log, pd.DataFrame) and event_log.empty):
        reason = "Event log kosong atau bernilai None."
        simplicity = _safe_metric(
            lambda: pm4py.simplicity_petri_net(net, initial_marking, final_marking)
        )
        soundness = check_model_soundness(
            net, initial_marking, final_marking, timeout=soundness_timeout
        )
        return {
            "algorithm": algo_label,
            "soundness": soundness,
            "metrics": {
                "fitness": {"value": "N/A", "reason": reason},
                "precision": {"value": "N/A", "reason": reason},
                "generalization": {"value": "N/A", "reason": reason},
                "simplicity": simplicity,
            },
            "warnings": [reason],
        }

    slim_log = _slim_event_log_for_conformance(event_log)

    # Hitung 4 metrik kualitas model terlebih dahulu agar tidak tertahan oleh WOFLAN.
    simplicity = _safe_metric(
        lambda: pm4py.simplicity_petri_net(net, initial_marking, final_marking)
    )
    fitness = _safe_metric(
        lambda: pm4py.fitness_token_based_replay(
            slim_log, net, initial_marking, final_marking
        )
    )
    generalization = _safe_metric(
        lambda: pm4py.generalization_tbr(
            slim_log, net, initial_marking, final_marking
        )
    )
    precision = _safe_metric(
        lambda: pm4py.precision_token_based_replay(
            slim_log, net, initial_marking, final_marking
        )
    )

    metrics = {
        "fitness": fitness,
        "precision": precision,
        "generalization": generalization,
        "simplicity": simplicity,
    }

    for metric_name, metric_res in metrics.items():
        if metric_res["value"] == "N/A" and metric_res["reason"]:
            warnings.append(f"[{algo_label}] {metric_name}: {metric_res['reason']}")

    # Bebaskan objek sementara TBR sebelum spawn proses soundness (hemat RAM 8 GB)
    gc.collect()

    # Pengujian soundness dengan batas waktu agar tidak menggantung >30 menit.
    soundness = check_model_soundness(
        net, initial_marking, final_marking, timeout=soundness_timeout
    )
    if soundness["is_sound"] is False:
        warnings.append(
            f"[{algo_label}] Model bersifat Unsound; beberapa metrik mungkin tidak akurat atau gagal dihitung."
        )
    elif soundness["status"] == "N/A" and soundness["reason"]:
        warnings.append(f"[{algo_label}] soundness: {soundness['reason']}")

    return {
        "algorithm": algo_label,
        "soundness": soundness,
        "metrics": metrics,
        "warnings": warnings,
    }


def compare_models(
    event_log: pd.DataFrame | Any,
    models: list[dict[str, Any]],
    soundness_timeout: float | None = DEFAULT_SOUNDNESS_TIMEOUT,
) -> list[dict[str, Any]]:
    """Mengevaluasi beberapa model (misalnya Alpha Miner dan Inductive Miner) sekaligus.

    Setiap item dalam ``models`` adalah dict dengan key:
    ``algorithm``, ``net``, ``initial_marking``, ``final_marking``.
    """
    results: list[dict[str, Any]] = []
    for item in models:
        results.append(
            evaluate_petri_net_model(
                event_log=event_log,
                net=item.get("net"),
                initial_marking=item.get("initial_marking"),
                final_marking=item.get("final_marking"),
                algorithm_name=str(item.get("algorithm", "")),
                soundness_timeout=soundness_timeout,
            )
        )
    return results
