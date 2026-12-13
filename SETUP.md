# ODF Setup Guide

Follow these steps in order. Each step says what you should see. If a step doesn't
match, jump to [Troubleshooting](#troubleshooting).

Tested on **Ubuntu (GNOME, Wayland) with Python 3.14**. Windows steps are at the end.

---

## What you need

- **Python 3.10 or newer**: check with `python3 --version`
- **git**
- **Internet once.** Packages download in step 3, and the search model (about 130 MB)
  downloads the first time ODF starts. After that, ODF runs fully offline.
- **About 1.5 GB of disk** for the packages and the model

On Ubuntu, install the system pieces first:

```bash
sudo apt install git python3-venv libxcb-cursor0
```

(`libxcb-cursor0` is only needed if you log in with an X11 session; it's harmless on Wayland.)

---

## 1. Get the code

```bash
git clone git@github.com:7pk5/ODF.git
cd ODF
git switch pyside6-ui
```

You should see: `Switched to branch 'pyside6-ui'`.

> Already have the folder? Run `cd ~/ODF && git switch pyside6-ui && git pull` instead.

## 2. Create a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

Your prompt now starts with `(venv)`. **Every command below assumes this is active.**
Open a new terminal later? Run `cd ~/ODF && source venv/bin/activate` again.

## 3. Install the packages

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

This takes a few minutes. It ends with `Successfully installed ...` and no red `ERROR` lines.

## 4. Check everything works (automatic test)

```bash
python tests/e2e/run_e2e.py
```

The first run also downloads the search model, so give it a few minutes. The last line
should be:

```
44/44 checks passed · screenshots in .../tests/e2e/output
```

The test uses its own temporary index, so it never touches your real data. Screenshots of
every screen are saved in `tests/e2e/output/`.

## 5. Start ODF

```bash
python main.py
```

A search bar opens with a panel saying **"No folders added yet"**, and the pill at the
bottom left says **"Ready"**.

## 6. Turn on the hotkey (Linux, once)

```bash
python main.py --install-shortcut
```

You should see: `Super K now shows and hides ODF.`

Now press **Super+K** (Windows key + K) to hide ODF, and again to bring it back. The
search bar shows a **Super K** key cap.

- Want another key? `python main.py --install-shortcut "<Ctrl><Alt>k"`
- Remove it: `python main.py --remove-shortcut`
- The shortcut appears in **Settings → Keyboard → Custom Shortcuts** as "ODF search".

## 7. Add documents

1. Click **Add folder**.
2. For a demo, pick `ODF/tests/e2e/sample_docs` (40 sample PDF and Word files).
   For real use, pick your own folder, such as `Documents`.
3. The pill shows **"Reading files · N%"**, then **"Up to date · 40 files"** (about 40 seconds
   for the samples).

Adding the same folder again later is quick: only new or changed files are read, and
deleted files are removed from the index.

## 8. Search

Describe the file and wait a moment; results appear as you type. Try these with the sample
documents:

| Type this | Top result |
|---|---|
| `invoice from last quarter` | `Q3_Billing_Final_v2.pdf` (no words in common with the name) |
| `INV-2024-0417` | `INV-2024-0417_AcmeSupplies.pdf`, "Matched by name" |
| `hotel stay in goa` | `goa_hotel_booking.pdf` |
| `blood test results` | `blood_test_report_jan.pdf` |
| `how does tcp handshake work` | `networking_tcp_notes.docx` |

### Keys

| Key | Does |
|---|---|
| **Super+K** | Show or hide ODF from anywhere (**Ctrl+K** on Windows) |
| **↑ / ↓** | Move through results; the preview on the right follows |
| **Enter** | Open the selected file |
| **Ctrl+Enter** | Open the folder that contains it |
| **Esc** | Clear the search; press again to hide the window |

Click the **PDF**, **Word** or date chips to filter results. **Copy path** in the preview
copies the file's location.

---

## Everyday use

```bash
cd ~/ODF && source venv/bin/activate && python main.py
```

Leave it running and use **Super+K** whenever you need it. Running `python main.py`
again doesn't open a second copy; it just brings the window back. **Quit** in the
footer closes ODF completely. After that, Super+K starts it again.

## Where ODF keeps its files

All inside the `ODF` folder:

| Path | What |
|---|---|
| `data/chroma_db/` | The search index. Delete it to start over. |
| `models/` | The downloaded search model |
| `odf.log` | The log. Check it first when something goes wrong. |

---

## Troubleshooting

**`pip install` fails while building numpy (`No module named 'distutils'`).**
Your `requirements.txt` is old. Run `git pull` on the `pyside6-ui` branch; the current file
allows numpy 2, which installs without compiling.

**`Could not load the Qt platform plugin "xcb"`.**
Run `sudo apt install libxcb-cursor0`, then start ODF again.

**Super+K does nothing.**
1. Check the shortcut exists:
   ```bash
   gsettings get org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/odf/ binding
   ```
   It should print `'<Super>k'`. If not, run `python main.py --install-shortcut`.
2. Run the shortcut's command by hand: `python main.py --toggle`. If the window toggles,
   the problem is the key binding, not ODF.
3. Moved the `ODF` folder or recreated the venv? Run `--install-shortcut` again, because the
   shortcut stores the full path.
4. Not on GNOME? Bind any key to `/full/path/to/ODF/venv/bin/python /full/path/to/ODF/main.py --toggle`
   in your desktop's keyboard settings.

**Super+K hides the window instead of bringing it to the front.**
That's expected on Wayland when ODF is behind another window: apps aren't allowed to
raise themselves. Press Super+K again and it comes back in front.

**"Search model failed to load."**
The first start needs internet to download the model. Connect once and start ODF again.
Details are in `odf.log`.

**Searches return nothing.**
Check the pill says "Up to date · N files" with N above 0. If it says "Ready", add a folder
first (step 7).

---

## Windows

```powershell
git clone git@github.com:7pk5/ODF.git
cd ODF
git switch pyside6-ui
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python tests\e2e\run_e2e.py
python main.py
```

- The hotkey is **Ctrl+K** and works out of the box. Skip step 6. On some machines it
  needs **Run as administrator**.
- If ODF asks for the **Microsoft Visual C++ Redistributable**, install it from
  https://aka.ms/vs/17/release/vc_redist.x64.exe and start ODF again.
- To build a standalone `ODF.exe`: `pip install pyinstaller` then `python build_exe.py`.
