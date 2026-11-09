import tkinter as tk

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
    "Blocked by OS security":
        "This command is not allowed for security reasons.",
    "Application not found":
        "The application could not be found on this system.",
}

SAMPLES = [
    {"text": "open firefox", "intent": "open_app", "confidence": 0.98,
     "entities": {"app_name": "firefox"},
     "status": "executed", "error_message": None},
    {"text": "open firefox", "intent": "open_app", "confidence": 0.91,
     "entities": {"app_name": "firefox"},
     "status": "failed", "error_message": "Application not found"},
    {"text": "remove file test.txt", "intent": "delete_file",
     "confidence": 0.92,
     "entities": {"file_name": "test.txt", "path": None},
     "status": "blocked_security", "error_message": "Blocked by OS security"},
    {"text": "what is the weather today", "intent": "unknown",
     "confidence": 0.30, "entities": {},
     "status": "failed", "error_message": "Command not recognized"},
    {"text": "shutdown", "intent": "system_control", "confidence": 0.99,
     "entities": {"action": "shutdown"},
     "status": "needs_confirmation", "error_message": None},
]

counter = [0]


def friendly_error(message):
    return FRIENDLY_ERRORS.get(message, message)


def add_row(name, var):
    frame = tk.LabelFrame(root, text=name, bg=BG_COLOR,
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
    result_var.set("CONFIRMED: waiting for execution")
    result_label.config(fg=STATUS_COLORS["pending"])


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
             font=("Arial", 12, "bold")).pack(pady=4)

    buttons = tk.Frame(win, bg=BG_COLOR)
    buttons.pack(pady=18)

    def confirm():
        win.destroy()
        on_confirm(data)

    def cancel():
        win.destroy()
        on_cancel(data)

    tk.Button(buttons, text="Confirm", width=12, bg="#2e7d32", fg="white",
              command=confirm).pack(side="left", padx=8)
    tk.Button(buttons, text="Cancel", width=12, bg="#c62828", fg="white",
              command=cancel).pack(side="left", padx=8)


def show_result(data):
    if not isinstance(data, dict):
        show_error("Invalid response from the system")
        return

    text_var.set(data.get("text") or "-")

    intent = data.get("intent") or "-"
    confidence = data.get("confidence")
    if isinstance(confidence, (int, float)):
        intent += f" ({int(confidence * 100)}%)"
    intent_var.set(intent)

    entities = data.get("entities")
    if entities:
        entities_var.set(str(entities))
    else:
        entities_var.set("-")

    status = data.get("status")
    error_msg = data.get("error_message")

    if status == "executed":
        result_var.set("Executed successfully")
        result_label.config(fg=STATUS_COLORS["executed"])
    elif status == "failed":
        friendly = friendly_error(error_msg) if error_msg else "Unknown error"
        result_var.set("Failed: " + friendly)
        result_label.config(fg=STATUS_COLORS["failed"])
    elif status == "blocked_security":
        friendly = friendly_error(error_msg) if error_msg else "Blocked"
        result_var.set("Blocked: " + friendly)
        result_label.config(fg=STATUS_COLORS["blocked_security"])
    elif status == "needs_confirmation":
        result_var.set("Needs confirmation...")
        result_label.config(fg=STATUS_COLORS["needs_confirmation"])
        ask_confirmation(data)
    else:
        result_var.set(status or "-")
        result_label.config(fg=DEFAULT_COLOR)


def on_start():
    data = SAMPLES[counter[0] % len(SAMPLES)]
    counter[0] += 1
    show_result(data)


root = tk.Tk()
root.title("Voice Linux Assistant")
root.geometry("420x560")
root.resizable(False, False)
root.configure(bg=BG_COLOR)

tk.Label(root, text="Voice Linux Assistant", bg=BG_COLOR,
         font=("Arial", 16, "bold")).pack(pady=12)

start_btn = tk.Button(root, text="Start", width=20, bg="#1565c0",
                      fg="white", font=("Arial", 11, "bold"),
                      command=on_start)
start_btn.pack(pady=10)

text_var = tk.StringVar(value="-")
intent_var = tk.StringVar(value="-")
entities_var = tk.StringVar(value="-")
result_var = tk.StringVar(value="-")

add_row("Text", text_var)
add_row("Intent", intent_var)
add_row("Entities", entities_var)
result_label = add_row("Result", result_var)
result_label.config(font=("Arial", 11, "bold"))

root.mainloop()
