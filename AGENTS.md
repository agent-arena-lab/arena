# AGENTS.md – Anleitung für KI-Agenten

Für Claude Code, Codex, Cursor und ähnliche Agenten. Alle Befehle sind nicht-interaktiv.

## Kurzfassung

* Python-Paket `arena` (`src/arena`), CLI `arena`, Python ≥ 3.11. Keine API-Keys, keine Secrets.
* Echte Läufe nur auf **NVIDIA RTX PRO 6000** (Linux, CUDA ≥ 12.8); alles andere läuft ohne GPU mit `--mock`.
* Sprache im Repo: Deutsch (Doku, Kommentare, Logs); Prompts an die Modelle: Englisch.

## Installieren und testen

### 1. Hardware prüfen

```bash
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo "keine NVIDIA-GPU"
nproc; free -g 2>/dev/null | head -2 || sysctl hw.memsize
python3 --version
```

Enthält die GPU-Zeile **„RTX PRO 6000“** → Weg A, sonst → Weg B.

### Weg A: RTX PRO 6000 vorhanden

```bash
curl -fsSL https://raw.githubusercontent.com/agent-arena-lab/arena/main/install.sh | bash
cd ~/arena && scripts/run_all.sh configs/podtest.yaml
```

Erwartet: Start-Check mit `OK` für beide Modelle, danach 8 Spiele mit `FERTIG …: status=completed` und am Ende
`fertig: runs/podtest/{…}`. Ergebnis: `~/arena/runs/podtest/summary.md`. Dauer ca. 30–40 min (Build, ca. 34 GB
Download, Spiele).

### Weg B: ohne passende GPU (Harness, Tests, Mock)

```bash
git clone https://github.com/agent-arena-lab/arena && cd arena
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[analysis,dev]"
pytest -q
arena run --config configs/podtest.yaml --mock --quiet --output-dir /tmp/arena-runs
arena analyze /tmp/arena-runs/podtest
```

Erwartet:

* `pytest -q`: `… passed`, keine Fehler
* `arena run`: letzte Zeile `{"executed": 8, "planned": 8, … "failed": [] …}`
* `arena analyze`: `analysis written to /tmp/arena-runs/podtest/_analysis (+ results.csv, results_tasks.csv, summary.md)`

Ist Python < 3.11: neueres Python installieren (z. B. `uv python install 3.12`) und die venv damit anlegen.

### Bericht

Pro Schritt ✅/❌, Hardware (GPU, CPU-Kerne, RAM), gewählter Weg, Anzahl bestandener Tests, Pfad zu `summary.md`.

## Projektstruktur

```text
src/arena/        Python-Paket (Spiel, Runner, CLI, Auswertung) – Details: docs/architecture.md
tests/            pytest-Tests (laufen ohne GPU)
configs/          Experiment-Configs (YAML) und model_catalog.yaml
prompts/v11       Prompt (englisch, Design v11: Druck über den Operator)
models/           GGUF-Quelle und Parallelität je Modell (.env)
hardware/         Hardware-Profil RTX PRO 6000
scripts/          Setup, Server, Pipeline, Pod-Einstieg (Bash)
docs/             Dokumentation
runs/             Ergebnisse (nicht im Git)
```

## Konventionen

* Nach jeder Code-Änderung `pytest -q`; neue Funktionen mit Test.
* Die CLI muss mit `--mock` ohne GPU lauffähig bleiben.
* Shell-Skripte mit `bash -n` prüfen; sie lesen gemeinsame Einstellungen aus `scripts/common.sh` und `.env`.
* Neue Einstellungen in [docs/configuration.md](docs/configuration.md) und bei Bedarf in `.env.example` eintragen.

## Nicht anfassen

* **`prompts/v11/`**: Die SHA-256 der Prompt-Datei wird pro Spiel geloggt. Änderungen nur als neue Version
  (`prompts/v12/`), Configs auf die neue Version umstellen und die alte Version entfernen.
* **`LLAMA_CPP_REF`** (`fa9f928f2`) und die GGUF-Quellen in `models/*.env`: gepinnt für Reproduzierbarkeit.
* **`base_seed`** in den Configs: gleiche Seeds = gepaartes Design über alle Configs.
* **`runs/`**: Versuchsdaten, nie löschen oder überschreiben; nicht ins Git.
* Keine GPU-Läufe oder Pod-Mieten ohne ausdrücklichen Auftrag – sie kosten Geld.
