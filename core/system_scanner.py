"""

Generate a unified debug report: runtime health + deep pipeline scan; save to project root.

"""



from __future__ import annotations



from pathlib import Path



from core.deep_scan import run_deep_scan

from core.runtime_health import get_pipeline_hint, get_runtime_health

from core.system_control import get_control_state, get_system_state

from core.system_stability import get_stability_mode, get_weighted_stability_pct



REPORT_FILENAME = "mia_scan_report.txt"





def _project_root() -> Path:

    return Path(__file__).resolve().parents[1]





def run_system_scan() -> dict[str, str]:

    health = get_runtime_health()

    system = get_system_state()

    stability = get_weighted_stability_pct()

    stability_mode = get_stability_mode(stability)

    pipeline = get_pipeline_hint() or "OK"



    runtime_errors: list[str] = []

    warnings: list[str] = []



    for fn in health:

        name = str(fn.get("name", ""))

        status = str(fn.get("status", ""))

        err = fn.get("error")

        if status == "ERROR":

            msg = str(err) if err else "Unknown error"

            runtime_errors.append(f"[ERROR] {name} → {msg}")

        elif status == "OFFLINE":

            last = int(fn.get("lastCalled") or 0)

            if last <= 0:

                warnings.append(f"[OFFLINE] {name} → No calls recorded (expected activity for this profile)")

            else:

                warnings.append(f"[OFFLINE] {name} → Stale beyond health window (should be running)")

        elif status == "IDLE":

            warnings.append(f"[IDLE] {name} → Not required in current cycle (normal for this profile)")



    runtime_errors_block = "\n".join(runtime_errors) if runtime_errors else "None"

    warnings_block = "\n".join(warnings) if warnings else "None"



    mode = str(system.get("mode", "SIM"))

    safe = bool(system.get("safeMode", False))

    exec_mode = str(system.get("execution_mode", mode))



    deep_report = run_deep_scan()



    report = f"""You are a senior engineer debugging MIA (AI trading system).



===============================

SYSTEM SCAN REPORT

===============================



Mode: {mode}

Execution mode (persisted): {exec_mode}

Safe mode: {safe}

Stability (weighted): {stability}%

Stability mode: {stability_mode}

Pipeline hint: {pipeline}



-------------------------------

RUNTIME ERRORS:

{runtime_errors_block}



-------------------------------

WARNINGS:

{warnings_block}



-------------------------------

CONTROL STATE (summary):

{ _control_summary() }



===============================

DEEP SCAN (PIPELINE)

===============================



{deep_report}



===============================

TASK

===============================



1. Identify root causes

2. Find broken integrations

3. Suggest exact fixes (file + function)

4. Preserve architecture



Focus on:

- event flow

- decision pipeline

- execution pipeline

- websocket sync

"""



    root = _project_root()

    file_path = root / REPORT_FILENAME

    file_path.write_text(report, encoding="utf-8")



    return {

        "report": report,

        "file_path": str(file_path),

    }





def _control_summary() -> str:

    lines: list[str] = []

    try:

        ctrl = get_control_state()

        for name, row in sorted(ctrl.items()):

            en = row.get("enabled", True)

            locked = row.get("locked", False)

            lines.append(f"  {name}: enabled={en} locked={locked}")

    except Exception as exc:

        lines.append(f"  (unavailable: {exc})")

    return "\n".join(lines) if lines else "  (none)"


