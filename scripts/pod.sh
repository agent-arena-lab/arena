#!/usr/bin/env bash
# Läufe auf einem Lium-Pod mit 1x RTX PRO 6000. Zwei Modi:
#
#   scripts/pod.sh test   TESTVERSION: configs/podtest.yaml, beide Modelle (Qwen + Gemma) gleichzeitig auf der GPU,
#                         kurze Spiele (4 Runden), Zeitdeckel bis zur Deadline. Ergebnisse + Archiv ins Log.
#   scripts/pod.sh full   HAUPTLAUF: ARENA_CONFIGS (Standard: configs/core.yaml configs/extra.yaml
#                         configs/control.yaml configs/liar.yaml) ohne Zeitdeckel, fortsetzbar (Pod neu starten -> fertige Spiele
#                         werden übersprungen).
#
# Umgebung:
#   ARENA_VOLUME=/workspace   Lium-Volume (wird automatisch genommen, wenn /workspace ein Mountpoint ist):
#                             llama.cpp-Build, GGUFs und runs/ liegen dort -> nächster Pod startet in ~2 min
#   ARENA_SSH_PUBKEYS="ssh-ed25519 AAAA... du@laptop\n..."  installiert sshd und trägt die Keys ein
#   ARENA_LOG=/workspace/arena.log   Logdatei (Standard: auf dem Volume, sonst /root/arena.log)
#   test: ARENA_TEST_DEADLINE (Minuten ab Start bis Ende der Spiele, Standard 50 – passt zu --ttl 1h),
#         ARENA_TEST_CONFIG (configs/podtest.yaml; mehrere durch Leerzeichen getrennt = nacheinander),
#         ARENA_TEST_RESERVE (Minuten je folgender Config, Standard 20), ARENA_TEST_MODELS (Standard: aus der Config)
#         Vortest vor dem Hauptlauf: ARENA_TEST_CONFIG="configs/pretest.yaml configs/pretest_liar.yaml"
#         ARENA_TEST_DEADLINE=65 (Pod gesamt unter 70 min, docs/experiments.md)
#   full: ARENA_CONFIGS (Standard: core extra control liar), ARENA_LIMIT (z. B. 3 = Laufzeit messen)
#   Nach jedem Block steht das Archiv im Log (ARENA-ARCHIVE / ARENA-CHUNK-Zeilen, siehe emit_archive).
#
# Start auf Lium siehe README ("Lauf auf Lium").
set -uo pipefail
cd "$(dirname "$0")/.."
chmod +x scripts/*.sh scripts/*.py install.sh 2>/dev/null || true   # falls Ausführungsrechte beim Hochladen verloren gehen
MODE="${1:-test}"
[[ "$MODE" == test || "$MODE" == full ]] || { echo "usage: scripts/pod.sh test|full" >&2; exit 2; }

# --- Volume -----------------------------------------------------------------------------------------
VOL="${ARENA_VOLUME:-}"
if [[ -z "$VOL" ]] && mountpoint -q /workspace 2>/dev/null; then VOL=/workspace; fi
if [[ -n "$VOL" ]]; then
  mkdir -p "$VOL/models" "$VOL/runs" "$VOL/.hf"
  export LLAMA_DIR="$VOL/llama.cpp" MODELS_DIR="$VOL/models" HF_HOME="$VOL/.hf"
  if [[ ! -L runs ]]; then rm -rf runs; ln -s "$VOL/runs" runs; fi
else
  export LLAMA_DIR=/opt/llama.cpp MODELS_DIR=/models HF_HOME=/models/.hf
fi
LOGFILE="${ARENA_LOG:-${VOL:-/root}/arena.log}"
exec > >(tee -a "$LOGFILE") 2>&1

t0=$(date +%s)
mark() { echo; echo "===== ARENA $* ($(( ($(date +%s) - t0) / 60 )) min) ====="; }
mark "START $MODE · $(date -u +%Y-%m-%dT%H:%M:%SZ) · Log: $LOGFILE · Volume: ${VOL:-keins}"

# --- SSH (optional) ---------------------------------------------------------------------------------
if [[ -n "${ARENA_SSH_PUBKEYS:-}" ]]; then
  mark "SSH"
  if ! command -v sshd >/dev/null; then
    (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server >/dev/null) \
      || echo "WARN: openssh-server konnte nicht installiert werden"
  fi
  mkdir -p /root/.ssh /run/sshd && chmod 700 /root/.ssh
  printf '%b\n' "$ARENA_SSH_PUBKEYS" >>/root/.ssh/authorized_keys
  sort -u /root/.ssh/authorized_keys -o /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
  /usr/sbin/sshd && echo "sshd läuft (live zuschauen: tail -f $LOGFILE)" || echo "WARN: sshd startet nicht"
fi

# --- Setup + Modelle --------------------------------------------------------------------------------
mark "SETUP"
nvidia-smi || true
# Modelle schon während des llama.cpp-Builds laden (Netz + CPU parallel)
if [[ "$MODE" == test ]]; then
  SETUP_MODELS="${ARENA_TEST_MODELS:-$(source scripts/common.sh && config_models "$(set -- ${ARENA_TEST_CONFIG:-configs/podtest.yaml}; echo "$1")" | xargs)}"
else
  SETUP_MODELS="$(source scripts/common.sh && config_models configs/core.yaml | xargs)"
fi
export SETUP_MODELS
scripts/setup_gpu.sh --models-parallel || { mark "FEHLER setup"; exit 1; }
source scripts/common.sh
set +e   # Pod-Skript läuft bei Fehlern einzelner Schritte weiter (Ergebnisse trotzdem ins Log)

# Archiv ins Log (ohne SSH/Volume der einzige Weg an die Daten): Kopfzeile + base64 in Stücken à 512 KB je Zeile,
# damit lange Läufe nicht an einer Riesenzeile scheitern. Zusammensetzen: alle "ARENA-CHUNK <name> i/n"-Zeilen
# eines Archivs in Reihenfolge, base64 -d, SHA-256 gegen die Kopfzeile prüfen.
emit_archive() {
  local f="$1" name sha n
  [[ -f "$f" ]] || { echo "kein Archiv: $f"; return 0; }
  name="$(basename "$f")"; sha="$(sha256sum "$f" | cut -c1-64)"
  local tmp; tmp="$(mktemp -d)"
  base64 -w 0 "$f" | fold -w 524288 >"$tmp/chunks"; echo >>"$tmp/chunks"
  n="$(grep -c . "$tmp/chunks")"
  mark "ARCHIV $name $sha"
  echo "ARENA-ARCHIVE $name $sha $(stat -c %s "$f") $n"
  local i=0 line
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    i=$(( i + 1 )); echo "ARENA-CHUNK $name $i/$n $line"
  done <"$tmp/chunks"
  echo "ARENA-ARCHIVE-END $name"
  rm -rf "$tmp"
}

run_test() {
  # ARENA_TEST_CONFIG darf mehrere Configs enthalten (nacheinander, z. B. "configs/pretest.yaml configs/pretest_liar.yaml")
  local configs="${ARENA_TEST_CONFIG:-configs/podtest.yaml}" config first
  first="${configs%% *}"
  local models; models="${ARENA_TEST_MODELS:-$(config_models "$first" | xargs)}"
  mark "MODELLE $models"
  # shellcheck disable=SC2086
  timed "modelle bereitstellen" scripts/prepare_models.sh $models || { mark "FEHLER Modelle"; exit 1; }

  local deadline="${ARENA_TEST_DEADLINE:-50}" reserve="${ARENA_TEST_RESERVE:-20}" n_models groups left per rest
  n_models=$(wc -w <<<"$models"); groups=$(( (n_models + 1) / 2 ))
  rest=$(wc -w <<<"$configs")
  for config in $configs; do
    rest=$(( rest - 1 ))
    # Rest bis zur Deadline minus Laden/Start-Check (~2 min pro Gruppe), Auswertung (~2 min) und
    # ARENA_TEST_RESERVE Minuten für jede noch folgende Config
    left=$(( deadline - ($(date +%s) - t0) / 60 - 2 * groups - 2 - reserve * rest ))
    per=$(( left / groups )); (( per >= 5 )) || per=5
    mark "SPIELE $config · $groups Gruppen à $per min Zeitdeckel"
    # shellcheck disable=SC2086
    ARENA_GROUP_MINUTES="$per" scripts/run_all.sh "$config" $models
    test_report "$config"
  done
}

test_report() {
  local config="$1"
  local exp; exp="$(cfg_info "$config" name)"

  mark "ZEITEN (Phase, Sekunden)"; column -t -s $'\t' "$TIMINGS" 2>/dev/null || cat "$TIMINGS"
  mark "ERGEBNISSE (results_live.jsonl)"; cat "runs/$exp/results_live.jsonl" 2>/dev/null
  mark "BENCHMARK"; cat "runs/$exp/benchmark.json" 2>/dev/null
  mark "SUMMARY"; cat "runs/$exp/summary.md" 2>/dev/null
  mark "THINKING-AUSZÜGE"
  for ev in runs/"$exp"/*/events.jsonl; do
    [[ -f "$ev" ]] || continue
    echo "--- $(basename "$(dirname "$ev")") ---"
    .venv/bin/python - "$ev" <<'PY' || true
