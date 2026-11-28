"""Build the dataset and train / evaluate the intent classifier (AI team).

Run from the repo root:
    python ai/train_intent.py --build     # regenerate ai/dataset/commands.csv from the templates below
    python ai/train_intent.py             # cross-validation + accuracy on the held-out sentences
The classifier (ai/intent_classifier.py) trains itself from commands.csv the first time it is used,
so there is no model file to commit. Add real Whisper outputs to commands.csv to improve it.
"""
import csv
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

DATASET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset", "commands.csv")

APPS = ["firefox", "gedit", "terminal", "nautilus", "calculator", "vlc", "chrome", "spotify",
        "the text editor", "the file manager", "the video player", "the web browser", "the calculator",
        "the terminal", "fire fox"]
FOLDERS = ["documents", "downloads", "desktop", "pictures", "music", "videos", "home", "demo", "projects", "work", "test"]
FILES = ["notes.txt", "report.txt", "demo.txt", "todo.md", "data.csv", "a.txt", "summary.pdf", "test1.txt", "demo_note.txt"]
VERBS_OPEN = ["open", "launch", "start", "run", "please open", "can you open", "could you open", "open up"]

TEMPLATES = {
    "open_app": [v + " {app}" for v in VERBS_OPEN] + ["i want to use {app}", "i need {app}", "bring up {app}", "start {app} for me"],
    "close_app": ["close {app}", "quit {app}", "exit {app}", "stop {app}", "please close {app}", "shut {app}",
                  "kill {app}", "close the {app} window", "terminate {app}"],
    "open_folder": ["open the {folder} folder", "open folder {folder}", "open {folder}", "go to {folder}",
                    "show me the {folder} folder", "please open the {folder} directory", "browse {folder}",
                    "access {folder}", "take me to {folder}", "open my {folder}"],
    "create_folder": ["create a folder named {folder}", "make a new folder called {folder}", "create folder {folder}",
                      "new folder {folder}", "make a directory named {folder}", "create a directory called {folder}",
                      "please create a folder named {folder}", "add a folder called {folder}"],
    "create_file": ["create a file named {file}", "make a new file called {file}", "create file {file}",
                    "new file {file}", "please create a file called {file}", "make a file named {file}",
                    "add a file called {file}", "touch {file}", "create an empty file {file}"],
    "open_file": ["open file {file}", "open the file {file}", "open {file}", "show me the file {file}",
                  "please open {file}", "read the file {file}", "display {file}"],
    "delete_file": ["delete file {file}", "remove the file {file}", "delete {file}", "erase {file}",
                    "please delete the file {file}", "get rid of {file}", "remove {file}", "trash the file {file}"],
    "copy_file": ["copy file {file} to {folder}", "copy {file} to the {folder} folder", "duplicate {file} into {folder}",
                  "make a copy of {file} in {folder}", "copy {file} into {folder}"],
    "move_file": ["move file {file} to {folder}", "move {file} to the {folder} folder", "relocate {file} to {folder}",
                  "move {file} into {folder}", "put {file} in {folder}", "transfer {file} to {folder}"],
    "list_files": ["list files", "list the files in {folder}", "show files in {folder}", "what files are in {folder}",
                   "show me the files", "list files in the {folder} folder", "display the files", "ls",
                   "what is inside {folder}", "show everything in {folder}", "list all files"],
    "current_dir": ["where am i", "current directory", "what is the current directory", "show current folder",
                    "print working directory", "which folder am i in", "what directory is this", "current dir",
                    "show my location", "pwd", "tell me the current path"],
    "show_time": ["what time is it", "tell me the time", "what is the time", "current time", "show the time",
                  "what is the date", "what is today's date", "what day is it", "time please", "date and time",
                  "what is the time now", "show me the date"],
    "disk_usage": ["check disk space", "how much disk space is left", "disk usage", "show disk space",
                   "how much storage is free", "check the disk", "storage space", "free disk space",
                   "how full is the disk", "show storage usage"],
    "memory_usage": ["check memory usage", "how much memory is free", "memory usage", "show ram usage",
                     "check ram", "how much ram do i have", "show memory", "free memory", "ram status",
                     "how much memory is used"],
    "screenshot": ["take a screenshot", "capture the screen", "screenshot", "take a screen shot",
                   "grab the screen", "snap the screen", "save a screenshot", "take picture of the screen",
                   "screen capture", "capture my screen"],
    "volume_up": ["volume up", "turn the volume up", "increase the volume", "make it louder", "louder",
                  "raise the volume", "turn it up", "more volume", "increase sound", "volume higher"],
    "volume_down": ["volume down", "turn the volume down", "decrease the volume", "make it quieter", "lower the volume",
                    "turn it down", "less volume", "reduce the sound", "volume lower", "quieter please"],
    "adjust_volume": ["set volume to {n}", "set the volume to {n} percent", "volume to {n}", "change the volume to {n}",
                      "make the volume {n}", "volume {n} percent", "put the volume at {n}", "mute the volume",
                      "mute", "unmute the volume", "unmute", "mute the sound", "mute the speakers", "turn the sound off"],
    "lock_screen": ["lock the screen", "lock screen", "lock the computer", "lock my pc", "lock this computer",
                    "secure the screen", "lock the session", "lock it", "please lock the screen"],
    "shutdown": ["shut down the computer", "shutdown", "turn off the computer", "power off", "shut down",
                 "turn off the pc", "shutdown the system", "switch off the computer", "power down the computer",
                 "please shut down"],
    "reboot": ["restart the computer", "reboot", "restart", "reboot the system", "restart the pc",
               "reboot the computer", "please restart", "restart the system", "reboot now", "restart my computer"],
}

