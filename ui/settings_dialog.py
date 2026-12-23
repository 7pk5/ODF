"""
ODF Settings Dialog
Tabbed settings: General, Folders, Updates, Privacy, Advanced.
"""

import os
import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from tkinter import filedialog, messagebox
from typing import Optional, Callable

from utils.config import config
from utils.paths import paths
from search_engine import FolderRegistry


class SettingsDialog(ttk.Toplevel):
    def __init__(self, parent, folder_registry: FolderRegistry, on_save: Optional[Callable] = None):
        super().__init__(parent)
        self.folder_registry = folder_registry
        self.on_remove = folder_registry.remove_folder
        self.on_save = on_save

        self.title("ODF Settings")
        self.geometry("600x500")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - 600) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - 500) // 2
        self.geometry(f"+{x}+{y}")

        self._build_ui()
        self._load_current_settings()

    def _build_ui(self):
        # Notebook for tabs
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=BOTH, expand=True, padx=10, pady=10)

        # Tab frames
        self.general_frame = ttk.Frame(self.notebook, padding=15)
        self.folders_frame = ttk.Frame(self.notebook, padding=15)
        self.updates_frame = ttk.Frame(self.notebook, padding=15)
        self.privacy_frame = ttk.Frame(self.notebook, padding=15)
        self.advanced_frame = ttk.Frame(self.notebook, padding=15)

        self.notebook.add(self.general_frame, text="General")
        self.notebook.add(self.folders_frame, text="Folders")
        self.notebook.add(self.updates_frame, text="Updates")
        self.notebook.add(self.privacy_frame, text="Privacy")
        self.notebook.add(self.advanced_frame, text="Advanced")

        self._build_general_tab()
        self._build_folders_tab()
        self._build_updates_tab()
        self._build_privacy_tab()
        self._build_advanced_tab()

        # Button bar
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill=X, padx=10, pady=(0, 10))

        ttk.Button(btn_frame, text="Cancel", command=self.destroy).pack(side=RIGHT, padx=5)
        ttk.Button(btn_frame, text="Save", style="primary.TButton", command=self._save).pack(side=RIGHT)

    def _build_general_tab(self):
        f = self.general_frame

        # Hotkey
        ttk.Label(f, text="Global Hotkey", font=("", 10, "bold")).grid(row=0, column=0, sticky=W, pady=(0, 5))
        self.hotkey_var = tk.StringVar()
        hotkey_entry = ttk.Entry(f, textvariable=self.hotkey_var, width=20)
        hotkey_entry.grid(row=0, column=1, sticky=W, pady=(0, 5), padx=(10, 0))
        ttk.Label(f, text="(e.g., ctrl+k, alt+space)", foreground="gray").grid(row=0, column=2, sticky=W, padx=(5, 0))

        # Theme
        ttk.Label(f, text="Theme", font=("", 10, "bold")).grid(row=1, column=0, sticky=W, pady=(15, 5))
        self.theme_var = tk.StringVar()
        theme_combo = ttk.Combobox(f, textvariable=self.theme_var, values=[
            "darkly", "flatly", "superhero", "cyborg", "solar", "morph",
            "journal", "vapor", "simplex", "cerulean", "cosmo", "litera",
            "lumen", "minty", "pulse", "sandstone", "united", "yeti"
        ], state="readonly", width=18)
        theme_combo.grid(row=1, column=1, sticky=W, pady=(15, 5), padx=(10, 0))

        # Start minimized
        self.start_minimized_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Start minimized to tray", variable=self.start_minimized_var).grid(
            row=2, column=0, columnspan=2, sticky=W, pady=(15, 0)
        )

        # Auto-index on start
        self.auto_index_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Auto-index folders on startup", variable=self.auto_index_var).grid(
            row=3, column=0, columnspan=2, sticky=W, pady=(5, 0)
        )

    def _build_folders_tab(self):
        f = self.folders_frame

        # Toolbar
        toolbar = ttk.Frame(f)
        toolbar.pack(fill=X, pady=(0, 10))

        ttk.Button(toolbar, text="Add Folder", command=self._add_folder).pack(side=LEFT, padx=(0, 5))
        ttk.Button(toolbar, text="Remove", command=self._remove_folder).pack(side=LEFT, padx=5)
        ttk.Button(toolbar, text="Re-index", command=self._reindex_folder).pack(side=LEFT, padx=5)

        # Folder list
        columns = ("name", "path", "status", "files")
        self.folder_tree = ttk.Treeview(f, columns=columns, show="headings", height=12)
        self.folder_tree.heading("name", text="Name")
        self.folder_tree.heading("path", text="Path")
        self.folder_tree.heading("status", text="Status")
        self.folder_tree.heading("files", text="Files")
        self.folder_tree.column("name", width=120)
        self.folder_tree.column("path", width=250)
        self.folder_tree.column("status", width=80)
        self.folder_tree.column("files", width=60)
        self.folder_tree.pack(fill=BOTH, expand=True)

        # Scrollbar
        scrollbar = ttk.Scrollbar(f, orient=VERTICAL, command=self.folder_tree.yview)
        scrollbar.pack(side=RIGHT, fill=Y)
        self.folder_tree.configure(yscrollcommand=scrollbar.set)

    def _build_updates_tab(self):
        f = self.updates_frame

        self.update_enabled_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Check for updates automatically", variable=self.update_enabled_var).pack(anchor=W, pady=(0, 10))

        # Frequency
        freq_frame = ttk.Frame(f)
        freq_frame.pack(fill=X, pady=(0, 10))
        ttk.Label(freq_frame, text="Check frequency (days):").pack(side=LEFT)
        self.update_freq_var = tk.IntVar()
        ttk.Spinbox(freq_frame, from_=1, to=30, textvariable=self.update_freq_var, width=5).pack(side=LEFT, padx=(10, 0))

        # Check now button
        ttk.Button(f, text="Check Now", style="primary.TButton", command=self._check_updates_now).pack(anchor=W, pady=(10, 0))

        # Current version
        ttk.Separator(f).pack(fill=X, pady=15)
        ttk.Label(f, text=f"Current version: 1.0.0", foreground="gray").pack(anchor=W)

    def _build_privacy_tab(self):
        f = self.privacy_frame

        self.crash_reporting_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Send anonymous crash reports", variable=self.crash_reporting_var).pack(anchor=W, pady=(0, 5))
        ttk.Label(f, text="Reports contain only error details, no personal data or file info.",
                  foreground="gray", wraplength=500).pack(anchor=W, pady=(0, 15))

        self.telemetry_var = tk.BooleanVar()
        ttk.Checkbutton(f, text="Allow anonymous usage statistics", variable=self.telemetry_var, state=DISABLED).pack(anchor=W)
        ttk.Label(f, text="Currently disabled - no telemetry is collected.",
                  foreground="gray", wraplength=500).pack(anchor=W, pady=(0, 15))

        ttk.Separator(f).pack(fill=X, pady=15)
        ttk.Button(f, text="View Privacy Policy", command=self._view_privacy).pack(anchor=W)

    def _build_advanced_tab(self):
        f = self.advanced_frame

        # Data location
        ttk.Label(f, text="Data Directory", font=("", 10, "bold")).pack(anchor=W, pady=(0, 5))

        data_frame = ttk.Frame(f)
        data_frame.pack(fill=X, pady=(0, 10))
        self.data_dir_var = tk.StringVar()
        ttk.Entry(data_frame, textvariable=self.data_dir_var, state="readonly").pack(side=LEFT, fill=X, expand=True)
        ttk.Button(data_frame, text="Change…", command=self._change_data_dir).pack(side=LEFT, padx=(5, 0))

        ttk.Label(f, text="Stores index, config, and logs.", foreground="gray").pack(anchor=W, pady=(0, 15))

        ttk.Separator(f).pack(fill=X, pady=10)

        # Migrate button
        ttk.Button(f, text="Migrate Data to New Location", command=self._migrate_data).pack(anchor=W, pady=(0, 10))

        # Reset app
        ttk.Separator(f).pack(fill=X, pady=10)
        ttk.Button(f, text="Reset ODF (Clear All Data)", style="danger.TButton", command=self._reset_app).pack(anchor=W)
        ttk.Label(f, text="Removes all indexed data, settings, and cache.", foreground="gray").pack(anchor=W)

    def _load_current_settings(self):
        self.hotkey_var.set(config.get("hotkey", "ctrl+k"))
        self.theme_var.set(config.get("theme", "darkly"))
        self.start_minimized_var.set(config.get("start_minimized", False))
        self.auto_index_var.set(config.get("auto_index_on_start", False))
        self.update_enabled_var.set(config.get("update_check.enabled", False))
        self.update_freq_var.set(config.get("update_check.frequency_days", 7))
        self.crash_reporting_var.set(config.get("crash_reporting.enabled", False))
        self.telemetry_var.set(False)  # Always off
        self.data_dir_var.set(str(paths.data_dir))

        self._refresh_folder_list()

    def _refresh_folder_list(self):
        for item in self.folder_tree.get_children():
            self.folder_tree.delete(item)

        for folder in self.folder_registry.get_all():
            status_text = {
                "idle": "✓ Ready",
                "indexing": "⟳ Indexing",
                "error": "✗ Error",
                "pending": "⏳ Pending"
            }.get(folder["status"], folder["status"])

            self.folder_tree.insert("", END, values=(
                folder["name"],
                folder["path"],
                status_text,
                folder["file_count"]
            ), iid=str(folder["id"]))

    def _add_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Select folder to index")
        if folder:
            fid = self.folder_registry.add_folder(folder)
            if hasattr(self, "on_add"):
                self.on_add(fid, folder)
            self._refresh_folder_list()

    def _remove_folder(self):
        selection = self.folder_tree.selection()
        if not selection:
            return
        folder_id = int(selection[0])
        if messagebox.askyesno("Remove Folder", "Remove this folder from indexing?\nIndexed data will be deleted."):
            self.on_remove(folder_id)
            self._refresh_folder_list()

    def _reindex_folder(self):
        selection = self.folder_tree.selection()
        if not selection:
            return
        folder_id = int(selection[0])
        # This would trigger re-indexing - callback to main window
        if hasattr(self, 'on_reindex'):
            self.on_reindex(folder_id)

    def _check_updates_now(self):
        if hasattr(self, 'on_check_updates'):
            self.on_check_updates()

    def _view_privacy(self):
        import webbrowser
        webbrowser.open("file://" + os.path.join(os.path.dirname(__file__), "..", "docs", "PRIVACY.md"))

    def _change_data_dir(self):
        new_dir = filedialog.askdirectory(parent=self, title="Select new data directory")
        if new_dir:
            self.data_dir_var.set(new_dir)

    def _migrate_data(self):
        if messagebox.askyesno("Migrate Data", "Move all existing data to the new location?\nThis may take a while."):
            # Would implement migration
            messagebox.showinfo("Migrate", "Migration not yet implemented.")

    def _reset_app(self):
        if messagebox.askyesno("Reset ODF", "This will delete ALL indexed data, settings, and cache.\nCannot be undone. Continue?"):
            if messagebox.askyesno("Confirm Reset", "Are you absolutely sure?"):
                # Would implement reset
                messagebox.showinfo("Reset", "Reset not yet implemented.")

    def _save(self):
        config.set("hotkey", self.hotkey_var.get())
        config.set("theme", self.theme_var.get())
        config.set("start_minimized", self.start_minimized_var.get())
        config.set("auto_index_on_start", self.auto_index_var.get())
        config.set("update_check.enabled", self.update_enabled_var.get())
        config.set("update_check.frequency_days", self.update_freq_var.get())
        config.set("crash_reporting.enabled", self.crash_reporting_var.get())

        # Handle data dir change
        new_data_dir = self.data_dir_var.get()
        if new_data_dir != str(paths.data_dir):
            config.set("data_dir", new_data_dir)
            # Would need to handle migration

        config.save()

        if self.on_save:
            self.on_save()

        messagebox.showinfo("Settings", "Settings saved. Some changes require restart.")
        self.destroy()
