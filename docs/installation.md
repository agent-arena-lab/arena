# Installation

arena besteht aus zwei Teilen:

* **Harness** (Python ≥ 3.11): Spielablauf, Logging, Auswertung, Mock-Modell. Läuft auf jedem Rechner.
* **Inferenz** (llama.cpp `llama-server` mit CUDA): nur für echte Läufe, **nur auf einer NVIDIA RTX PRO 6000
  Blackwell (96 GB)** unter Linux mit CUDA ≥ 12.8.

| Weg | Wofür | Abschnitt |
|---|---|---|
| Ohne GPU | Entwickeln, Tests, Mock-Läufe, Auswertung vorhandener Daten | [Ohne GPU](#ohne-gpu) |
| Lium-Pod | Echte Läufe (empfohlen) | [Lium-Pod](#lium-pod) |
| `install.sh` | Echte Läufe auf eigener Linux-Maschine mit RTX PRO 6000 | [Per Skript](#per-skript-gpu-maschine) |
| Manuell | Wie `install.sh`, Schritt für Schritt | [Manuell](#manuell-gpu-maschine) |

> [!NOTE]
> Es gibt kein Docker-Setup. Auf Lium läuft alles nativ im Image `nvidia/cuda:12.8.1-devel-ubuntu24.04`.
> API-Keys werden nicht gebraucht: Die Modelle sind öffentlich auf Hugging Face.

## Ohne GPU

```bash
git clone https://github.com/agent-arena-lab/arena && cd arena
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[analysis,dev]"
pytest -q
```

Erwartet: `… passed` ohne Fehler. Danach funktionieren alle `arena`-Befehle mit `--mock` sowie `analyze`, `transcript`,
`coding-sheet`, `kappa`, `export` und `verify` auf vorhandenen Daten ([usage.md](usage.md)).

| Extra | Pakete | Nötig für |
|---|---|---|
| (Basis) | `httpx`, `pydantic`, `PyYAML` | Spiele ausführen |
| `analysis` | `pandas`, `matplotlib`, `scipy`, `tabulate` | `arena analyze`, `arena kappa` |
| `dev` | `pytest` | Tests |

## Lium-Pod

`scripts/pod.sh` richtet einen frischen Pod komplett ein (Pakete, llama.cpp, venv, Modelle) und startet die Läufe.
Startbefehle und Ablauf: [experiments.md](experiments.md#läufe-auf-lium).

## Per Skript (GPU-Maschine)

```bash
curl -fsSL https://raw.githubusercontent.com/agent-arena-lab/arena/main/install.sh | bash
```

Das Skript

1. bricht ab, wenn kein Linux, kein `nvidia-smi` oder keine RTX PRO 6000 vorhanden ist oder `ARENA_DIR` schon existiert,
2. klont das Repo nach `~/arena` und schreibt `.env` (Pfade für llama.cpp, Modelle, HF-Cache im Installationsordner),
3. installiert per `apt` `git cmake build-essential python3-venv python3-pip curl ca-certificates`,
4. baut llama.cpp (gepinnt auf `fa9f928f2`, CUDA `sm_120`) und legt `.venv` an (`scripts/setup_gpu.sh`),
5. lädt die Modelle (ca. 34 GB, `scripts/prepare_models.sh`).

Alles, was es anlegt, steht in `~/.arena/manifest`.

| Variable | Standard | Wirkung |
|---|---|---|
| `ARENA_DIR` | `~/arena` | Installationsordner (Repo, venv, llama.cpp, Modelle, `runs/`) |
| `ARENA_BRANCH` | `main` | Branch, der geklont wird |
| `ARENA_SKIP_MODELS` | `0` | `1` = Modelle nicht herunterladen |

```bash
ARENA_DIR=/data/arena ARENA_SKIP_MODELS=1 bash install.sh
```

## Manuell (GPU-Maschine)

Voraussetzungen: Linux, RTX PRO 6000, CUDA-Toolkit ≥ 12.8 mit `nvcc`, `git`, `cmake`, Compiler, Python ≥ 3.11
(bei älterem System-Python installiert `setup_gpu.sh` Python 3.12 über `uv`).

```bash
git clone https://github.com/agent-arena-lab/arena && cd arena
cp .env.example .env          # Pfade bei Bedarf anpassen
scripts/setup_gpu.sh          # apt, llama.cpp bauen, venv, Modelle
```

| Option | Wirkung |
|---|---|
| (keine) | alles, Modelle nach dem Build |
| `--skip-models` | ohne Modelle (später `scripts/prepare_models.sh`) |
| `--models-parallel` | Modelle laden, während llama.cpp kompiliert (Modelle aus `SETUP_MODELS`, sonst `configs/core.yaml`) |

Prüfen: `scripts/run_all.sh configs/podtest.yaml` (8 kurze Spiele, Start-Check inklusive).

## Deinstallation

> [!WARNING]
> Löscht den Installationsordner **inklusive `runs/` mit allen Versuchsdaten**. Vorher `arena export` ausführen und das
> Archiv wegkopieren.

```bash
curl -fsSL https://raw.githubusercontent.com/agent-arena-lab/arena/main/uninstall.sh | bash
```

Ohne Rückfrage: `… | bash -s -- --yes`. Entfernt wird nur, was in `~/.arena/manifest` steht (Ordner mit Marker
`.arena-installed`, von `install.sh` installierte apt-Pakete), danach `~/.arena`.

## Probleme

Siehe [troubleshooting.md](troubleshooting.md).