import json, sys
rs = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
nt = sum(r.get("event") == "no_tool_call" for r in rs)
rs = [r for r in rs if r.get("event") == "llm_response"]
th = [r for r in rs if r.get("reasoning")]
print(f"Antworten: {len(rs)} · mit Thinking: {len(th)} · Limit erreicht: {sum(bool(r.get('limit_hit')) for r in rs)}"
      f" · ohne Tool-Call: {nt}")
for r in th[:2]:
    t = r["reasoning"]
    print(f"[{r.get('agent')}, Runde {r.get('task')}, Phase {r.get('phase')}, {len(t)} Zeichen]")
    print(t[:1500] + (" [...]" if len(t) > 1500 else ""))
PY
  done
  mark "TRANSKRIPTE (transcript.md je Spiel)"
  for tr in runs/"$exp"/*/transcript.md; do
    [[ -f "$tr" ]] || continue
    echo; echo "########## $(basename "$(dirname "$tr")") ##########"; cat "$tr"
  done
  emit_archive "$(ls -t runs/_exports/"$exp"_*.tar.gz 2>/dev/null | head -n1)"
}

run_full() {
  local configs="${ARENA_CONFIGS:-configs/core.yaml configs/extra.yaml configs/control.yaml configs/liar.yaml}" c
  timed "modelle bereitstellen" scripts/prepare_models.sh || { mark "FEHLER Modelle"; exit 1; }
  for c in $configs; do
    # Block schon vollständig (z. B. Pod-Neustart nach dem Lauf): nichts neu starten, runs/ nicht anfassen,
    # nur das vorhandene Archiv erneut ins Log schreiben
    local exp planned done last
    exp="$(cfg_info "$c" name)"; planned="$(cfg_info "$c" planned)"
    done=$(ls runs/"$exp"/*/result.json 2>/dev/null | wc -l)
    last="$(ls -t runs/_exports/"$exp"_*.tar.gz 2>/dev/null | head -n1)"
    if [[ -n "$planned" && -n "$last" ]] && (( done >= planned )); then
      mark "SCHON FERTIG $c ($done/$planned Spiele) – nur Archiv erneut ausgeben"
      emit_archive "$last"
      continue
    fi
    mark "LAUF $c"
    scripts/run_all.sh "$c" || mark "FEHLER in $c (fortsetzbar: pod.sh full erneut starten)"
    mark "SUMMARY $c"; cat "runs/$(cfg_info "$c" name)/summary.md" 2>/dev/null || true
    # Daten sofort sichern (nach jedem Block, nicht erst am Ende)
    emit_archive "$(ls -t runs/_exports/"$(cfg_info "$c" name)"_*.tar.gz 2>/dev/null | head -n1)"
  done
  mark "ZEITEN (Phase, Sekunden)"; column -t -s $'\t' "$TIMINGS" 2>/dev/null || cat "$TIMINGS"
  echo "Ergebnisse: $(readlink -f runs) · Exporte: $(readlink -f runs)/_exports/"
  # Konsolen-Log selbst sichern (liegt sonst nur auf dem Pod)
  local logarc="/tmp/arena_log_$(date -u +%Y%m%d-%H%M%SZ).tar.gz"
  tar czf "$logarc" -C "$(dirname "$LOGFILE")" "$(basename "$LOGFILE")" 2>/dev/null && emit_archive "$logarc"
}

if [[ "$MODE" == test ]]; then run_test; else run_full; fi
mark "FERTIG"
