"""
ODF end-to-end test.

Drives the real PySide6 window and the real engine (FastEmbed model + ChromaDB)
against tests/e2e/sample_docs (40 synthetic PDF/Word files). Nothing touches
your own index: the test uses a throwaway database in a temp folder.

Covers:
  1. Startup         model loads, empty state "No folders added yet"
  2. Indexing        Add folder → progress → "Up to date · 40 files"
  3. Search quality  natural-language and exact-ID queries hit the expected file
  4. Result list     one row per file, match reasons, highlights, preview pane
  5. Filters         PDF / Word chips filter the list and counts add up
  6. Keyboard        ↓ moves selection + preview, Esc clears the query
  7. Re-index        unchanged files are skipped (no new chunks)
  8. Deleted file    removing a file from disk drops it from the index
  9. Themes          screenshots in light and dark
 10. Hotkey          single instance: `--toggle` shows/hides the running window

Run (from the project root):
    venv/bin/python tests/e2e/run_e2e.py            # headless
    venv/bin/python tests/e2e/run_e2e.py --show     # watch it on screen

Screenshots land in tests/e2e/output/. Exit code 0 = all checks passed.
"""

import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DOCS = os.path.join(HERE, "sample_docs")
OUT = os.path.join(HERE, "output")
sys.path.insert(0, ROOT)
os.chdir(ROOT)

SHOW = "--show" in sys.argv
if not SHOW:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt                               # noqa: E402
from PySide6.QtGui import QKeyEvent                         # noqa: E402
from PySide6.QtWidgets import QApplication                  # noqa: E402

import ui.search_window as sw                               # noqa: E402
from search_engine.vector_search import VectorSearch        # noqa: E402
from ui import theme                                        # noqa: E402

# ── Search quality cases: (query, expected file, must be within top-k) ──
CASES = [
    ("invoice from last quarter",         "Q3_Billing_Final_v2.pdf",         3),
    ("INV-2024-0417",                     "INV-2024-0417_AcmeSupplies.pdf",  1),
    ("blood test results",                "blood_test_report_jan.pdf",       1),
    ("contract renewal date",             "lease_agreement_flat402.pdf",     3),
    ("machine learning lecture",          "CS_Lecture_7_ML.docx",            3),
    ("hotel stay in goa",                 "goa_hotel_booking.pdf",           1),
    ("how does tcp handshake work",       "networking_tcp_notes.docx",       3),
    ("fridge warranty",                   "warranty_fridge_samsung.pdf",     3),
    ("glasses prescription",              "eye_prescription_2023.pdf",       3),
    ("confidentiality agreement",         "nda_bluewave.docx",               3),
    ("what went wrong in the sprint",     "sprint_retro_week12.docx",        3),
    ("cpu scheduling algorithms",         "OS_scheduling_notes.pdf",         3),
]

# ── Tiny test framework ─────────────────────────────────────────

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  — {detail}" if detail else ""))


def wait_until(cond, timeout=120, what=""):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    print(f"  (timed out waiting for {what})")
    return False


def pause(sec):
    end = time.time() + sec
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)


def key(w, k, mods=Qt.NoModifier):
    QApplication.sendEvent(w.input, QKeyEvent(QKeyEvent.Type.KeyPress, k, mods))
    pause(0.1)


def search(w, q):
    """Type a query and wait for the debounced search to come back."""
    seq = w._seq
    w._last_query = ""
    w.input.setText(q)
    wait_until(lambda: w._seq > seq and w._last_query == q and w.rows, 30, f"results for {q!r}")
    pause(0.2)
    return [r["filename"] for r in w.results_shown]


def row_layout_ok(w):
    """Layout holds exactly the current rows (+ stretch) and the selected row
    is inside the visible part of the scroll area."""
    pause(0.2)
    if w.list_lay.count() != len(w.rows) + 1:
        return False
    row = w.rows[w.selected]
    top = row.y() - w.scroll.verticalScrollBar().value()
    return 0 <= top and top + row.height() <= w.scroll.viewport().height()


def shot(w, name):
    path = os.path.join(OUT, f"{name}.png")
    w.grab().save(path)
    return path


# ── Isolated engine: real model + real ChromaDB, temp location ──