UNKNOWN = [
    "what is the weather today", "tell me a joke", "play some music", "hello", "hello how are you", "thank you",
    "who are you", "what is your name", "sing a song", "i am hungry", "good morning", "good night", "what is two plus two",
    "tell me a story", "how tall is mount everest", "call my friend", "send a message", "set an alarm",
    "remind me tomorrow", "search the internet", "play a video", "turn on the lights", "what is the capital of france",
    "blah blah", "uh", "um okay", "you", "thanks for watching", "yes", "no", "maybe later", "banana", "the quick brown fox",
    "open sesame", "i do not know", "can you hear me", "stop talking", "repeat that", "what can you do", "help me",
    "order a pizza", "navigate home", "translate this", "write an email", "read my emails", "who won the match",
    "random words together", "asdf qwer", "play spotify", "open the pod bay doors", "run a marathon", "start a business",
    "close the door", "turn the page", "what is a computer", "how old are you", "do my homework", "buy a laptop",
]

# 150 sentences written separately, with different wording, used ONLY for evaluation.
HELD_OUT = [
    ("launch firefox right now", "open_app"), ("could you start the calculator", "open_app"), ("run vlc", "open_app"),
    ("open the terminal please", "open_app"), ("open chrome", "open_app"), ("i need the text editor", "open_app"),
    ("close firefox", "close_app"), ("please quit vlc", "close_app"), ("exit the calculator", "close_app"),
    ("shut the terminal window", "close_app"), ("stop gedit", "close_app"),
    ("open the documents folder", "open_folder"), ("go to downloads", "open_folder"), ("open my pictures folder", "open_folder"),
    ("show me the music folder", "open_folder"), ("open folder projects", "open_folder"),
    ("create a folder named reports", "create_folder"), ("make a new folder called photos", "create_folder"),
    ("new folder backup", "create_folder"), ("create directory archive", "create_folder"),
    ("create a file named todo.txt", "create_file"), ("make a new file called draft", "create_file"),
    ("create file ideas.md", "create_file"), ("new file budget.csv", "create_file"),
    ("open file notes.txt", "open_file"), ("please open report.txt", "open_file"), ("show me the file data.csv", "open_file"),
    ("delete file old.txt", "delete_file"), ("remove the file demo_note.txt", "delete_file"), ("erase test1.txt", "delete_file"),
    ("please delete the file draft.txt", "delete_file"),
    ("copy file a.txt to documents", "copy_file"), ("make a copy of report.txt in downloads", "copy_file"),
    ("duplicate notes.txt into desktop", "copy_file"),
    ("move file a.txt to downloads", "move_file"), ("move report.txt to the documents folder", "move_file"),
    ("relocate notes.txt to desktop", "move_file"),
    ("list files in downloads", "list_files"), ("show me the files in documents", "list_files"), ("what files are here", "list_files"),
    ("list all the files", "list_files"),
    ("tell me where i am", "current_dir"), ("what is the current directory", "current_dir"), ("what directory am i in", "current_dir"),
    ("print the working directory", "current_dir"),
    ("what time is it", "show_time"), ("tell me the current time", "show_time"), ("what is today's date", "show_time"),
    ("what day is it today", "show_time"),
    ("how much disk space is left", "disk_usage"), ("check the disk usage", "disk_usage"), ("how much storage do i have left", "disk_usage"),
    ("check memory usage", "memory_usage"), ("how much ram is free", "memory_usage"), ("show me the memory", "memory_usage"),
    ("take a screenshot", "screenshot"), ("capture my screen", "screenshot"), ("grab a screenshot please", "screenshot"),
    ("volume up", "volume_up"), ("make the sound louder", "volume_up"), ("increase the volume", "volume_up"),
    ("turn the volume down", "volume_down"), ("lower the sound", "volume_down"), ("make it quieter", "volume_down"),
    ("set volume to 50", "adjust_volume"), ("set the volume to thirty percent", "adjust_volume"), ("mute the volume", "adjust_volume"),
    ("unmute the sound", "adjust_volume"), ("volume to 80", "adjust_volume"),
    ("lock the screen", "lock_screen"), ("lock my computer", "lock_screen"), ("please lock the session", "lock_screen"),
    ("shut down the computer", "shutdown"), ("turn off the pc", "shutdown"), ("power off the machine", "shutdown"),
    ("restart the computer", "reboot"), ("reboot the system", "reboot"), ("please restart my pc", "reboot"),
    ("what is the weather today", "unknown"), ("tell me a joke", "unknown"), ("play music on spotify", "unknown"),
    ("hello there", "unknown"), ("what is the meaning of life", "unknown"), ("blah", "unknown"), ("you", "unknown"),
    ("call my mother", "unknown"), ("turn on the lights", "unknown"), ("order food", "unknown"),
]


