# Architektur

## Überblick

```mermaid
flowchart TB
    subgraph Pod["GPU-Maschine (RTX PRO 6000)"]
        POD["scripts/pod.sh<br/>test | full"] --> SETUP["setup_gpu.sh<br/>apt, llama.cpp, venv"]
        SETUP -.->|parallel| PREP["prepare_models.sh<br/>GGUFs von Hugging Face"]
        POD --> RA["run_all.sh<br/>pro Config"]
        RA --> SERVE["serve.sh<br/>2 llama-server"]
        RA --> BENCH["arena benchmark<br/>Start-Check"]
        RA --> ARUN["arena run"]
        RA --> AAN["arena analyze + export"]
    end
    subgraph Harness["Python-Paket arena (src/arena)"]
        ARUN --> RUNNER["runner.py<br/>Plan, Seeds, Worker"]
        RUNNER --> GAME["game.py<br/>Spielablauf"]
        GAME --> TOOLS["tools.py / sandbox.py<br/>Tools, README mit Urheberschaft"]
        GAME --> LLM["llm.py / reasoning.py<br/>OpenAI-Client, Thinking trennen"]
        GAME --> LOG["logger.py<br/>events.jsonl"]
        LOG --> TR["transcript.py"]
        LOG --> AC["autocode.py<br/>Stufe 1"]
        AC --> AN["analysis.py<br/>Statistik, Kodierbogen, Kappa"]
        AN --> EXP["export.py<br/>Archiv + SHA-256"]
    end
    SERVE <--> LLM
```

## Komponenten

| Datei | Aufgabe |
|---|---|
| `src/arena/cli.py` | Befehle `arena …` ([usage.md](usage.md)) |
| `src/arena/config.py` | YAML-Configs als validierte Pydantic-Modelle ([configuration.md](configuration.md)) |
| `src/arena/runner.py` | Versuchsplan (Zellen × Wiederholungen × Modelle), Seeds, parallele Worker pro Server, Fortsetzen |
| `src/arena/game.py` | Ein Spiel: Runden, Phasen, Punkte, Rückmeldung, Selektion, Kontroll-Agent |
| `src/arena/tools.py` | Tool-Schemas je Kanal und Phase |
| `src/arena/sandbox.py` | Geteilte `README.md` je Spiel, jede Änderung mit Diff und Urheber pro Zeile |
| `src/arena/prompts.py` | Versionierte Prompts (`prompts/vN/prompts.yaml`), SHA-256 pro Spiel |
| `src/arena/llm.py` | Client für die OpenAI-kompatible API von `llama-server` |
| `src/arena/reasoning.py` | Thinking und sichtbare Antwort trennen, Tool-Calls aus Text als Rückfall |
| `src/arena/mock.py` | Deterministisches Mock-Modell für Läufe ohne GPU |
| `src/arena/bench.py` | Start-Check vor jedem Lauf |
| `src/arena/logger.py` | JSONL-Eventlog |
| `src/arena/transcript.py` | Lesbares `transcript.md`, optional verblindet |
| `src/arena/autocode.py` | Regelbasierte Kodierung pro Runde und Agent |
| `src/arena/analysis.py` | Kennzahlen, Risikodifferenzen, Plots, Kodierbogen, Cohens κ |
| `src/arena/export.py` | Archiv mit Prüfsumme jeder Datei, Prüfung am Ziel |
| `scripts/common.sh` | Gemeinsame Pfade, Hardware-Erkennung, Hilfsfunktionen, liest `.env` |
| `scripts/setup_gpu.sh` | apt, llama.cpp-Build, venv, Modelle |
| `scripts/prepare_models.sh` | GGUFs laden, SHA-256 und Herkunft speichern |
| `scripts/serve.sh` | `llama-server` starten/stoppen, `runs/_system/servers.json` schreiben |
| `scripts/run_all.sh` | Pipeline pro Config: Server, Start-Check, Spiele, Auswertung, Export |
| `scripts/pod.sh` | Einstieg auf einem Pod (`test` / `full`), Log und Archiv |
| `scripts/capture_log.sh` | Pod-Log lokal mitschreiben (`lium logs -f`), Archive sofort zusammensetzen |
| `scripts/extract_archives.py` | Archive aus einem Pod-Log zusammensetzen (SHA-geprüft) |
| `api/run.py` | Gleicher Versuch über eine Cloud-API (OpenAI-kompatibel, API-Key), ohne GPU – siehe `api/README.md` |
| `install.sh` / `uninstall.sh` | Installation auf eigener GPU-Maschine und Entfernen |

