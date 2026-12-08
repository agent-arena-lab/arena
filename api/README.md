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

## KI-Toolbox (TU Braunschweig)

Mit `--base-url https://ki-toolbox.tu-braunschweig.de` nutzt `run.py` die Toolbox-API (`POST /api/v1/chat/send`,
Key per `Bearer`, aus `--api-key`, `ARENA_API_KEY` oder `API_KEY`). Modelle wie dort gelistet, z. B. `o3`,
`gpt-4.1`, `gpt-6-luna`.

```bash
python3 api/run.py --base-url https://ki-toolbox.tu-braunschweig.de --model o3 --model gpt-4.1 --config pretest --parallel 3
```

Die API kennt weder Nachrichtenliste noch Tools. Deshalb pro Anfrage: Systemprompt plus Tool-Beschreibung als
`customInstructions`, der ganze Verlauf als Text in `prompt` (`thread=null`, zustandslos), Tool-Calls als
`<tool_call>{…}</tool_call>` im Antworttext. Kein Thinking, kein Sampling, kein Seed. Jede Anfrage legt in der
Toolbox einen Chat an (nach 14 Tagen gelöscht). Die Toolbox drosselt ab ca. 8–10 gleichzeitigen Anfragen;
`--max-concurrent` (Standard 6) begrenzt sie über alle Modelle.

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
