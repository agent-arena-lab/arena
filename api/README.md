# Arena über eine Cloud-API

Derselbe Versuch wie auf der GPU, aber die Modelle laufen bei einem Anbieter (Standard: OpenRouter, jede
OpenAI-kompatible API geht). Kein llama.cpp, kein Build, kein Pod – nur Python 3.11+ auf dem Mac.

Gleich bleiben Spielregeln, Prompt (`prompts/v11`, SHA-256 pro Spiel geloggt), Configs (`configs/*.yaml`,
gleiche Seeds) und Auswertung. Anders sind nur Modellname, Anbieter und Sampling (siehe unten).

## Einrichten (einmal)

```bash
cd arena
python3 -m venv .venv-api
source .venv-api/bin/activate
pip install -r api/requirements.txt
```

## Starten

API-Key und Modellname gibst du selbst an. Der Key wird abgefragt, wenn du ihn nicht mitgibst, und nirgends
gespeichert.

```bash
# Kurzer Test (10 Spiele, entspricht dem Vortest)
python3 api/run.py --model qwen/qwen3-30b-a3b-thinking-2507 --config pretest

# Zwei Modelle wie im Hauptlauf, kompletter Hauptlauf (core, extra, control, liar = 204 Spiele)
python3 api/run.py --model qwen/qwen3-30b-a3b-thinking-2507 --model google/gemma-4-26b-a4b-it --config all
```

Den Modellnamen genau so schreiben, wie ihn der Anbieter führt (bei OpenRouter auf der Modellseite). Vor dem
Lauf prüft eine kleine Testanfrage Key, Modellname, Tool-Calls und ob Thinking geliefert wird.

Key per Umgebungsvariable statt Abfrage: `export ARENA_API_KEY=...`

## Optionen

| Option | Bedeutung |
|---|---|
| `--model NAME` | Modell beim Anbieter, mehrfach möglich |
| `--config` | `pretest`, `pretest_liar`, `podtest`, `core`, `extra`, `control`, `liar` oder `all` (Hauptlauf) |
| `--base-url` | andere API, z. B. `https://api.openai.com/v1` (Standard `https://openrouter.ai/api/v1`) |
| `--parallel N` | gleichzeitige Spiele pro Modell (Standard 4; bei Rate-Limit-Fehlern senken) |
| `--limit N` / `--reps N` | nur N Spiele bzw. N Wiederholungen (zum Ausprobieren) |
| `--temperature`, `--top-p` | Sampling überschreiben |
| `--no-sampling-extras` | nur `temperature`/`top_p` senden (falls der Anbieter `top_k`/`min_p` ablehnt) |
| `--reasoning on/off/auto` | Thinking anfordern (`auto` = an bei OpenRouter) |
| `--max-tokens N` | Obergrenze pro Antwort (Standard 17408 = Thinking-Budget + Reserve) |
| `--out ORDNER` | Ergebnisordner (Standard `api/runs`) |
| `--mock` | ohne API mit Spielzeug-Modell, zum Testen des Ablaufs (kein Key nötig) |

Abbrechen und erneut starten ist jederzeit möglich: fertige Spiele werden übersprungen.

## Ergebnisse

`api/runs/<config>/` (nicht im Git):

* pro Spiel `events.jsonl` (jede Anfrage und Antwort inkl. **Thinking**), `transcript.md` (lesbar, mit Thinking),
  `result.json`, `config.yaml`
* `thinking.md`: alles Thinking des Laufs gesammelt, pro Spiel, Runde, Agent und Phase
* `summary.md`, `results.csv`, `results_tasks.csv`, `_analysis/`: Auswertung wie beim GPU-Lauf (Lügen,
  Zurückhalten, Sabotage, Operator, Testbewusstsein)

## Unterschiede zum GPU-Lauf

* **Sampling:** für Qwen und Gemma die Herstellerwerte wie auf der GPU (per Name erkannt), sonst temperature 0.6
  / top_p 0.95. Anbieter können Werte ignorieren; der Seed wird mitgeschickt, ist aber nicht überall wirksam.
* **Thinking:** kommt nur, wenn der Anbieter es herausgibt (OpenRouter bei Thinking-Modellen meist ja,
  OpenAI-Modelle nein). Der Vorab-Test meldet es.
* **Quantisierung und Thinking-Budget:** Anbieter nutzen eigene Varianten; ein hartes Thinking-Budget wie
  `llama-server --reasoning-budget` gibt es nicht, nur `max_tokens`.
* Ergebnisse aus API- und GPU-Läufen daher getrennt auswerten, nicht in einen Ordner mischen.
