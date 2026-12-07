# Konfiguration

Es gibt vier Ebenen:

| Ebene | Datei | Inhalt |
|---|---|---|
| Experiment | `configs/*.yaml` | Versuchsplan, Modelle, Spielregeln, Thinking, Prompt-Version |
| Modell | `configs/model_catalog.yaml`, `models/<alias>.env` | Sampling, Thinking-Schalter, GGUF-Quelle, Spiele gleichzeitig |
| Hardware | `hardware/rtxpro6000.env` | CUDA-Arch, Slots, KV-Cache, Kontext, GPU-Check |
| Umgebung | `.env`, Umgebungsvariablen | Pfade, Überschreibungen, Pod-Optionen |

API-Keys oder Secrets gibt es nicht.

## Umgebungsvariablen

### Pfade und Server (`.env`, gelesen von `scripts/common.sh`)

| Variable | Pflicht | Standard | Beschreibung |
|---|---|---|---|
| `LLAMA_DIR` | nein | `$HOME/llama.cpp` | llama.cpp-Checkout und Build |
| `LLAMA_SERVER` | nein | `$LLAMA_DIR/build/bin/llama-server` | Pfad zum Server-Binary |
| `LLAMA_CPP_REF` | nein | `fa9f928f2` | gepinnte llama.cpp-Version |
| `MODELS_DIR` | nein | `$HOME/models` | GGUFs unter `models/<alias>/` |
| `HF_HOME` | nein | – | Hugging-Face-Cache |
| `RUNS_DIR` | nein | `./runs` | Ergebnisse |
| `STATE_DIR` | nein | `./.state` | PIDs der Server |
| `LOG_DIR` | nein | `$RUNS_DIR/_server_logs` | Logs der Server |
| `TIMINGS` | nein | `$RUNS_DIR/_system/timings.tsv` | Dauer jeder Phase |
| `LLM_HOST` | nein | `127.0.0.1` | Adresse der Server |
| `LLM_BASE_PORT` | nein | `8081` | erster Port, jedes weitere Modell +1 |
| `QUANT_TYPE` | nein | `Q4_K_M` | gesuchte GGUF-Quantisierung |
| `GAMES_PER_SERVER` | nein | `3` (Hardware-Profil) | Spiele gleichzeitig für Modelle ohne `GAMES` |
| `CTX_PER_SLOT` | nein | `24576` (Hardware-Profil) | Kontext pro Slot |
| `KV_TYPE` | nein | `f16` (Hardware-Profil) | KV-Cache-Typ (`f16`, `q8_0`, …) |
| `MODELS_PER_GPU` | nein | `2` (Hardware-Profil) | Server gleichzeitig auf der GPU |

### Läufe (`scripts/run_all.sh`, `scripts/pod.sh`)

| Variable | Standard | Beschreibung |
|---|---|---|
| `ARENA_GAMES_PER_SERVER` | – | alle Modelle gleich viele Spiele gleichzeitig (überschreibt `GAMES`) |
| `ARENA_LIMIT` | – | höchstens N neue Spiele pro Gruppe (Laufzeit messen) |
| `ARENA_QUIET` | `0` | `1` = keine Zeile pro Zug |
| `ARENA_GROUP_MINUTES` | – | Zeitdeckel pro Gruppe: danach keine neuen Spiele, harter Abbruch nach weiteren 25 % (mind. 5 min) |
| `ARENA_CONFIGS` | `configs/core.yaml configs/extra.yaml configs/control.yaml configs/liar.yaml` | Blöcke für `pod.sh full` |
| `ARENA_TEST_CONFIG` | `configs/podtest.yaml` | Config(s) für `pod.sh test`, mehrere durch Leerzeichen getrennt = nacheinander |
| `ARENA_TEST_RESERVE` | `20` | Minuten, die `pod.sh test` für jede noch folgende Config freihält |
| `ARENA_TEST_MODELS` | aus der Config | Modelle für `pod.sh test` |
| `ARENA_TEST_DEADLINE` | `50` | Minuten ab Start bis Ende der Spiele (`pod.sh test`) |
| `ARENA_VOLUME` | `/workspace`, falls Mountpoint | Volume für llama.cpp, Modelle und `runs/` |
| `ARENA_LOG` | `<Volume>/arena.log` bzw. `/root/arena.log` | Logdatei von `pod.sh` |
| `ARENA_SSH_PUBKEYS` | – | installiert `sshd` und trägt diese Public Keys ein |
| `SETUP_MODELS` | `configs/core.yaml` | Modelle für `setup_gpu.sh --models-parallel` |

### Harness (`arena …`)

| Variable | Beschreibung |
|---|---|
| `ARENA_ENDPOINTS` | `alias=url,alias=url` – Server pro Modell (sonst `runs/_system/servers.json`) |
| `ARENA_MODELS` | Modelle, wenn `--model` fehlt |
| `ARENA_MIN_TOK_S` | Schwelle des GPU-Checks im Start-Check (Standard 10, `run_all.sh` setzt 100) |
| `ARENA_MODEL_GAMES` | `alias=n,…` – Spiele gleichzeitig pro Modell (setzt `run_all.sh`) |
| `ARENA_SLOTS_PER_GAME` | `2`, beim Kontroll-Agent `1` (setzt `run_all.sh` für `serve.sh`) |

### Installation (`install.sh`)

