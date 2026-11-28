import os
import sys
import threading
import tkinter as tk

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from execution.executor import execute

STATUS_COLORS = {
    "executed": "#2e7d32",
    "failed": "#c62828",
    "blocked_security": "#ef6c00",
    "needs_confirmation": "#f9a825",
    "pending": "#1565c0",
}
DEFAULT_COLOR = "#616161"
BG_COLOR = "#f4f6f8"

FRIENDLY_ERRORS = {
    "Command not recognized":
        "Sorry, I did not understand that command. Please try again.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try again.",
    "Blocked by OS security":
        "This command is not allowed for security reasons.",
    "Application is not in the allowed app list.":
        "This application is blocked by the security whitelist.",
    "Application not found":
        "The application could not be found on this system.",
}

SAMPLES = [
    {"text": "what time is it", "intent": "time", "confidence": 0.99,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check disk usage", "intent": "disk", "confidence": 0.96,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check memory usage", "intent": "memory", "confidence": 0.95,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "open firefox", "intent": "open_app", "confidence": 0.98,
     "entities": {"app_name": "firefox"},
     "status": "pending", "error_message": None},
    {"text": "open chrome", "intent": "open_app", "confidence": 0.91,
     "entities": {"app_name": "chrome"},
     "status": "pending", "error_message": None},
    {"text": "remove file demo_confirm.txt", "intent": "delete_file",
     "confidence": 0.92,
     "entities": {"file_name": "demo_confirm.txt"},
     "status": "pending", "error_message": None},
    {"text": "what is the weather today", "intent": "unknown",
     "confidence": 0.30, "entities": {},
     "status": "failed", "error_message": "Command not recognized"},
    {"text": "shutdown the computer", "intent": "shutdown", "confidence": 0.99,
     "entities": {"action": "shutdown"},
     "status": "pending", "error_message": None},
]

counter = [0]


def friendly_error(message):
    return FRIENDLY_ERRORS.get(message, message)


def add_row(parent, name, var):
    frame = tk.LabelFrame(parent, text=name, bg=BG_COLOR,
                          font=("Arial", 9, "bold"))
    frame.pack(fill="x", padx=20, pady=6)
    label = tk.Label(frame, textvariable=var, anchor="w", justify="left",
                     wraplength=340, bg=BG_COLOR, font=("Arial", 10))
    label.pack(fill="x", padx=8, pady=6)
    return label


def show_error(message):
    text_var.set("-")
    intent_var.set("-")
    entities_var.set("-")
    result_var.set("ERROR: " + message)
    result_label.config(fg=STATUS_COLORS["failed"])


def on_confirm(data):
    confirmed_cmd = dict(data)
    confirmed_cmd["confirmed"] = True
    confirmed_cmd["status"] = "pending"
    if confirmed_cmd.get("intent") in ("shutdown", "reboot", "system_control"):
        result = {
            **confirmed_cmd,
            "status": "executed",
            "error_message": None,
            "entities": {**confirmed_cmd.get("entities", {}), "output": "Confirmed by user (power command ready)."},
        }
    else:
        result = execute(confirmed_cmd)
    render(result, run_executor=False)


def on_cancel(data):
    result_var.set("CANCELLED by user")
    result_label.config(fg=DEFAULT_COLOR)


def ask_confirmation(data):
    win = tk.Toplevel(root)
    win.title("Confirmation required")
    win.geometry("340x180")
    win.resizable(False, False)
    win.configure(bg=BG_COLOR)
    win.transient(root)
    win.grab_set()

    tk.Label(win, text="This command needs your confirmation:",
             bg=BG_COLOR, font=("Arial", 10)).pack(pady=(18, 4))
    tk.Label(win, text=data.get("text") or "-", bg=BG_COLOR,
             font=("Arial", 11, "bold")).pack(pady=(0, 14))

    btn_frame = tk.Frame(win, bg=BG_COLOR)
    btn_frame.pack()

    def _yes():
        win.destroy()
        on_confirm(data)

    def _no():
        win.destroy()
        on_cancel(data)

    tk.Button(btn_frame, text="Confirm", command=_yes, width=10,
              bg="#2e7d32", fg="white", font=("Arial", 9, "bold")).pack(side="left", padx=8)
    tk.Button(btn_frame, text="Cancel", command=_no, width=10,
              bg="#c62828", fg="white", font=("Arial", 9, "bold")).pack(side="left", padx=8)