TMP = tempfile.mkdtemp(prefix="odf_e2e_")
DB = os.path.join(TMP, "chroma_db")
FOLDER = os.path.join(TMP, "docs")
shutil.copytree(DOCS, FOLDER)          # a copy, so we can delete a file later


sw.VectorSearch = lambda: VectorSearch(db_path=DB)
sw.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: FOLDER)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.environ["ODF_THEME"] = "light"
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.font("body"))
    w = sw.SearchWindow("Ctrl K")
    w.show_window()
    t0 = time.time()

    print("\n1. Startup")
    check("model and database load", wait_until(lambda: w.backend == "ready", 180, "backend"),
          f"{time.time() - t0:.1f}s")
    pause(0.3)
    check("empty state says no folders yet",
          w.body.isVisible() and w.empty.title.text() == "No folders added yet")
    check("status pill reads Ready", w.pill.text.text() == "Ready")
    shot(w, "01_no_folders")

    print("\n2. Indexing")
    t1 = time.time()
    w.add_btn.click()
    saw_progress = wait_until(lambda: (w.index_pct or 0) > 0, 60, "progress")
    if saw_progress:
        shot(w, "02_indexing")
    check("progress pill shows 'Reading files · N%'",
          saw_progress and w.pill.text.text().startswith("Reading files"))
    done = wait_until(lambda: w.index_pct is None and w.files_in_index > 0, 300, "indexing")
    n_docs = len(os.listdir(FOLDER))
    check(f"all {n_docs} files indexed", done and w.files_in_index == n_docs,
          f"{w.files_in_index} files in {time.time() - t1:.1f}s")
    check("pill reads 'Up to date · 40 files'", w.pill.text.text() == f"Up to date · {n_docs} files")
    check("panel collapses when query is empty", not w.body.isVisible())
    chunks_after_first = w.vector_search.get_stats()["count"]

    print("\n3. Search quality")
    hits = 0
    for q, expected, k in CASES:
        got = search(w, q)
        rank = got.index(expected) + 1 if expected in got else None
        ok = rank is not None and rank <= k
        hits += ok
        check(f"{q!r} → {expected} in top {k}", ok,
              f"rank {rank}" if rank else f"got {got[:3]}")
    print(f"  ── {hits}/{len(CASES)} queries hit")

    print("\n4. Result list and preview")
    got = search(w, "INV-2024-0417")
    paths = [r["file_path"] for r in w.results_shown]
    check("one row per file (no duplicate files)", len(paths) == len(set(paths)))
    check("exact ID shows 'Matched by name'", w.results_shown[0]["reason"] == "Matched by name")
    search(w, "blood test results")
    check("first row is selected", w.selected == 0 and w.rows[0].property("selected"))
    check("preview shows the selected file",
          w.preview.title._full == w.results_shown[0]["filename"])
    check("matched words are highlighted", "background-color" in w.preview.passage.text())
    check("count label matches rows", w.count_lbl.text() == f"{len(w.rows)} files")
    shot(w, "03_results_light")

    # Real PDFs often lose spaces ("conferenceonMachineLearning(ICML-13),pp.1139…").
    # Such a run must wrap inside its row, not widen the list and scroll it sideways.
    saved = w.results_all
    long_word = "Proceedingsofthe30thInternationalConferenceonMachineLearning(ICML-13)" * 2
    fake = dict(w.results_shown[1], content=f"blood {long_word} test results")
    w.results_all = [w.results_shown[0], fake] + w.results_shown[2:]
    w._render()
    w._select(1)
    pause(0.3)
    check("a long unbroken word wraps (no sideways scroll)",
          w.list_host.width() <= w.scroll.viewport().width()
          and w.scroll.horizontalScrollBar().value() == 0
          and w.preview.scroll.widget().width() <= w.preview.scroll.viewport().width(),
          f"list {w.list_host.width()}/{w.scroll.viewport().width()}px")
    w.results_all = saved
    w._render()

    print("\n5. Filter chips")
    total = len(w.results_shown)
    pdf_chip = w.chips.chips[("type", "pdf")]
    doc_chip = w.chips.chips[("type", "doc")]
    check("PDF + Word counts add up to the total",
          int(pdf_chip.count_lbl.text()) + int(doc_chip.count_lbl.text()) == total)
    pdf_chip.click()
    pause(0.3)
    names = [r["filename"] for r in w.results_shown]
    check("PDF chip shows only PDFs", names and all(n.endswith(".pdf") for n in names),
          f"{len(names)} PDFs")
    check("list holds only the new rows, first row in view", row_layout_ok(w))
    shot(w, "04_filter_pdf")
    doc_chip.click()                      # switching type chip replaces PDF
    pause(0.3)
    names = [r["filename"] for r in w.results_shown]
    check("Word chip replaces PDF chip", not pdf_chip.isChecked()
          and all(n.endswith(".docx") for n in names))
    doc_chip.click()                      # off again
    pause(0.3)
    check("clearing the chip restores all results", len(w.results_shown) == total)

    print("\n6. Keyboard")
    first = w.preview.title._full
    key(w, Qt.Key_Down)
    check("↓ selects the next row", w.selected == 1)
    check("preview follows the selection", w.preview.title._full != first)
    key(w, Qt.Key_Up)
    check("↑ goes back", w.selected == 0)
    key(w, Qt.Key_Escape)
    pause(0.3)
    check("Esc clears the query and collapses the panel",
          w.input.text() == "" and not w.body.isVisible())

    print("\n7. Re-index (incremental)")
    w.add_btn.click()
    wait_until(lambda: w.index_pct is None and w.add_btn.isEnabled(), 120, "re-index")
    pause(0.3)
    check("unchanged files are skipped (no new chunks)",
          w.vector_search.get_stats()["count"] == chunks_after_first,
          f"{chunks_after_first} chunks")

    print("\n8. Deleted file cleanup")
    gone = "washing_machine_manual.pdf"
    os.remove(os.path.join(FOLDER, gone))
    w.add_btn.click()
    wait_until(lambda: w.index_pct is None and w.add_btn.isEnabled()
               and w.files_in_index == n_docs - 1, 120, "cleanup")
    check("deleted file removed from index", w.files_in_index == n_docs - 1,
          f"{w.files_in_index} files")
    got = search(w, "washing machine manual")
    check("deleted file no longer appears in results", gone not in got)

    print("\n9. Themes")
    search(w, "invoice from last quarter")
    shot(w, "05_results_light")
    os.environ["ODF_THEME"] = "dark"
    w.apply_theme()
    pause(0.3)
    check("dark theme applied", w.theme == "dark")
    check("re-rendered rows replace the old ones, selection in view", row_layout_ok(w))
    shot(w, "06_results_dark")
    w.input.clear()
    pause(0.3)
    shot(w, "07_collapsed_dark")

    print("\n10. Hotkey / single instance")
    from utils import linux_shortcut, single_instance
    single_instance.server_name = lambda: "odf-e2e-test"   # don't touch a real ODF
    server = single_instance.InstanceServer()
    server.command.connect(lambda c: w.toggle() if c == "toggle" else w.show_window())
    w.activateWindow()
    pause(0.2)
    was_visible = w.isVisible()
    check("a second launch finds the running one", single_instance.send_to_running("toggle"))
    wait_until(lambda: w.isVisible() != was_visible, 5, "toggle")
    check("--toggle flips the window", w.isVisible() != was_visible)
    single_instance.send_to_running("toggle")
    wait_until(lambda: w.isVisible() == was_visible, 5, "toggle back")
    check("--toggle again flips it back", w.isVisible() == was_visible)
    w.hide()
    single_instance.send_to_running("show")
    wait_until(w.isVisible, 5, "show")
    check("a plain launch shows the hidden window", w.isVisible())
    check("key cap text from a GNOME binding",
          linux_shortcut.key_cap("<Super>k") == "Super K"
          and linux_shortcut.key_cap("<Primary><Alt>k") == "Ctrl Alt K")

    passed = sum(ok for _, ok, _ in results)
    print(f"\n{'=' * 60}\n{passed}/{len(results)} checks passed · screenshots in {OUT}")
    for name, ok, detail in results:
        if not ok:
            print(f"  FAILED: {name}  {detail}")
    if SHOW:
        pause(3)
    w.close()
    shutil.rmtree(TMP, ignore_errors=True)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
