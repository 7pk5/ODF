"""
ODF Crash Dialog
Shows crash report preview with option to send via mailto.
"""

import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from typing import Optional, Callable
import json
import webbrowser
import urllib.parse


class CrashDialog(ttk.Toplevel):
    def __init__(
        self,
        parent,
        crash_data: dict,
        support_email: str = "support@odf.example.com",
        on_send: Optional[Callable] = None,
        on_dismiss: Optional[Callable] = None,
    ):
        super().__init__(parent)
        self.crash_data = crash_data
        self.support_email = support_email
        self.on_send = on_send
        self.on_dismiss = on_dismiss

        self.title("ODF Crashed - Help Us Fix It")
        self.geometry("700x550")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - 700) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - 550) // 2
        self.geometry(f"+{x}+{y}")

        self._build_ui()

    def _build_ui(self):
        # Header
        header = ttk.Frame(self, padding=20)
        header.pack(fill=X)

        ttk.Label(header, text="⚠️ ODF Crashed", font=("", 16, "bold"), foreground="danger").pack(anchor=W)
        ttk.Label(header,
            text="We're sorry for the inconvenience. Help us fix this by sending a crash report.",
            wraplength=640, justify=LEFT
        ).pack(anchor=W, pady=(5, 0))

        # Report preview
        preview_frame = ttk.LabelFrame(self, text="Crash Report Preview", padding=10)
        preview_frame.pack(fill=BOTH, expand=True, padx=20, pady=10)

        self.report_text = tk.Text(preview_frame, wrap=WORD, font=("Consolas", 9), height=20)
        scrollbar = ttk.Scrollbar(preview_frame, orient=VERTICAL, command=self.report_text.yview)
        self.report_text.configure(yscrollcommand=scrollbar.set)

        self.report_text.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Format and insert report
        report_json = json.dumps(self.crash_data, indent=2)
        self.report_text.insert("1.0", report_json)
        self.report_text.configure(state=DISABLED)

        # Buttons
        btn_frame = ttk.Frame(self, padding=20)
        btn_frame.pack(fill=X)

        ttk.Button(btn_frame, text="Copy to Clipboard", command=self._copy_to_clipboard).pack(side=LEFT, padx=5)
        ttk.Button(btn_frame, text="Don't Send", command=self._dismiss).pack(side=RIGHT, padx=5)
        ttk.Button(btn_frame, text="Send Report", style="primary.TButton", command=self._send_report).pack(side=RIGHT, padx=5)

        # Privacy note
        ttk.Label(btn_frame,
            text="No personal data, file names, or document content is included.",
            foreground="gray", font=("", 8)
        ).pack(side=LEFT, padx=20)

    def _copy_to_clipboard(self):
        self.clipboard_clear()
        self.clipboard_append(json.dumps(self.crash_data, indent=2))
        # Show brief confirmation
        # Could add a toast notification here

    def _send_report(self):
        # Create mailto link
        subject = f"ODF Crash Report - {self.crash_data.get('version', 'unknown')}"
        body = json.dumps(self.crash_data, indent=2)

        mailto_url = f"mailto:{self.support_email}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"

        try:
            webbrowser.open(mailto_url)
        except Exception:
            pass

        if self.on_send:
            self.on_send()

        self.destroy()

    def _dismiss(self):
        if self.on_dismiss:
            self.on_dismiss()
        self.destroy()
