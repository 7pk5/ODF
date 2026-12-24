"""
ODF First-Run Wizard
Multi-step wizard: Welcome → Terms → Data Location → Preferences → Initial Index → Done
"""

import os
import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from tkinter import filedialog, messagebox
from typing import Optional, Callable
from pathlib import Path

from utils.config import config
from utils.paths import paths


class WizardDialog(ttk.Toplevel):
    STEPS = [
        ("welcome", "Welcome"),
        ("terms", "Terms & Privacy"),
        ("data", "Data Location"),
        ("prefs", "Preferences"),
        ("index", "Initial Index"),
        ("done", "Ready"),
    ]

    def __init__(self, parent, on_complete: Optional[Callable] = None):
        # If no parent, create our own root
        if parent is None:
            import tkinter as tk
            parent = tk.Tk()
            parent.withdraw()
            self._own_root = True
        else:
            self._own_root = False

        super().__init__(parent)
        self.on_complete = on_complete
        self.current_step = 0

        self.title("Welcome to ODF")
        self.geometry("640x520")
        self.resizable(False, False)
        if parent.winfo_viewable():
            self.transient(parent)
        self.grab_set()

        # Force window to be visible and on top
        self.attributes('-topmost', True)

        # Center on screen
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - 640) // 2
        y = (sh - 520) // 2
        self.geometry(f"+{x}+{y}")

        # Force window to front and visible
        self.deiconify()
        self.lift()
        self.focus_force()
        self.after(100, lambda: self.attributes('-topmost', False))

        self.step_frames = {}
        self._build_ui()
        self._show_step(0)

    def _build_ui(self):
        # Header (fixed height)
        header = ttk.Frame(self, padding=(20, 20, 20, 10))
        header.pack(fill=X, side=TOP)

        self.step_label = ttk.Label(header, text="Step 1 of 6", font=("", 10), foreground="gray")
        self.step_label.pack(anchor=W)

        self.title_label = ttk.Label(header, text="Welcome to ODF", font=("", 18, "bold"))
        self.title_label.pack(anchor=W, pady=(5, 0))

        self.desc_label = ttk.Label(header, text="", font=("", 10), foreground="gray", wraplength=580)
        self.desc_label.pack(anchor=W, pady=(5, 0))

        # Navigation buttons (pack FIRST at bottom)
        btn_frame = ttk.Frame(self, padding=20)
        btn_frame.pack(fill=X, side=BOTTOM)

        self.back_btn = ttk.Button(btn_frame, text="← Back", command=self._go_back)
        self.back_btn.pack(side=LEFT)

        self.next_btn = ttk.Button(btn_frame, text="Next →", style="primary.TButton", command=self._go_next)
        self.next_btn.pack(side=RIGHT, padx=(10, 0))

        self.finish_btn = ttk.Button(btn_frame, text="Finish", style="primary.TButton", command=self._finish)
        self.finish_btn.pack(side=RIGHT, padx=(10, 0))

        # Content area (takes remaining space)
        self.content_frame = ttk.Frame(self, padding=(20, 0, 20, 0))
        self.content_frame.pack(fill=BOTH, expand=True, side=TOP)

        # Build step frames
        self._build_welcome_step()
        self._build_terms_step()
        self._build_data_step()
        self._build_prefs_step()
        self._build_index_step()
        self._build_done_step()

    def _build_welcome_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["welcome"] = f

        ttk.Label(f, text="Welcome to ODF", font=("", 16, "bold")).pack(anchor=W, pady=(0, 10))
        ttk.Label(f,
            text="Offline Document Finder helps you find documents instantly using AI-powered semantic search.\n\n"
                 "• Search documents and readable source code in any language\n"
                 "• Works completely offline - your data never leaves your computer\n"
                 "• Press Ctrl+K anywhere to open the search window\n\n"
                 "This wizard will help you set up ODF in a few quick steps.",
            wraplength=560, justify=LEFT
        ).pack(anchor=W)

    def _build_terms_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["terms"] = f

        ttk.Label(f, text="Terms of Use & Privacy", font=("", 14, "bold")).pack(anchor=W, pady=(0, 10))

        # Terms text area
        text_frame = ttk.Frame(f)
        text_frame.pack(fill=BOTH, expand=True, pady=(0, 15))

        self.terms_text = tk.Text(text_frame, wrap=WORD, height=14, font=("", 9))
        scrollbar = ttk.Scrollbar(text_frame, orient=VERTICAL, command=self.terms_text.yview)
        self.terms_text.configure(yscrollcommand=scrollbar.set)

        self.terms_text.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Load terms
        try:
            base_dir = Path(__file__).parent.parent
            terms_path = base_dir / "docs" / "TERMS.md"
            privacy_path = base_dir / "docs" / "PRIVACY.md"
            with open(terms_path, "r") as tf, open(privacy_path, "r") as pf:
                content = tf.read() + "\n\n---\n\n" + pf.read()
            self.terms_text.insert("1.0", content)
        except Exception as e:
            print(f"Failed to load terms: {e}")
            self.terms_text.insert("1.0", "Terms and privacy policy could not be loaded.")
        self.terms_text.configure(state=DISABLED)

        # Accept checkbox - clearly visible
        self.accept_terms_var = tk.BooleanVar()
        check_frame = ttk.Frame(f)
        check_frame.pack(fill=X, pady=(10, 0))
        self.accept_check = ttk.Checkbutton(
            check_frame,
            text="I accept the Terms of Use and Privacy Policy",
            variable=self.accept_terms_var,
            command=self._update_next_state
        )
        self.accept_check.pack(anchor=W)

    def _build_data_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["data"] = f

        ttk.Label(f, text="Where should ODF store its data?", font=("", 14, "bold")).pack(anchor=W, pady=(0, 10))
        ttk.Label(f,
            text="ODF needs space for the search index, AI model (~130 MB), and logs.\n"
                 "Default locations follow platform conventions (XDG on Linux).",
            wraplength=560, justify=LEFT
        ).pack(anchor=W, pady=(0, 15))

        # Default locations
        default_frame = ttk.LabelFrame(f, text="Default Locations", padding=10)
        default_frame.pack(fill=X, pady=(0, 15))

        for label, path in [
            ("Config", paths.config_dir),
            ("Index & Data", paths.data_dir),
            ("Cache (AI Model)", paths.cache_dir),
            ("Logs", paths.log_dir),
        ]:
            row = ttk.Frame(default_frame)
            row.pack(fill=X, pady=2)
            ttk.Label(row, text=f"{label}:", width=18, anchor=W).pack(side=LEFT)
            ttk.Label(row, text=str(path), foreground="gray").pack(side=LEFT)

        # Custom location
        ttk.Separator(f).pack(fill=X, pady=10)

        custom_frame = ttk.LabelFrame(f, text="Custom Location (Optional)", padding=10)
        custom_frame.pack(fill=X)

        self.custom_data_var = tk.BooleanVar()
        ttk.Checkbutton(custom_frame, text="Use custom data directory",
                       variable=self.custom_data_var, command=self._toggle_custom_dir).pack(anchor=W)

        dir_frame = ttk.Frame(custom_frame)
        dir_frame.pack(fill=X, pady=(10, 0))
        self.custom_dir_var = tk.StringVar()
        self.custom_dir_entry = ttk.Entry(dir_frame, textvariable=self.custom_dir_var, state="readonly")
        self.custom_dir_entry.pack(side=LEFT, fill=X, expand=True)
        self.browse_btn = ttk.Button(dir_frame, text="Browse…", command=self._browse_data_dir, state=DISABLED)
        self.browse_btn.pack(side=LEFT, padx=(5, 0))

    def _build_prefs_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["prefs"] = f

        ttk.Label(f, text="Preferences", font=("", 14, "bold")).pack(anchor=W, pady=(0, 15))

        # Update checks
        self.wizard_update_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Check for updates automatically (weekly)",
                       variable=self.wizard_update_var).pack(anchor=W, pady=(0, 5))
        ttk.Label(f, text="Checks GitHub Releases once per week. No personal data sent.",
                  foreground="gray", wraplength=560).pack(anchor=W, pady=(0, 15))

        # Crash reporting
        self.wizard_crash_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Send anonymous crash reports",
                       variable=self.wizard_crash_var).pack(anchor=W, pady=(0, 5))
        ttk.Label(f, text="Reports contain only error details - no file names or content.",
                  foreground="gray", wraplength=560).pack(anchor=W, pady=(0, 15))

        # Hotkey
        ttk.Separator(f).pack(fill=X, pady=10)
        ttk.Label(f, text="Global Hotkey", font=("", 11, "bold")).pack(anchor=W, pady=(0, 5))

        hk_frame = ttk.Frame(f)
        hk_frame.pack(fill=X)
        ttk.Label(hk_frame, text="Hotkey:", width=10).pack(side=LEFT)
        self.wizard_hotkey_var = tk.StringVar(value="ctrl+k")
        ttk.Entry(hk_frame, textvariable=self.wizard_hotkey_var, width=20).pack(side=LEFT)
        ttk.Label(hk_frame, text="(e.g., ctrl+k)", foreground="gray").pack(side=LEFT, padx=(5, 0))

    def _build_index_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["index"] = f

        ttk.Label(f, text="Index a Folder to Get Started", font=("", 14, "bold")).pack(anchor=W, pady=(0, 10))
        ttk.Label(f,
            text="ODF needs to index your documents before you can search them.\n"
                 "You can do this now or later from the settings.",
            wraplength=560, justify=LEFT
        ).pack(anchor=W, pady=(0, 15))

        self.index_now_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Index a folder now", variable=self.index_now_var).pack(anchor=W)

        self.index_folder_var = tk.StringVar()
        dir_frame = ttk.Frame(f)
        dir_frame.pack(fill=X, pady=(10, 0))
        self.index_dir_entry = ttk.Entry(dir_frame, textvariable=self.index_folder_var, state="readonly")
        self.index_dir_entry.pack(side=LEFT, fill=X, expand=True)
        self.index_browse_btn = ttk.Button(dir_frame, text="Browse…", command=self._browse_index_folder)
        self.index_browse_btn.pack(side=LEFT, padx=(5, 0))

    def _build_done_step(self):
        f = ttk.Frame(self.content_frame)
        self.step_frames["done"] = f

        ttk.Label(f, text="You're All Set!", font=("", 18, "bold")).pack(anchor=W, pady=(0, 20))
        ttk.Label(f,
            text="ODF is ready to use. Press Ctrl+K (or your chosen hotkey) anytime to open the search window.\n\n"
                 "You can always change settings later from the system tray or the search window footer.",
            wraplength=560, justify=LEFT
        ).pack(anchor=W)

    def _show_step(self, index: int):
        self.current_step = index
        step_id = self.STEPS[index][0]

        # Hide all
        for frame in self.step_frames.values():
            frame.pack_forget()

        # Show current
        self.step_frames[step_id].pack(fill=BOTH, expand=True)

        # Update header
        self.step_label.configure(text=f"Step {index + 1} of {len(self.STEPS)}")
        self.title_label.configure(text=self.STEPS[index][1])

        # Update buttons
        if index > 0:
            self.back_btn.pack(side=LEFT)
        else:
            self.back_btn.pack_forget()

        if index == len(self.STEPS) - 1:
            self.next_btn.pack_forget()
            self.finish_btn.pack(side=RIGHT)
        else:
            self.finish_btn.pack_forget()
            self.next_btn.pack(side=RIGHT)

        self._update_next_state()

    def _update_next_state(self):
        can_proceed = True
        if self.current_step == 1:  # Terms
            can_proceed = self.accept_terms_var.get()
        elif self.current_step == 2:  # Data
            if self.custom_data_var.get() and not self.custom_dir_var.get():
                can_proceed = False

        if self.current_step < len(self.STEPS) - 1:
            self.next_btn.configure(state=NORMAL if can_proceed else DISABLED)
        else:
            self.finish_btn.configure(state=NORMAL if can_proceed else DISABLED)

    def _toggle_custom_dir(self):
        enabled = self.custom_data_var.get()
        self.custom_dir_entry.configure(state=NORMAL if enabled else DISABLED)
        self.browse_btn.configure(state=NORMAL if enabled else DISABLED)
        self._update_next_state()

    def _browse_data_dir(self):
        folder = filedialog.askdirectory(parent=self, title="Select data directory")
        if folder:
            self.custom_dir_var.set(folder)
            self._update_next_state()

    def _browse_index_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Select folder to index")
        if folder:
            self.index_folder_var.set(folder)

    def _go_back(self):
        if self.current_step > 0:
            self._show_step(self.current_step - 1)

    def _go_next(self):
        if self.current_step < len(self.STEPS) - 1:
            self._show_step(self.current_step + 1)

    def _finish(self):
        # Save all settings
        from datetime import date
        config.set("terms_accepted", {"version": "1.1", "date": date.today().isoformat()})
        config.set("update_check.enabled", self.wizard_update_var.get())
        config.set("crash_reporting.enabled", self.wizard_crash_var.get())
        config.set("hotkey", self.wizard_hotkey_var.get() or "ctrl+k")

        if self.custom_data_var.get() and self.custom_dir_var.get():
            custom_dir = self.custom_dir_var.get()
            config.set("data_dir", custom_dir)
            config.set("index_dir", os.path.join(custom_dir, "index"))
            config.set("log_dir", os.path.join(custom_dir, "logs"))
            config.set("model_cache_dir", os.path.join(custom_dir, "cache", "models"))
            paths.update_from_config(config.to_dict())
            paths.ensure_all_dirs()

        config.save()

        # Index folder if requested
        index_folder = self.index_folder_var.get() if self.index_now_var.get() else None

        self.destroy()
        if self.on_complete:
            self.on_complete(index_folder)
