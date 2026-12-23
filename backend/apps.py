"""The only programs Seiryn may open, and programs the AI may never act in."""

# name: (command to start it, program name of its window)
APPS = {
    "notepad": ("notepad.exe", "notepad.exe"),
    "calculator": ("calc.exe", "calculatorapp.exe"),
    "paint": ("mspaint.exe", "mspaint.exe"),
}

# The AI agent may not click, type or scroll in these: text there can run commands.
BLOCKED = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe",
    "openconsole.exe", "conhost.exe", "regedit.exe",
}


def identify(process, title):
    """Some Windows apps share one host program; tell Calculator apart."""
    if process == "applicationframehost.exe":
        # English Windows. Other hosted apps (Settings etc.) keep their own name.
        return "calculatorapp.exe" if title == "Calculator" else f"hosted:{title.lower()}"
    return process
