import tkinter as tk


def add_row(root, name, var):
    frame = tk.LabelFrame(root, text=name)
    frame.pack(fill="x", padx=20, pady=8)
    tk.Label(frame, textvariable=var, anchor="w").pack(fill="x", padx=8, pady=8)


def on_start():
    text_var.set("open firefox")
    intent_var.set("open_app")
    result_var.set("success")


root = tk.Tk()
root.title("Voice Linux Assistant")
root.geometry("420x420")

tk.Label(root, text="Voice Linux Assistant",
         font=("Arial", 16, "bold")).pack(pady=10)

start_btn = tk.Button(root, text="Start", width=20, command=on_start)
start_btn.pack(pady=10)

text_var = tk.StringVar(value="-")
intent_var = tk.StringVar(value="-")
result_var = tk.StringVar(value="-")

add_row(root, "Text", text_var)
add_row(root, "Intent", intent_var)
add_row(root, "Result", result_var)

root.mainloop()
