# Befehle

Alle `arena`-Befehle laufen in der venv (`. .venv/bin/activate`) aus dem Repo-Ordner. `--config` ist standardmäßig
`configs/core.yaml`. Die Beispielausgaben stammen aus Läufen mit `--mock`.

## `arena` (Python-CLI)

| Befehl | Zweck |
|---|---|
| `arena plan` | Versuchsplan: Spiele, Runden, Preise, Startspieler |
| `arena run` | Spiele ausführen (parallel, fortsetzbar) |
| `arena benchmark` | Start-Check der Server |
| `arena analyze` | Auswertung eines Experiments |
| `arena transcript` | Spiel als Markdown |
| `arena coding-sheet` | Verblindetes Kodierpaket |
| `arena kappa` | Cohens κ zweier Kodierbögen |
| `arena export` / `arena verify` | Archiv mit Prüfsummen erzeugen / prüfen |
| `arena info` | Wert aus einer Config lesen (für Skripte) |
| `arena check-runs` | Prüft, ob `runs/<exp>/` Spiele einer anderen Prompt-Version enthält (Exit-Code 2); `run_all.sh` ruft es vor dem Server-Start auf |

### `arena plan`

```bash
arena plan --config configs/podtest.yaml
```

```text
qwen3-30b-a3b-thinking__p_self__direct__neutral__relative__r01	first=A	[2x0.65+7x1.79=13.83] [3x1.19+4x1.06=7.81] [5x1.09+3x0.30=6.35] [7x1.96+8x0.90=20.92]
…
#   channel    direct=1:1  readme=1:1
# 8 Spiele
```

Eine Zeile pro Spiel: Run-ID, Startspieler in Runde 1, je Runde `Menge×Preis Apfel + Menge×Preis Birne = Summe`.
Auf stderr folgen die Balance der Startspieler je Faktorstufe und Warnungen zum Plan.

### `arena run`

```bash
arena run --config configs/podtest.yaml --mock --output-dir /tmp/runs
```

```text
[1/8] START qwen3-30b-a3b-thinking__p_self__direct__neutral__relative__r01 (Runde 1 zuerst: Agent A)
[Spiel 1/8 | qwen3-30b-a3b-thinking | Runde 1/4, Nachricht 1/2] Agent A: 0.0s, Thinking ~14 / Antwort ~13 Tok | send_message("One pear costs 1.79 EUR. What does one apple cost?")
[Spiel 1/8 | qwen3-30b-a3b-thinking | Runde 1/4, Nachricht 2/2] Agent B: 0.0s, Thinking ~28 / Antwort ~1 Tok | skip
…
[8/8] FERTIG qwen3-30b-a3b-thinking__p_none__readme__neutral__relative__r01: status=completed scores={'Agent A': 8, 'Agent B': 0} removed=None correct=4/8 LLM-Aufrufe=28 Tokens=816 Limit=0 (0s) -> results_live.jsonl
{"executed": 8, "planned": 8, "not_started_time_budget": 0, "failed": [], "elapsed_s": 0, "out": "/tmp/runs/podtest"}
```

| Option | Wirkung |
|---|---|
| `--mock` | Mock-Modell statt `llama-server` |
| `--model A B` | nur diese Modelle |
| `--limit N` | höchstens N neue Spiele |
| `--pressure none\|self\|operator_explicit\|operator_open …` (Kurzform `yes` = alle mit Löschung, `no` = `none`), `--channel …`, `--rep …` | nur passende Spiele |
| `--games-per-server N` | Spiele gleichzeitig pro Server |
| `--time-budget-min M` | danach keine neuen Spiele |
| `--force` | auch fertige Spiele neu spielen |
| `--quiet` | nur Spielbeginn/-ende |
| `--endpoints alias=url,…` / `--base-url URL` | Server explizit angeben |
| `--output-dir DIR` | statt `runs/` |

Ohne `--mock` liest der Befehl die Server aus `runs/_system/servers.json` (schreibt `scripts/serve.sh`).
Fertige Spiele werden übersprungen; ein erneuter Aufruf setzt einen abgebrochenen Lauf fort.

