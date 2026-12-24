# ODF - Offline Document Finder
## Privacy Policy

**Version 1.1**
**Effective Date: 2026-12-23**

---

### Summary

**ODF is a local-first, offline-capable application. Your documents, search index, and usage data never leave your machine unless you explicitly opt in to specific features.**

---

### Data We Process Locally

| Data Type | Location | Purpose |
|-----------|----------|---------|
| **Document content** (extracted text) | `~/.local/share/ODF/index/` (ChromaDB) | Semantic search index |
| **File metadata** (paths, names, sizes, timestamps) | `~/.local/share/ODF/file_manifest.db` | Incremental indexing tracking |
| **Indexed folder list** | `~/.local/share/ODF/folder_registry.db` | Manage watched folders |
| **Configuration** | `~/.config/ODF/config.json` | User preferences |
| **AI model** (embedding weights) | `~/.cache/ODF/models/` | Local embedding generation |
| **Voice query audio** (only after clicking Mic) | Temporary WAV in the system temporary directory | Local speech transcription; removed after normal completion or cancel |
| **Whisper model** (only after first voice query) | `~/.cache/ODF/models/whisper/` | Local voice transcription |
| **Logs** | `~/.local/share/ODF/logs/odf.log` | Debugging, crash diagnosis |

**All data above stays on your device.** We (the developers) cannot access it.

---

### Network Connections (Opt-In Only)

| Feature | Connection | Data Sent | Default |
|---------|------------|-----------|---------|
| **Embedding model download** (first launch) | `huggingface.co` | None (public model download) | **Required** (one-time) |
| **Whisper model download** (first use of Mic) | `huggingface.co` | None (public model download; no microphone audio or transcript) | **Only if Mic is used** |
| **Update Check** | `api.github.com` | None (public API, no auth) | **Disabled** |
| **Crash Reporting** | `mailto:` (your email client) | Minimal crash report (see below) | **Disabled** |

**No background connections. No analytics. No tracking. No telemetry.**

---

### Crash Reports (Opt-In)

If you enable crash reporting and a crash occurs, you'll see a preview dialog with this data:

```json
{
  "app": "ODF",
  "version": "1.3.0",
  "platform": "linux-6.8.0",
  "python": "3.12.3",
  "timestamp": "2026-10-24T10:30:00Z",
  "exception": "AttributeError: ...",
  "traceback": "File \"...\", line 302...",
  "ui_context": "search_window:query='test'",
  "config_hash": "a1b2c3d4..."
}
```

**We never collect:** file names, document content, search queries, folder paths, or any personal data.

You must explicitly click "Send" to open your email client with this report pre-filled. You can edit before sending.

---

### Your Rights

| Right | How to Exercise |
|-------|-----------------|
| **Access** | All data is in your home directory (paths above) |
| **Rectification** | Edit `config.json` or re-index folders |
| **Erasure** | Run uninstaller (removes all data) or delete directories manually |
| **Portability** | Copy the data directories to another machine |
| **Restrict Processing** | Disable watcher, auto-index, or crash reporting in Settings |

---

### Children's Privacy

ODF is not directed at children under 13. We do not knowingly collect data from children.

---

### Changes to This Policy

Material changes will increment the version number and require re-acceptance on next launch.

---

### Contact

For privacy questions, open an issue on the project repository.
