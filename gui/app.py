import tkinter as tk

STATUS_COLORS = {
    "executed": "#2e7d32",
    "failed": "#c62828",
    "blocked_security": "#ef6c00",
    "needs_confirmation": "#f9a825",
    "pending": "#1565c0",
}
DEFAULT_COLOR = "#616161"

SAMPLES = [
    {"text": "open firefox", "intent": "open_app",
     "entities": {"app_name": "firefox"},
     "status": "executed", "error_message": None},
    {"text": "open firefox", "intent": "open_app",
     "entities": {"app_name": "firefox"},
     "status": "failed", "error_message": "Application not found"},
    {"text": "remove file test.txt", "intent": "delete_file",
     "entities": {"file_name": "test.txt", "path": None},
     "status": "blocked_security", "error_message": "Blocked by OS security"},
    {"text": "what is the weather today", "intent": "unknown",
     "entities": {},
     "status": "failed", "error_message": "Command not recognized"},
    {"text": "shutdown", "intent": "system_control",
     "entities": {"action": "shutdown"},
     "status": "needs_confirmation", "error_message": None},
]

counter = [0]


def add_row(root, name, var):
    frame = tk.LabelFrame(root, text=name)
    frame.pack(fill="x", padx=20, pady=6)
    label = tk.Label(frame, textvariable=var, anchor="w",
                     justify="left", wraplength=340)
    label.pack(fill="x", padx=8, pady=6)
    return label


def show_result(data):
    text_var.set(data.get("text") or "-")
    intent_var.set(data.get("intent") or "-")

    entities = data.get("entities") or {}
    pairs = [f"{k}={v}" for k, v in entities.items() if v is not None]
    entities_var.set(", ".join(pairs) or "-")

    status = data.get("status") or "pending"
    message = status.upper()
    if data.get("error_message"):
        message += ": " + data["error_message"]
    result_var.set(message)
    result_label.config(fg=STATUS_COLORS.get(status, DEFAULT_COLOR))


def on_start():
    # Demo data until the pipeline is connected
    data = SAMPLES[counter[0] % len(SAMPLES)]
    counter[0] += 1
    show_result(data)


root = tk.Tk()
root.title("Voice Linux Assistant")
root.geometry("420x520")

tk.Label(root, text="Voice Linux Assistant",
         font=("Arial", 16, "bold")).pack(pady=10)

start_btn = tk.Button(root, text="Start", width=20, command=on_start)
start_btn.pack(pady=10)

text_var = tk.StringVar(value="-")
intent_var = tk.StringVar(value="-")
entities_var = tk.StringVar(value="-")
result_var = tk.StringVar(value="-")

add_row(root, "Text", text_var)
add_row(root, "Intent", intent_var)
add_row(root, "Entities", entities_var)
result_label = add_row(root, "Result", result_var)
result_label.config(font=("Arial", 11, "bold"))

root.mainloop()