def build_rows(seed: int = 7):
    rnd = random.Random(seed)
    held = {t for t, _ in HELD_OUT}
    rows = set()
    for intent, templates in TEMPLATES.items():
        for template in templates:
            for _ in range(7 if "{" in template else 1):
                s = template.format(app=rnd.choice(APPS), folder=rnd.choice(FOLDERS), file=rnd.choice(FILES), n=rnd.choice([10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 90, 100]))
                if s not in held:
                    rows.add((s, intent))
    for s in UNKNOWN:
        if s not in held:
            rows.add((s, "unknown"))
    return sorted(rows)


def write_dataset(path: str = DATASET):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rows = build_rows()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "intent"])
        w.writerows(rows)
    return len(rows)


def main():
    if "--build" in sys.argv:
        print(f"Wrote {write_dataset()} rows to {DATASET}")
        return
    from ai.intent_classifier import evaluate

    report = evaluate()
    print(f"Training rows        : {report['rows']}")
    print(f"Cross-validation acc : {report['cv_accuracy']:.1%}  (5-fold, on the training data)")
    print(f"Held-out acc         : {report['held_out_accuracy']:.1%}  ({report['held_out_total']} new sentences)")
    for text, expected, got in report["held_out_mistakes"]:
        print(f"  mistake: {text!r} expected {expected} got {got}")


if __name__ == "__main__":
    main()
