"""Allowlisted command builders. No user-provided shell strings are accepted."""

ALLOWED_APPS = {
    "firefox": ["firefox"],
    "gedit": ["gedit"],
    "gnome-terminal": ["gnome-terminal"],
    "nautilus": ["nautilus"],
    "gnome-calculator": ["gnome-calculator"],
    "vlc": ["vlc"],
}

SYSTEM_COMMANDS = {
    "lock": ["loginctl", "lock-session"],
    "shutdown": ["systemctl", "poweroff"],
    "reboot": ["systemctl", "reboot"],
}

STATUS_COMMANDS = {
    "disk": ["df", "-h"],
    "ram": ["free", "-h"],
    "general": ["uptime"],
}
