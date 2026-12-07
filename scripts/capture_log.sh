#!/usr/bin/env bash
# Pod-Log lokal mitschreiben (läuft auf dem eigenen Rechner bzw. in der Steuer-Session, nicht auf dem Pod).
# Lium liefert über `lium logs` nur die letzten ~500 KB; der Stream (`lium logs -f`) verliert nichts.
#
#   scripts/capture_log.sh <pod-huid> [<zielordner>]      Standard-Ziel: runs/_pod_logs/<pod>
#
# Schreibt <ziel>/pod.log (fortlaufend, bei Abbruch neu verbinden mit Überlappung), setzt die Archive nach
# jeder ARENA-ARCHIVE-END-Zeile mit scripts/extract_archives.py zusammen (SHA-geprüft) und endet, wenn
# "ARENA FERTIG" im Log steht oder der Pod weg ist. Doppelte Zeilen nach dem Neuverbinden sind gewollt
# (Überlappung statt Lücke).
#
# Umgebung: LIUM (Standard: lium im PATH), CAPTURE_OVERLAP (Zeilen beim Neuverbinden, Standard 2000)
set -uo pipefail
cd "$(dirname "$0")/.."
POD="${1:?usage: scripts/capture_log.sh <pod-huid> [<zielordner>]}"
DEST="${2:-runs/_pod_logs/$POD}"
LIUM="${LIUM:-lium}"
OVERLAP="${CAPTURE_OVERLAP:-2000}"
mkdir -p "$DEST/archives"
LOG="$DEST/pod.log"
tail_n=100000   # erstes Verbinden: alles, was Lium noch hat
echo "[capture] $POD -> $LOG"

extract() { python3 scripts/extract_archives.py "$LOG" "$DEST/archives" || true; }

while true; do
  echo "##### [capture] verbunden $(date -u +%Y-%m-%dT%H:%M:%SZ) (tail $tail_n)" >>"$LOG"
  # Zeilenweise anhängen; nach jedem Archiv-Ende sofort zusammensetzen
  "$LIUM" logs "$POD" -f --tail "$tail_n" 2>>"$DEST/capture.err" | while IFS= read -r line; do
    printf '%s\n' "$line" >>"$LOG"
    case "$line" in
      ARENA-ARCHIVE-END*) extract ;;
      *"===== ARENA FERTIG"*) extract; echo "[capture] FERTIG"; exit 0 ;;
    esac
  done
  grep -q "===== ARENA FERTIG" "$LOG" && { extract; echo "[capture] fertig: $DEST"; exit 0; }
  # Pod noch aktiv? Erst nach 3 Fehlversuchen aufgeben (lium ps kann kurz ausfallen)
  alive=0
  for _ in 1 2 3; do
    if "$LIUM" ps --format json 2>>"$DEST/capture.err" | grep -q "\"$POD\""; then alive=1; break; fi
    sleep 20
  done
  if (( ! alive )); then
    extract; echo "[capture] Pod $POD nicht mehr aktiv – Ende"; exit 1
  fi
  tail_n="$OVERLAP"
  sleep 5
done
