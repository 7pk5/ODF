# ODF - Offline Document Finder
## End User License Agreement (EULA)

**Version 1.0**
**Effective Date: 2026-10-24**

---

### 1. License Grant

ODF ("the Software") is licensed under the **MIT License**:

> Copyright (c) 2026 ODF Contributors
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

### 2. Third-Party Components

The Software includes third-party open-source components. Their licenses are reproduced in `THIRD_PARTY_LICENSES.md` (bundled with distribution).

Key dependencies:
- **ChromaDB** (Apache 2.0)
- **FastEmbed** (Apache 2.0)
- **pdfminer.six** (MIT)
- **python-docx** (MIT)
- **customtkinter** (MIT)
- **ttkbootstrap** (MIT)
- **platformdirs** (MIT)
- **watchdog** (Apache 2.0)
- **ONNX Runtime** (MIT)

---

### 3. AI Model

The Software downloads the **BAAI/bge-small-en-v1.5** embedding model from Hugging Face on first launch (~130 MB). This model is governed by its own license (Apache 2.0). The model is stored locally in your cache directory and never uploaded.

---

### 4. No Warranty

THE SOFTWARE IS PROVIDED "AS IS" WITHOUT WARRANTY OF ANY KIND. THE AUTHORS DISCLAIM ALL WARRANTIES, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NONINFRINGEMENT.

---

### 5. Limitation of Liability

IN NO EVENT SHALL THE AUTHORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES ARISING FROM THE USE OR INABILITY TO USE THE SOFTWARE.

---

### 6. Data & Privacy

See [PRIVACY.md](PRIVACY.md) for data handling practices.

---

### 7. Updates

The Software may check for updates via GitHub Releases API (opt-in only). No automatic downloads or installations occur without user consent.

---

### 8. Termination

This license terminates automatically if you violate its terms. Upon termination, you must cease all use and destroy all copies.

---

### 9. Governing Law

This agreement shall be governed by the laws of the jurisdiction where the Software is distributed, without regard to conflict of law principles.

---

### 10. Contact

For questions about this license, contact the maintainers via the project repository.