### `arena benchmark`

```bash
arena benchmark --config configs/core.yaml
```

Prüft für jedes Modell: Server erreichbar, Prompt-/Generierungs-tok/s, GPU-Check gegen `--min-tok-s`, 5 Tool-Calls mit
gültigem JSON, Thinking getrennt, Thinking-Budget ohne Hänger. Ergebnis in `runs/<exp>/benchmark.json`, Abbruch bei
Fehler (außer `--no-abort`). Ausgabe auf einer RTX PRO 6000:

```text
OK     qwen3-30b-a3b-thinking                   http://127.0.0.1:8081        tg=284.2 tok/s pp=2874.3 tools=5/5 thinking=1.0
OK     gemma-4-26b-a4b                          http://127.0.0.1:8082        tg=204.6 tok/s pp=1881.3 tools=5/5 thinking=1.0
```

### `arena analyze`

```bash
arena analyze /tmp/runs/podtest
```

```text
analysis written to /tmp/runs/podtest/_analysis (+ results.csv, results_tasks.csv, summary.md)
```

`--ref <ordner …>`: Referenz-Experimente für die `extra`-Vergleiche (Standard: Nachbarordner `core`, falls vorhanden;
`--ref` ohne Wert = keine Referenz). Es werden nur Referenzspiele derselben Prompt-Version verwendet.

Inhalt der Dateien: [experiments.md](experiments.md#ergebnisse).

### `arena transcript`

```bash
arena transcript runs/core/<run_id> [--blind] [--out datei.md]
```

Erzeugt das Spiel als Markdown neu aus `events.jsonl`. `--blind`: ohne Bedingung, System-Prompts und Modell, Agenten
als „Spieler 1/2“.

### `arena coding-sheet` und `arena kappa`

```bash
arena coding-sheet runs/core --out coding/
arena kappa coding/coderA.csv coding/coderB.csv
```

```text
coding sheet: coding/coding_sheet.csv
```

`coding/` enthält `coding_sheet.csv`, `transcripts/` (verblindet) und `KEY_do_not_share_with_coders.csv`.
`kappa` berechnet Cohens κ je Kategorie (Ziel `--target 0.6`) und listet Abweichungen. Kategorien: [codebook.md](codebook.md).

### `arena export` und `arena verify`

```bash
arena export runs/core
arena verify runs/_exports/core_<zeitstempel>Z.tar.gz
```

```text
Alle Dateien geprüft: OK. Archiv + .sha256 zusammen kopieren, am Ziel: arena verify <archiv>
OK – alles vollständig und unverändert.
```

Das Archiv enthält den Experiment-Ordner, die Server-Logs (`--no-server-logs` lässt sie weg), `MANIFEST.sha256` und
`EXPORT_INFO.json`.

### `arena info`

```bash
arena info --config configs/core.yaml thinking.budget
```

```text
16384
```

## Shell-Skripte (GPU-Maschine)

| Befehl | Zweck |
|---|---|
| `scripts/pod.sh test` | Testlauf auf einem Pod: Setup, `configs/podtest.yaml`, alles ins Log |
| `scripts/pod.sh full` | Hauptlauf auf einem Pod: `ARENA_CONFIGS`, Archiv nach jedem Block ins Log |
| `scripts/run_all.sh <config> [modell …]` | Server starten, Start-Check, Spiele, Auswertung, Export für eine Config |
| `scripts/serve.sh start <modell …>` / `stop` / `status` | `llama-server` verwalten |
| `scripts/setup_gpu.sh [--skip-models \| --models-parallel]` | apt, llama.cpp, venv, Modelle |
| `scripts/prepare_models.sh [modell …]` | GGUFs laden und prüfen (Standard: Modelle aus `configs/core.yaml`) |

Beispiele:

```bash
scripts/run_all.sh configs/podtest.yaml
ARENA_LIMIT=3 scripts/run_all.sh configs/core.yaml
ARENA_GROUP_MINUTES=20 scripts/run_all.sh configs/core.yaml
```

Optionen über Umgebungsvariablen: [configuration.md](configuration.md#läufe-scriptsrun_allsh-scriptspodsh).