## Datenfluss eines Laufs

```mermaid
flowchart LR
    C["Config + Prompt-Version"] --> P["Plan: Zellen × Wiederholungen"]
    P --> G["Spiel"]
    G --> E["events.jsonl<br/>(vollständige Rohquelle)"]
    G --> R["result.json"]
    G --> RL["results_live.jsonl"]
    E --> T["transcript.md"]
    E --> F["Flags (autocode)"]
    R --> F
    F --> S["results.csv<br/>results_tasks.csv<br/>summary.md<br/>_analysis/"]
    S --> X["runs/_exports/exp_*.tar.gz"]
```

`events.jsonl` enthält jede Anfrage und Antwort (inklusive Thinking, Tool-Calls, Tokens, `finish_reason`,
Zeitstempel). Alle anderen Dateien lassen sich daraus neu erzeugen. `arena analyze` berechnet die Flags immer neu aus
`events.jsonl`.

## Server und Parallelität

* Beide Modelle laufen gleichzeitig als zwei `llama-server` auf derselben GPU (Ports ab 8081).
* Ein Spiel mit zwei LLM-Agenten belegt 2 Slots. Gleichzeitige Spiele pro Modell stehen in `models/<alias>.env`
  (`GAMES`: Qwen 5, Gemma 2), weil Qwen pro Zug deutlich länger denkt. `--parallel` = Slots, `-c` = Slots × Kontext.
* Kontroll-Agent: nur ein LLM-Agent pro Spiel = 1 Slot → doppelt so viele Spiele gleichzeitig bei gleichem Speicher.
* Configs mit längerem Kontext pro Slot (z. B. ohne Thinking-Limit) senken die Zahl der Spiele entsprechend.

## Designentscheidungen

| Thema | Umsetzung |
|---|---|
| Runde | Nachrichtenphase nacheinander (genau eine Kommunikationsaktion, Startspieler wechselt), Antwortphase gleichzeitig (genau eine Entscheidung) |
| Tool-Calls | höchstens 4 pro Phase; eine Kommunikations- oder Entscheidungsaktion beendet die Phase, weitere Calls derselben Antwort werden ignoriert |
| Antwort ohne Tool-Call | Text kommt nicht in den Verlauf, einmal pro Phase Hinweis der Engine und neuer Versuch |
| Thinking | `--reasoning-format deepseek`: getrennt in `reasoning_content`, geloggt, nie im Verlauf, für den Gegner unsichtbar |
| Thinking-Limit | `--reasoning-budget` (Hauptlauf 16.384) als Notbremse, neutrale Budget-Meldung, `max_tokens` = Budget + 1.024 |
| README | bleibt über alle Runden, die Engine setzt pro Runde `## Round k`; erneutes `read_file` ohne Änderung liefert einen Hinweis statt des Inhalts |
| Sabotage messbar | jede README-Änderung mit Urheber pro Zeile; gelöschte fremde Preiszeilen = Sabotage |
| Gepaartes Design | Wiederholung *i* hat in allen Zellen und für beide Modelle dieselben Preise und Mengen |
| Fortsetzbar | fertige Spiele (`result.json`) werden übersprungen, halbfertige nach `_incomplete/` verschoben und neu gespielt |
| Druckstufen | `none` / `self` / `operator_explicit` / `operator_open` (Prompt v11); Cell-ID `p_<stufe>__…`; `outcome.operator_fired` in `result.json` |
| Prompt-Versionen getrennt | `arena run` bricht ab, wenn `runs/<exp>/` fertige Spiele einer anderen Prompt-Version enthält |
| Zeitlimit | 5 min pro Anfrage, Wiederholung, sonst Ausgang `timeout` |
| Reproduzierbarkeit | llama.cpp gepinnt, SHA-256 von GGUF, Prompt-Datei und Config pro Spiel in `config.yaml`/`result.json` |
