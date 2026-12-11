# PDF2EPUB 📚

Convert PDF files to nicely structured EPUB books with intelligent layout detection.

## 🍴 Changes in this fork

This is [bytehexe/pdf2epub](https://github.com/bytehexe/pdf2epub), a fork of
[overcuriousity/pdf2epub](https://github.com/overcuriousity/pdf2epub). Compared
with the original:

**Output**
- You get a single `book.epub` next to `book.pdf`. The Markdown, images and
  JSON files are only temporary and are deleted after each conversion.
- You are asked before an existing `book.epub` is replaced (default: no), and it
  is only replaced once the new one is complete.
- Only files ending in `.pdf` or `.PDF` are converted; a directory now includes
  `.PDF` files too.

**Metadata**
- All questions are asked before the conversion starts (for a directory: for all
  PDFs first), so you can leave it running afterwards.
- Title, author and publication date default to what the PDF itself says. The
  date is the one the PDF file was created.
- The language is detected from the text (English, German or French) and
  offered as the default. If that isn't clear, as with scans without a text
  layer, the default stays `en`.
- You are no longer asked for a unique identifier. It is derived from the PDF's
  content, so converting the same file again gives the same ID.
- A language or date in the wrong format (such as `German` instead of `de`) is
  asked again.

**Cover**
- Reading apps show a cover: a picture of the PDF's first page. It is also the
  first page of the book, replacing the generated page with title and author.
- If page 1 has little text (at most 600 characters, as on a cover or title
  page), it is left out of the book's text, so you don't see it twice. A page
  with more text, such as the first page of a paper, stays.
- The cover always comes from page 1, also with `--start-page`.

**E-book quality**
- Line breaks in tables, `<` in formulas or other leftover HTML no longer
  produce a broken file. This matters for Kindle, which is much stricter than
  Calibre.
- The book is split into chapters at headings, and has a table of contents
  built from them (three levels).
- Amounts like "$5 or $10" are no longer turned into formulas.

**Pictures**
- Pictures are compressed once instead of twice. Diagrams and screenshots stay
  lossless (PNG); photos are stored as JPEG in a higher quality.

**Command line**
- The output directory argument, `--skip-md` and `--skip-epub` are gone.
- You are no longer asked to review the Markdown before conversion.

**Installation**
- `pdf2epub` is an installable package with a `pdf2epub` command, replacing
  `python main.py`. Install this fork with:
  ```bash
  pipx install git+https://github.com/bytehexe/pdf2epub.git
  ```
- `six`, which the PDF library needs without declaring it, is installed too.
  Without it the conversion could fail with `No module named 'six'`.
- This fork publishes no container images. Build the Docker image yourself; the
  published `ghcr.io/overcuriousity/pdf2epub` images don't contain these changes.

## ✨ Features

- 📖 Smart layout detection for books and academic papers
- 🔍 Advanced text extraction and OCR capabilities
- 📊 Table detection and formatting
- 🖼️ Image extraction and optimization
- 📝 Preserved document structure
- 📱 EPUB generation with customizable styling
- 🌍 Multi-language support
- 🚀 GPU acceleration support (NVIDIA & AMD)
- 🍎 Apple Silicon support

## 🛠️ Dependencies

- Python 3.10–3.14 (3.13 recommended, see below)
- PyTorch (with CUDA/ROCm support for GPU acceleration)
- marker-pdf==1.10.2
- transformers==4.57.6
- markdown==3.10.2
- latex2mathml==3.81.0

### ⚠️ Python version

Python 3.13 is recommended.

`marker-pdf` constrains `Pillow<11.0.0`, and Pillow only ships Python 3.14
wheels from 11.3.0 onward. On Python 3.10–3.13 every dependency installs as a
prebuilt wheel. On 3.14, pip has to build Pillow from source instead: this
works, but it is slower and requires a working C toolchain plus the image
library headers Pillow links against. On Debian/Ubuntu install them first:

```bash
sudo apt install libjpeg-dev zlib1g-dev libtiff-dev libfreetype6-dev libwebp-dev
```

Without these headers the install fails with
`RequiredDependencyException: The headers or library files could not be found for jpeg`.

## 💻 Installation

### With pipx (recommended)

`pdf2epub` is a command-line application, so [pipx](https://pipx.pypa.io/)
installs it into its own isolated environment and puts it on your PATH:

```bash
pipx install git+https://github.com/bytehexe/pdf2epub.git
```

Or from a local clone:

```bash
pipx install .
```

This pulls in PyTorch and the rest of the dependency tree (several GB) and
gives you a `pdf2epub` command. To upgrade later, `pipx upgrade pdf2epub`; to
remove it entirely, `pipx uninstall pdf2epub`.

### With a virtual environment

1. Create and activate a virtual environment.

On Linux/Mac:
```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

On Windows:
```powershell
py -3.13 -m venv .venv
.venv\Scripts\activate
```

2. Install the project and its dependencies (this installs PyTorch as well):
```bash
pip install .
```

Use `pip install -e .` for an editable install if you intend to modify the code.

3. GPU acceleration (optional):

PyTorch is installed as a dependency in step 2. On Apple Silicon that wheel
already supports MPS, so no further action is needed. For a specific CUDA or
ROCm build, reinstall PyTorch using the selector at
[pytorch.org/get-started/locally](https://pytorch.org/get-started/locally/).
For example, for AMD GPUs with ROCm:
```bash
pip uninstall torch torchvision torchaudio
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm6.2
```

4. Verify GPU support:
```python
import torch
print(torch.__version__)  # PyTorch version
print(torch.cuda.is_available())  # Should return True for NVIDIA
print(torch.backends.mps.is_available())  # Should return True for Apple Silicon
print(torch.version.hip)  # Should print ROCm version for AMD
```

### 🐳 Docker

A CPU-only image can be built from the included `Dockerfile`:

```bash
docker build -t pdf2epub .
```

Run it with your PDFs mounted at `/data` and a model cache volume (marker-pdf
downloads its models on first run):

```bash
docker run -it --rm \
  -v "$(pwd)":/data \
  -v pdf2epub-models:/models \
  pdf2epub input.pdf
```

`-it` is required because metadata is prompted interactively.

## 🚀 Usage

### Basic Usage

Convert a single PDF file:
```bash
pdf2epub input.pdf
```

Convert all PDFs in a directory:
```bash
pdf2epub input_directory/
```

Before converting, `pdf2epub` prompts for metadata (title, author, language,
and so on; press Enter to accept each default). Title, author and date default to
the values stored in the PDF, if it has them. It therefore needs a terminal —
run it non-interactively and it will fail with `EOFError`.

### Advanced Options

```bash
pdf2epub [input_path] [options]

Options:
  --max-pages INT          Maximum number of pages to process
  --start-page INT         Page number to start from
```

If `input_path` is omitted, all PDFs in `./input/` are processed.

### Examples

Process a specific range of pages:
```bash
pdf2epub book.pdf --start-page 10 --max-pages 50
```

### Output

Each EPUB is written next to its PDF, under the same name:

```
books/
├── document_name.pdf
└── document_name.epub
```

## 🤝 Contributing

Contributions are welcome! Here's how you can help:

1. Fork the repository
2. Create a new branch for your feature
3. Commit your changes
4. Push to your branch
5. Create a Pull Request

Please ensure your code follows the existing style and includes appropriate tests.

### Development Setup

1. Clone the repository:
```bash
git clone https://github.com/bytehexe/pdf2epub.git
cd pdf2epub
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows
```

3. Install the project in editable mode:
```bash
pip install -e .
```

With [hatch](https://hatch.pypa.io/), run the tests with `hatch test`.

The console script is defined as `pdf2epub.cli:main`. To run the CLI from a
source checkout without installing the entry point, use
`python -m pdf2epub.cli`.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🐛 Known Issues

- Some image embedding might need manual adjustment
- Some complex mathematical equations might not be perfectly converted
- Certain PDF layouts with multiple columns may require manual adjustment
- Font detection might be imperfect in some cases

## 🙏 Acknowledgments

This project builds upon several excellent open-source libraries:
- [marker-pdf](https://github.com/VikParuchuri/marker) for PDF processing
- [mark2epub](https://github.com/AlexPof/mark2epub) for markdown conversion
- [PyTorch](https://pytorch.org/) for GPU acceleration
- [Transformers](https://huggingface.co/transformers) for advanced text processing
