import json
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .app import Studio


def configure_library(root, base, preference):
    root.withdraw()
    window = tk.Toplevel(root)
    window.title("ColorBook Studio setup")
    window.geometry("620x240")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=24)
    frame.pack(fill="both", expand=True)
    value = tk.StringVar(window, value=str(base / "Library"))
    ttk.Label(frame, text="Choose your project library", font=("Segoe UI Semibold", 17)).pack(anchor="w")
    ttk.Label(frame, text="ColorBook Studio keeps your projects and illustrations in this folder.").pack(anchor="w", pady=8)
    field = ttk.Frame(frame)
    field.pack(fill="x", pady=6)
    ttk.Entry(field, textvariable=value).pack(side="left", fill="x", expand=True)
    def choose():
        folder = filedialog.askdirectory(parent=window)
        if folder:
            value.set(folder)
    ttk.Button(field, text="Browse", command=choose).pack(side="left", padx=(8,0))
    selected = []
    def finish():
        path = Path(value.get()).expanduser()
        if not path.is_absolute():
            messagebox.showerror("Project library", "Choose an absolute folder path.", parent=window)
            return
        try:
            path.mkdir(parents=True, exist_ok=True)
            preference.parent.mkdir(parents=True, exist_ok=True)
            temporary = preference.with_suffix(".tmp")
            temporary.write_text(json.dumps({"library": str(path)}), encoding="utf-8")
            temporary.replace(preference)
        except OSError as error:
            messagebox.showerror("Project library", str(error), parent=window)
            return
        selected.append(path)
        window.destroy()
    ttk.Button(frame, text="Open Studio", command=finish).pack(anchor="e", pady=10)
    root.wait_window(window)
    return selected[0] if selected else None


def main():
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ColorBook Studio"
    preference = base / "location.json"
    root = tk.Tk()
    override = os.environ.get("COLORBOOK_LIBRARY")
    if override:
        library = Path(override)
    elif (base / "library.sqlite").exists():
        library = base
    elif preference.is_file():
        library = Path(json.loads(preference.read_text(encoding="utf-8"))["library"])
    else:
        library = configure_library(root, base, preference)
        if library is None:
            root.destroy()
            return
        root.deiconify()
    Studio(root, library)
    root.mainloop()


if __name__ == "__main__":
    main()