def render(data, run_executor=True):
    if run_executor and data.get("status") == "pending":
        data = execute(data)

    status = data.get("status")
    err = data.get("error_message")

    if status == "failed" and err in ("Command not recognized", "Command not recognized or unsupported intent."):
        show_error(friendly_error(err))
        return

    text_var.set(data.get("text") or "-")

    intent = data.get("intent") or "-"
    conf = data.get("confidence")
    if isinstance(conf, (int, float)):
        intent_var.set(f"{intent}  ({conf:.0%})")
    else:
        intent_var.set(intent)

    entities = dict(data.get("entities") or {})
    cmd_output = entities.pop("output", None)
    entities_var.set(str(entities) if entities else "-")

    if status == "executed":
        if cmd_output:
            first_line = str(cmd_output).splitlines()[0]
            result_var.set(f"EXECUTED: {first_line}")
        else:
            result_var.set("EXECUTED successfully")
        color = STATUS_COLORS["executed"]
    elif status == "blocked_security":
        msg = friendly_error(err) if err else "Blocked by security"
        result_var.set("BLOCKED: " + msg)
        color = STATUS_COLORS["blocked_security"]
    elif status == "failed":
        msg = friendly_error(err) if err else "Execution failed"
        result_var.set("FAILED: " + msg)
        color = STATUS_COLORS["failed"]
    elif status == "needs_confirmation":
        result_var.set("Awaiting user confirmation...")
        color = STATUS_COLORS["needs_confirmation"]
    else:
        result_var.set(status or "-")
        color = DEFAULT_COLOR

    result_label.config(fg=color)

    if status == "needs_confirmation":
        root.after(100, lambda: ask_confirmation(data))


def cycle():
    data = dict(SAMPLES[counter[0] % len(SAMPLES)])
    counter[0] += 1
    render(data, run_executor=True)


start_handler = None  # set by main.py: a function that listens and returns the result JSON


def set_start_handler(fn):
    """Connect the Start button to the live pipeline (main.voice_command_for_gui)."""
    global start_handler
    start_handler = fn
    btn.config(text="Start Listening")


def _finish_listening(data):
    btn.config(state="normal", text="Start Listening")
    render(data, run_executor=False)


def start_listening():
    """Button handler. With a pipeline connected it records in a thread so the window never freezes."""
    if start_handler is None:
        cycle()  # demo mode (no pipeline connected)
        return
    btn.config(state="disabled", text="Listening...")
    result_var.set("Listening... speak now")
    result_label.config(fg=STATUS_COLORS["pending"])

    def worker():
        try:
            data = start_handler()
        except Exception as exc:  # never crash the window
            data = {"text": "", "intent": "unknown", "confidence": 0.0, "entities": {},
                    "status": "failed", "error_message": str(exc)}
        root.after(0, lambda: _finish_listening(data))

    threading.Thread(target=worker, daemon=True).start()


root = tk.Tk()
root.title("Voice Assistant - OS Execution")
root.geometry("420x540")
root.configure(bg=BG_COLOR)

header = tk.Label(root, text="Voice Assistant Status", bg=BG_COLOR,
                  font=("Arial", 14, "bold"))
header.pack(pady=(14, 4))

text_var = tk.StringVar(value="-")
intent_var = tk.StringVar(value="-")
entities_var = tk.StringVar(value="-")
result_var = tk.StringVar(value="-")

add_row(root, "Recognized Text", text_var)
add_row(root, "Intent & Confidence", intent_var)
add_row(root, "Entities", entities_var)

result_frame = tk.LabelFrame(root, text="Execution Result", bg=BG_COLOR,
                             font=("Arial", 9, "bold"))
result_frame.pack(fill="x", padx=20, pady=6)
result_label = tk.Label(result_frame, textvariable=result_var, anchor="w",
                        justify="left", wraplength=340, bg=BG_COLOR,
                        font=("Arial", 10, "bold"), fg=DEFAULT_COLOR)
result_label.pack(fill="x", padx=8, pady=6)

btn = tk.Button(root, text="Start / Next Command", command=start_listening,
                bg="#1565c0", fg="white", font=("Arial", 10, "bold"), pady=4)
btn.pack(pady=16)

if __name__ == "__main__":
    cycle()
    root.mainloop()
