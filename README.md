# ManaPool Catalogue Editor

> **This repository is archived.** I no longer maintain this version. You can still read, fork and use the code under the MIT License.

Desktop app for viewing and editing **Manapool** CSV inventory files before upload. Built with **PySide6** (Qt) and **pandas**.

## Requirements

- Python 3.10+ (3.14 works)
- Dependencies listed in `requirements.txt`

## Setup

### Windows

1. Create a venv (from the repo root):

   ```bat
   python -m venv .venv
   ```

2. Activate it:

   - **PowerShell:** `.\.venv\Scripts\Activate.ps1` If execution policy blocks this: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
   - **Command Prompt:** `.\.venv\Scripts\activate.bat`

3. Install dependencies:

   ```bat
   pip install -r requirements.txt
   ```

### macOS / Linux

1. Create a venv:

   ```bash
   python3 -m venv .venv
   ```

2. Activate it:

   ```bash
   source .venv/bin/activate
   ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

## Run

From the repo root (with the venv activated):

```bat
python run_catalogue_editor.py
```

On macOS / Linux, use `python3` if needed:

```bash
python3 run_catalogue_editor.py
```

**Alternative:** `python src/main.py` from the repo root, or `cd src` then `python main.py`.

## Project layout

| Path | Role |
|------|------|
| `run_catalogue_editor.py` | Run from repo root (sets `sys.path`, then starts the app) |
| `src/main.py` | Application entry point and main window |
| `src/pandas_model.py` | Table model backed by a DataFrame |
| `src/filter_*.py` | Filter UI and rule evaluation |
| `src/column_options.py` | Column metadata and choices |

## License

[MIT](LICENSE)
