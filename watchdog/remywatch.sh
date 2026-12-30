#!/bin/bash
# remywatch: restarts the OpenClaw add-on when Remy's WhatsApp connection has
# died and OpenClaw has stopped retrying (e.g. 2026-12-01: 503 then 405 x12,
# "terminal-disconnect", deaf for 3 days).
#
# Runs in the Advanced SSH add-on .
# Install: /homeassistant/watchdog/remywatch.sh, started from the SSH add-on's
# init_commands. Log: /homeassistant/watchdog/remy-YYYY-MM-DD.log (14 days).
#
# Rules:
# - Checks every 2 minutes with `openclaw channels status` inside the container.
# - Acts only when the gateway answers and WhatsApp is NOT "running, connected"
#   for 10 minutes in a row (OpenClaw's own retries take about 5 minutes).
# - Never acts while the add-on is stopped or not "started" (updates, restores).
# - At most one restart per 30 minutes and 3 per 12 hours. After that it keeps
#   trying once an hour (2026-12-14: a WhatsApp-side outage outlasted the first
#   3 restarts; a later restart fixed it). Those hourly restarts are silent: one
#   push when it switches to hourly, one when WhatsApp is back.
# - Sends a push to the owner's phone through Home Assistant on every restart and
#   when it gives up. It never touches Remy's config, data or WhatsApp link.

SLUG=${REMY_ADDON:?set REMY_ADDON to the add-on slug}
CONTAINER=app_$SLUG
DIR=/homeassistant/watchdog
PIDFILE=/tmp/remywatch.pid
STATE=$DIR/.remywatch-restarts
INTERVAL=120
BAD_LIMIT=600          # seconds of bad status before acting
GAP=1800               # min seconds between restarts
WINDOW=43200           # 12 h
MAX_IN_WINDOW=3
SLOW_GAP=3600          # after MAX_IN_WINDOW: one restart per hour
NOTIFY=${REMY_NOTIFY:?set REMY_NOTIFY to a Home Assistant notify service}

# Supervisor token for `ha` and the HA API.
[ -f /etc/profile.d/homeassistant.sh ] && . /etc/profile.d/homeassistant.sh

if [ "$1" != "--check" ]; then
  if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    exit 0
  fi
  echo $$ > "$PIDFILE"
fi

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$DIR/remy-$(date +%F).log"; }

notify() {
  local msg=$1
  curl -s -m 15 -X POST -H "Authorization: Bearer $SUPERVISOR_TOKEN" \
    -H "Content-Type: application/json" \
    -d "$(python3 -c 'import json,sys;print(json.dumps({"title":"Remy watchdog","message":sys.argv[1]}))' "$msg")" \
    "http://supervisor/core/api/services/notify/$NOTIFY" >/dev/null 2>&1 \
    || log "NOTIFY-FAILED"
}

addon_state() {
  ha apps info "$SLUG" --raw-json 2>/dev/null \
    | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["state"])' 2>/dev/null
}

wa_status() {
  # Prints the WhatsApp line, or GATEWAY-DOWN if the CLI can't reach it.
  local out
  out=$(sudo docker exec -e HOME=/config -e XDG_CONFIG_HOME=/config \
        -e OPENCLAW_CONFIG_PATH=/config/.openclaw/openclaw.json \
        -e OPENCLAW_CONFIG_DIR=/config/.openclaw \
        "$CONTAINER" timeout 90 openclaw channels status 2>&1)
  if ! echo "$out" | grep -q "Gateway reachable"; then
    echo "GATEWAY-DOWN"
    return
  fi
  echo "$out" | grep -m1 -i "WhatsApp default" | sed 's/^- //'
}

restarts_allowed() {
  local now last count
  now=$(date +%s)
  touch "$STATE"
  # keep only restarts inside the window
  awk -v c=$((now - WINDOW)) '$1 > c' "$STATE" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
  count=$(wc -l < "$STATE")
  last=$(tail -1 "$STATE" 2>/dev/null); last=${last:-0}
  if [ "$count" -lt "$MAX_IN_WINDOW" ]; then
    [ $((now - last)) -ge "$GAP" ]
  else
    [ $((now - last)) -ge "$SLOW_GAP" ]
  fi
}

if [ "$1" = "--check" ]; then
  # One-shot, read-only: show what the watchdog would see. Never restarts.
  echo "add-on: $(addon_state)"
  echo "whatsapp: $(wa_status)"
  restarts_allowed && echo "restart allowed: yes" || echo "restart allowed: no"
  [ "$2" = "--notify" ] && notify "Test: Remy watchdog is set up and can reach your phone."
  exit 0
fi

bad_since=0
gave_up=0
last_hourly=0
log "START pid $$"

while true; do
  find "$DIR" -name 'remy-*.log' -mtime +14 -delete 2>/dev/null
  now=$(date +%s)
  state=$(addon_state)

  if [ "$state" != "started" ]; then
    bad_since=0
    log "SKIP add-on state=${state:-unknown}"
  else
    st=$(wa_status)
    if echo "$st" | grep -q "running, connected"; then
      if [ "$bad_since" -ne 0 ] || [ "$gave_up" -eq 1 ]; then
        log "BACK $st"
        [ "$gave_up" -eq 1 ] && notify "Remy's WhatsApp is connected again."
      fi
      bad_since=0; gave_up=0
      if [ $((now - last_hourly)) -ge 3600 ]; then log "OK $st"; last_hourly=$now; fi
    elif [ "$st" = "GATEWAY-DOWN" ]; then
      # Gateway still starting or migrating: don't count it, just note it.
      log "WAIT gateway not reachable"
    else
      [ "$bad_since" -eq 0 ] && { bad_since=$now; log "BAD $st"; }
      if [ $((now - bad_since)) -ge "$BAD_LIMIT" ]; then
        if restarts_allowed; then
          log "RESTART add-on after $(( (now - bad_since) / 60 )) min: $st"
          echo "$now" >> "$STATE"
          if ha apps restart "$SLUG" >/dev/null 2>&1; then
            [ "$gave_up" -eq 0 ] && notify "Remy's WhatsApp was down ($st). I restarted the OpenClaw add-on."
          else
            log "RESTART-FAILED"
            [ "$gave_up" -eq 0 ] && notify "Remy's WhatsApp is down and restarting the add-on failed."
          fi
          bad_since=0
        elif [ "$gave_up" -eq 0 ]; then
          gave_up=1
          log "SLOW-MODE 3 restarts in 12 h, now retrying hourly: $st"
          notify "Remy's WhatsApp is still down after 3 restarts. I'll keep restarting it once an hour and tell you when it's back. If it stays down, it may need relinking (openclaw channels login). Status: $st"
        fi
      fi
    fi
  fi
  sleep "$INTERVAL"
done
