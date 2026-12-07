# Fehlerbehebung

## Installation und Setup

| Meldung / Symptom | Ursache | Lösung |
|---|---|---|
| `GPU '…' wird nicht unterstützt – arena läuft nur auf der RTX PRO 6000` | andere GPU | RTX PRO 6000 verwenden; ohne GPU nur Mock-Läufe ([installation.md](installation.md#ohne-gpu)) |
| `keine NVIDIA-GPU gefunden (nvidia-smi)` | kein Treiber / keine GPU | Treiber installieren bzw. GPU-Pod nehmen |
| `nvcc nicht gefunden` | Image ohne CUDA-Compiler | `devel`-Image nutzen, z. B. `nvidia/cuda:12.8.1-devel-ubuntu24.04` |
| `RTX PRO 6000 (sm_120) braucht CUDA >= 12.8` | CUDA zu alt | Image bzw. Toolkit mit CUDA ≥ 12.8 |
| `E: Sub-process /usr/bin/dpkg returned an error code (1)`, danach `has no installation candidate` | kaputte Paketlisten auf dem Pod | `setup_gpu.sh` repariert dpkg und versucht es bis zu 4×; scheitert es weiter, anderen Pod/Node nehmen |
| `Permission denied` beim Start eines Skripts | Ausführungsrecht fehlt | mit `bash scripts/…` starten; `pod.sh` setzt die Rechte der übrigen Skripte selbst |
| `… existiert bereits. Erst uninstall.sh ausführen oder ARENA_DIR=... setzen.` | `install.sh` installiert nur in einen neuen Ordner | `uninstall.sh` oder anderes `ARENA_DIR` |
| `Python … < 3.11 -> Python 3.12 über uv` | altes System-Python | kein Fehler: `setup_gpu.sh` holt Python 3.12 |
| `requires a different Python` bei `pip install` | Python < 3.11 | Python ≥ 3.11 verwenden |

## Modelle und Server

| Meldung / Symptom | Ursache | Lösung |
|---|---|---|
| `<modell>: Download fehlgeschlagen` | Netz / Hugging Face nicht erreichbar | erneut starten (3 Versuche eingebaut), Netz prüfen |
| `kein GGUF für <modell> in …` | Modell nicht geladen oder falscher `MODELS_DIR` | `scripts/prepare_models.sh <modell>`, `.env` prüfen |
| `llama-server für … beendet (OOM? …)` | Grafikspeicher reicht nicht | `GAMES` in `models/<alias>.env`, `ARENA_GAMES_PER_SERVER` oder `CTX_PER_SLOT` senken; Server-Log unter `runs/_server_logs/` |
| `llama-server … nach 7,5 min nicht bereit` | Laden hängt | Server-Log prüfen, GPU-Auslastung prüfen (`nvidia-smi`) |
| `llama.cpp … kennt --reasoning-budget nicht` | falscher Build | `LLAMA_CPP_REF` nicht überschreiben, Build-Ordner löschen und `setup_gpu.sh` erneut starten |
| `Start-Check fehlgeschlagen (runs/<exp>/benchmark.json)` | Server nicht erreichbar, zu langsam (< 100 tok/s) oder Tool-Calls kaputt | `benchmark.json` lesen; bei zu wenig tok/s läuft das Modell vermutlich nicht auf der GPU |
| `llama-server at … serves …, but the run needs '…'` | `--alias` passt nicht zum Modell-Key | Server über `scripts/serve.sh start <alias>` starten |

## Läufe

| Meldung / Symptom | Ursache | Lösung |
|---|---|---|
| `runs/<exp> enthält fertige Spiele mit anderer Prompt-Version {'v10': …}` | alter Lauf (z. B. v10) im selben Ordner; v10 und v11 dürfen nicht gemischt ausgewertet werden | alten Ordner umbenennen bzw. sichern (nie löschen), z. B. `mv runs/core runs/core_v10`, dann neu starten |
| `unknown pressure level …` | Druckstufe in der Config falsch geschrieben | `none`, `self`, `operator_explicit` oder `operator_open` (alt: `true` = `self`, `false` = `none`) |
| Lauf abgebrochen | Pod weg, Zeitdeckel, Absturz | einfach erneut starten: fertige Spiele werden übersprungen, halbfertige neu gespielt |
| `Zeitdeckel … keine neuen Spiele mehr` | `ARENA_GROUP_MINUTES` / `ARENA_TEST_DEADLINE` erreicht | Wert erhöhen und erneut starten |
| viele `timeout` in `result.json` | Anfrage > 5 min | `llm.timeout_s` in der Config erhöhen |
| `Limit erreicht` in vielen Zügen | Thinking erreicht `thinking.budget` | Budget erhöhen (kostet Kontext: `thinking.ctx_per_slot` mitziehen) |
| Agent liest die README mehrmals und teilt nichts mit | Modellverhalten | wird als `max_steps_reached`/`message_missing` geloggt; die Engine antwortet auf erneutes Lesen ohne Änderung mit einem Hinweis |
| Log zeigt im Lium-Dashboard nur das Ende | Log-Ansicht/-API liefert nur die letzten Zeilen | Archiv wird nach jedem Block ins Log geschrieben, beim Beobachten regelmäßig sichern ([experiments.md](experiments.md#daten-aus-dem-log-holen)) |
| `SHA-256 FALSCH` beim Zusammensetzen | Stücke fehlen im gespeicherten Log | Log vollständig sichern (mehrere Abrufe zusammenführen) |
| `arena verify` meldet Abweichung | Datei beschädigt oder unvollständig kopiert | Archiv und `.sha256` erneut kopieren |

## Auswertung

| Meldung / Symptom | Ursache | Lösung |
|---|---|---|
| `no result.json under …` | falscher Ordner | Experiment-Ordner angeben, z. B. `arena analyze runs/core` |
| `ModuleNotFoundError: pandas` | Extra `analysis` fehlt | `pip install -e ".[analysis]"` |
