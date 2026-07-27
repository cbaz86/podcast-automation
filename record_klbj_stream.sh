#!/bin/bash
# Records KLBJ-FM 93.7 weekday mornings (6:00-10:40 AM CT)
# Cron: 58 5 * * 1-5

STREAM_URL="https://playerservices.streamtheworld.com/api/livestream-redirect/KLBJFM.mp3"
DURATION_SECONDS=15420  # 257 min (5:58 AM - 10:15 AM)
BASE_DIR="$HOME/podcast-automation"
RECORDINGS_DIR="$BASE_DIR/stream_recordings"
LOG_FILE="$BASE_DIR/logs/stream_recorder.log"

mkdir -p "$RECORDINGS_DIR" "$BASE_DIR/logs"

DATE_STR=$(date +%Y-%m-%d)
OUTPUT_FILE="$RECORDINGS_DIR/klbj_stream_${DATE_STR}.mp3"
LOCK_FILE="$RECORDINGS_DIR/.recording_${DATE_STR}.lock"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

# Weekend check
[ "$(date +%u)" -ge 6 ] && { log "Weekend — skipping."; exit 0; }

# Already recording?
[ -f "$LOCK_FILE" ] && { log "Already recording — exiting."; exit 0; }

# Already have a good file?
if [ -f "$OUTPUT_FILE" ] && [ "$(du -m "$OUTPUT_FILE" | cut -f1)" -gt 10 ]; then
    log "Recording already exists — skipping."; exit 0
fi

command -v /opt/homebrew/bin/ffmpeg &>/dev/null || { log "ERROR: ffmpeg not found."; exit 1; }

log "=========================================="
log "Starting KLBJ-FM recording → $OUTPUT_FILE"
log "Duration: $(( DURATION_SECONDS / 60 )) minutes"
log "=========================================="

touch "$LOCK_FILE"

/opt/homebrew/bin/ffmpeg \
    -loglevel warning \
    -reconnect 1 \
    -reconnect_streamed 1 \
    -reconnect_delay_max 30 \
    -i "$STREAM_URL" \
    -t "$DURATION_SECONDS" \
    -acodec copy \
    -y \
    "$OUTPUT_FILE" >> "$LOG_FILE" 2>&1

EXIT_CODE=$?
rm -f "$LOCK_FILE"

if [ $EXIT_CODE -eq 0 ]; then
    FILE_SIZE_MB=$(du -m "$OUTPUT_FILE" | cut -f1)
    log "Recording complete: $OUTPUT_FILE (${FILE_SIZE_MB} MB)"
    [ "${FILE_SIZE_MB:-0}" -lt 50 ] && log "WARNING: File suspiciously small — stream may have dropped."
else
    log "ERROR: ffmpeg exited with code $EXIT_CODE"
    rm -f "$OUTPUT_FILE"
    exit 1
fi

log "Done."
exit 0
