"""Modul Evaluasi Model Process Mining (Tahap 2 - Bagian Sulthon).

Menyediakan pengujian soundness serta perhitungan metrik kualitas model
Petri net (fitness, precision, generalization, simplicity) menggunakan PM4Py
untuk model hasil discovery Alpha Miner dan Inductive Miner.
"""

from __future__ import annotations

import multiprocessing
from typing import Any, Callable

import pandas as pd
import pm4py

DEFAULT_SOUNDNESS_TIMEOUT = 15.0


def _soundness_worker(
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    result_queue: Any,
) -> None:
    """Worker terpisah untuk menjalankan pm4py.check_soundness agar bisa di-timeout."""
    try:
        is_sound, diagnostics = pm4py.check_soundness(
            net, initial_marking, final_marking
        )
        result_queue.put(
            {
                "ok": True,
                "is_sound": bool(is_sound),
                "diagnostics": diagnostics if isinstance(diagnostics, dict) else None,
            }
        )
    except Exception as exc:  # noqa: BLE001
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


def check_model_soundness(
    net: Any,
    initial_marking: Any,
    final_marking: Any,
    timeout: float | None = DEFAULT_SOUNDNESS_TIMEOUT,
) -> dict[str, Any]:
    """Menguji soundness model Petri net menggunakan PM4Py dengan batas waktu.

    Pengujian dijalankan pada proses terpisah ketika ``timeout`` disetel agar
    eksekusi WOFLAN yang macet pada Petri net kompleks dapat dihentikan bersih.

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
            is_sound, diagnostics = pm4py.check_soundness(
                net, initial_marking, final_marking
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
    result_queue = ctx.Queue(maxsize=1)
    proc = ctx.Process(
        target=_soundness_worker,
        args=(net, initial_marking, final_marking, result_queue),
        daemon=True,
    )

    try:
        proc.start()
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

    # Hitung 4 metrik kualitas model terlebih dahulu agar tidak tertahan oleh WOFLAN.
    simplicity = _safe_metric(
        lambda: pm4py.simplicity_petri_net(net, initial_marking, final_marking)
    )
    fitness = _safe_metric(
        lambda: pm4py.fitness_token_based_replay(
            event_log, net, initial_marking, final_marking
        )
    )
    generalization = _safe_metric(
        lambda: pm4py.generalization_tbr(
            event_log, net, initial_marking, final_marking
        )
    )
    precision = _safe_metric(
        lambda: pm4py.precision_token_based_replay(
            event_log, net, initial_marking, final_marking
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