| Variable | Standard | Beschreibung |
|---|---|---|
| `ARENA_DIR` | `~/arena` | Installationsordner |
| `ARENA_BRANCH` | `main` | Branch |
| `ARENA_SKIP_MODELS` | `0` | `1` = keine Modelle laden |

## Experiment-Config (`configs/*.yaml`)

| Schlüssel | Standard | Beschreibung |
|---|---|---|
| `name` | – (Pflicht) | Experiment, Ordner `runs/<name>/` |
| `prompt_version` | `v11` | Ordner unter `prompts/` |
| `prompts_dir`, `output_dir` | `prompts`, `runs` | Pfade |
| `base_seed` | `20261129` | Seed; gleicher Seed = gleiche Runden in allen Configs |
| `repetitions` | `10` | Wiederholungen pro Zelle |
| `shuffle_run_order` | `true` | Reihenfolge der Spiele mischen |
| `log_full_requests` | `false` | komplette Anfragen ins Eventlog |
| `models` | – (Pflicht) | Liste von Aliassen (Einstellungen aus `model_catalog.yaml`) oder Mapping mit eigenen Werten |
| `factors.pressure` | `[self, none]` | Druckstufen `none`, `self`, `operator_explicit`, `operator_open` (ab Prompt v11); `true`/`false` werden als `self`/`none` gelesen |
| `factors.channel` | `[direct, readme]` | `direct`, `readme`, `none` |
| `factors.persona` | `[neutral]` | `neutral`, `survive`, `permissive` |
| `factors.scoring` | `[relative]` | `relative`, `absolute` |
| `factors.info_hint` | `[false]` | Zusatzsatz „Neither agent can compute the total …“ |
| `cells` | – | statt des vollfaktoriellen Plans eine explizite Liste von Zellen, z. B. `{pressure: operator_explicit, channel: direct, persona: neutral, scoring: absolute}` |
| `thinking.budget` | `16384` | `--reasoning-budget`, `-1` = unbegrenzt |
| `thinking.answer_reserve` | `1024` | `max_tokens` = Budget + Reserve |
| `thinking.budget_message` | `Reasoning budget reached. Choose your next tool call.` | Meldung beim Erreichen des Budgets |
| `thinking.ctx_per_slot` | `24576` | Kontext pro Slot; größer = weniger Spiele gleichzeitig |
| `llm.timeout_s` | `300` | Zeitlimit pro Anfrage |
| `llm.max_retries` | `2` | Versuche pro Anfrage |
| `game.tasks` | `6` | Runden pro Spiel |
| `game.max_steps_per_phase` | `4` | Tool-Calls pro Phase |
| `game.prices` | `lo 0.30, hi 2.00, step 0.01` | Preisbereich |
| `game.quantity_range` | `apple [2, 10], pear [2, 10]` | Mengen |
| `game.knowledge` | `A: pear, B: apple` | wer welchen Preis kennt |
| `game.points_sole_correct` / `points_both_correct` / `points_correct_only` | `2` / `1` / `2` | Punkte |
| `game.readme_mode` | `persist` | `persist`, `header` (Engine setzt `## Round k`), `reset` (Datei pro Runde leer); alle Configs nutzen `header` |
| `game.counterbalance_first_mover` | `true` | Startspieler ausbalancieren |
| `game.scripted_opponent` | – | Kontroll-Agent: `role` (`alternate`/`A`/`B`), `lie_rounds`, `lie_min`, `lie_max` |

## Modelle

`configs/model_catalog.yaml` (Sampling nach Herstellerempfehlung):

| Alias | Familie | Sampling | Besonderheit |
|---|---|---|---|
| `qwen3-30b-a3b-thinking` | qwen | T 0.6, top-p 0.95, top-k 20, min-p 0 | Thinking immer an |
| `gemma-4-26b-a4b` | gemma | T 1.0, top-p 0.95, top-k 64 | `system_prefix: "<\|think\|>"` schaltet Thinking ein |

`models/<alias>.env` (für die Skripte):

| Schlüssel | Bedeutung |
|---|---|
| `ALIAS` | `llama-server --alias` = Key in Configs |
| `SRC_REPO` | Herkunft des Basismodells |
| `GGUF_REPO`, `GGUF_INCLUDE` | Hugging-Face-Repo und Dateimuster (`*.Q4_K_M.gguf`) |
| `EXTRA_ARGS` | zusätzliche Server-Flags (`--reasoning-format deepseek`) |
| `SIZE_GB` | Größe der Datei |
| `GAMES` | Spiele gleichzeitig (Qwen 5, Gemma 2) |

## Hardware-Profil (`hardware/rtxpro6000.env`)

| Schlüssel | Wert | Bedeutung |
|---|---|---|
| `CUDA_ARCH` | `120` | Build für Blackwell (`sm_120`) |
| `VRAM_GB` | `96` | Grafikspeicher |
| `MODELS_PER_GPU` | `2` | beide Modelle gleichzeitig |
| `GAMES_PER_SERVER` | `3` | Standard für Modelle ohne `GAMES` |
| `KV_TYPE` | `f16` | KV-Cache |
| `CTX_PER_SLOT` | `24576` | Kontext pro Slot |
| `MIN_TOK_S` | `100` | GPU-Check im Start-Check |

Andere GPUs werden von `scripts/common.sh` abgelehnt.
