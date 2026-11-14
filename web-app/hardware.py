# web-app/hardware.py
import ast
import re
import subprocess
import threading
from datetime import datetime

from config import ERROR_KEYWORDS, MOVER_SCRIPT
from database import add_log
import config


# Keep repeated power requests from racing the state check and transition.
_power_lock = threading.Lock()


def _update_last_stdout(command: list, stdout: str, stderr: str, return_code: int = 0):
    """Safely update the global variable with the latest command output."""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    header = f"--- Command (at {ts}): {' '.join(command)} (Exit Code: {return_code}) ---"
    output_to_show = f"{header}\nStdout:\n{stdout.strip()}\n\nStderr:\n{stderr.strip()}"

    print(output_to_show)
    print("-" * (len(header) - 4))

    with config.stdout_lock:
        config.global_last_stdout = output_to_show


def _check_output_for_errors(output: str) -> bool:
    """Checks output string for error keywords (case-insensitive)."""
    if not output:
        return False
    output_lower = output.lower()
    for keyword in ERROR_KEYWORDS:
        if keyword in output_lower:
            return True
    return False


def _parse_status_dict_from_stdout(stdout: str) -> dict:
    """Parse the status dict printed by mover-ctrl from captured stdout."""
    if _check_output_for_errors(stdout):
        add_log("[ERROR] Error keyword found in status output.")
        return {}
    match = re.search(r"({.*})", stdout, re.DOTALL | re.MULTILINE)
    if not match:
        add_log("[ERROR] Could not find status dictionary in output.")
        return {}
    try:
        return ast.literal_eval(match.group(1))
    except Exception as e_parse:
        add_log(f"[ERROR] Failed to parse status output: {e_parse}")
        return {}


def _fetch_status_dict_once() -> dict:
    """Run mover-ctrl.py with no args (status), update stdout buffer, return status dict or {}."""
    command = [MOVER_SCRIPT]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=10)
        _update_last_stdout(command, result.stdout, result.stderr, result.returncode)
        return _parse_status_dict_from_stdout(result.stdout)
    except subprocess.TimeoutExpired as e:
        _update_last_stdout(
            command,
            e.stdout if hasattr(e, "stdout") else "",
            e.stderr if hasattr(e, "stderr") else "Script timed out.",
            -1,
        )
        add_log("[ERROR] Failed to get status: Script timed out.")
        return {}
    except subprocess.CalledProcessError as e:
        _update_last_stdout(command, e.stdout, e.stderr, e.returncode)
        stderr_msg = e.stderr.strip() if e.stderr else "N/A"
        log_msg = (
            f"[ERROR] Failed to get status. Script error: {stderr_msg}"
            if stderr_msg
            else "[ERROR] Failed to get status. Script returned non-zero exit code."
        )
        add_log(log_msg)
        return {}
    except Exception as e:
        _update_last_stdout(command, "", str(e), -1)
        add_log(f"[ERROR] An unexpected error occurred while getting status: {e}")
        return {}


def get_current_status() -> dict:
    """Read status without changing the coordinate offset."""
    return _fetch_status_dict_once()


def get_current_position() -> float:
    status = get_current_status()
    return float(status.get("pos-mon", 0.0))


def _run_command_and_check(args: list, timeout: int) -> bool:
    """Runs a command, updates global stdout, checks exit code and output for errors."""
    command = [MOVER_SCRIPT] + args
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=timeout)
        _update_last_stdout(command, result.stdout, result.stderr, result.returncode)

        if _check_output_for_errors(result.stdout) or _check_output_for_errors(result.stderr):
            log_msg = f"[ERROR] Error keyword found in output for command: {' '.join(args)}"
            add_log(log_msg)
            return False
        return True
    except subprocess.TimeoutExpired as e:
        _update_last_stdout(
            command,
            e.stdout if hasattr(e, "stdout") else "",
            e.stderr if hasattr(e, "stderr") else "Script timed out.",
            -1,
        )
        log_msg = f"[ERROR] Command timed out: {' '.join(args)}"
        add_log(log_msg)
        return False
    except subprocess.CalledProcessError as e:
        _update_last_stdout(command, e.stdout, e.stderr, e.returncode)
        stderr_msg = e.stderr.strip() if e.stderr else "N/A"
        log_msg = (
            f"[ERROR] Command failed: {' '.join(args)}. Script error: {stderr_msg}"
            if stderr_msg
            else f"[ERROR] Command failed: {' '.join(args)}. Script returned non-zero."
        )
        add_log(log_msg)
        return False
    except Exception as e:
        _update_last_stdout(command, "", str(e), -1)
        log_msg = f"[ERROR] An unexpected error occurred running command {' '.join(args)}: {e}"
        add_log(log_msg)
        return False


def set_mover_power(status: bool) -> bool:
    # The CLI rewrites offset.txt even for a redundant ON/OFF command.
    # Check actual hardware state; the dropdown defaults to OFF on page load.
    with _power_lock:
        current = _fetch_status_dict_once()
        servo = current.get("servo")
        if servo not in (0, 1):
            add_log("[ERROR] Cannot change power: servo state is unavailable.")
            return False
        if servo == int(status):
            return True
        return _run_command_and_check(["servo", "1" if status else "0"], timeout=5)


def move_stage(distance_mm: float) -> bool:
    return _run_command_and_check(["goto", str(distance_mm)], timeout=300)


def set_speed(speed: int) -> bool:
    return _run_command_and_check(["speed", str(speed)], timeout=5)


def reset_controller() -> bool:
    return _run_command_and_check(["reset"], timeout=10)
