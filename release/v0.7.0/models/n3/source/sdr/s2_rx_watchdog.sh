#!/system/bin/sh
# s2_rx_watchdog.sh — auto-restart watchdog for the N3 analog SDR receiver.
#
# The receiver (s2_sdr_daemon --daemon) can die on its own: issue 81 "video disappears in
# flight" (signal 37 of the kernel's real-time monitor), a USB glitch, an OOM kill. The donor
# n3_analog_launcher.sh carries a restart loop for exactly this (RX_TRIES_MAX=3, a 0.6/1.6/3 s
# backoff, a health reset once the picture is stable). Our odji_analog_start.sh is a PC-side
# fire-and-forget deploy, so this script ports that loop on-device: the launcher starts the
# watchdog, and the watchdog starts the receiver and keeps it alive.
#
# A fresh receiver restart loses nothing. The daemon re-attaches to the live Sparrow2 hook with
# zero radio reset (ensure_analog_rf -> probe_hook_live), and analog.conf persists the band and
# channel across restarts. The one gap is that the daemon comes up in DIGITAL standby, so after a
# restart the watchdog re-sends the last set-mode command — but only while an analog-on flag is
# present, which is the daemon's own marker that an analog session was live. A DIGITAL standby
# stays DIGITAL.
#
# Strict POSIX sh (the goggles run toybox/mksh as /system/bin/sh): no bashisms, no flock, no
# arrays, no `local`. ODJI_DIR, RX_TICK_S, RX_START_S and RX_GOOD_S are overridable so the host
# test can run the whole loop in a temp dir with short timing; on-device the defaults apply.

ODJI="${ODJI_DIR:-/data/local/tmp/odji}"
LOG="$ODJI/sdr-daemon.log"
DAEMON="$ODJI/s2_sdr_daemon"
CMDF="$ODJI/analog.cmd"
STATUSF="$ODJI/analog.status"
ONF="$ODJI/analog-on"
PIDF="$ODJI/s2_rx_watchdog.pid"

RX_TRIES_MAX=3                                  # restarts before the watchdog gives up (donor RX_TRIES_MAX)
RX_GOOD_S="${RX_GOOD_S:-60}"                   # steady-picture turns that reset the try counter (donor RX_GOOD_S)
RX_TICK_S="${RX_TICK_S:-0.2}"                  # one monitoring turn; the backoff is counted in these
RX_START_S="${RX_START_S:-1}"                  # grace for the daemon to come up before set-mode is re-sent

# odji_analog_start.sh --stop pkills this watchdog: leave at once and never restart the receiver.
# The pid file is removed only while it still names this process, so a watchdog that was already
# replaced by a newer one never deletes the newer one's file.
wd_cleanup() {
    if [ "$(cat "$PIDF" 2>/dev/null)" = "$$" ]; then
        rm -f "$PIDF"
    fi
}
# On --stop the watchdog is the receiver's supervisor: take the receiver down with it so no
# orphan is left behind (odji_analog_start.sh --stop also pkills it, this just keeps it clean).
trap 'wd_cleanup; [ -n "$RX_PID" ] && kill "$RX_PID" 2>/dev/null; exit 0' TERM INT HUP

RX_PID=
RX_TRIES=0
RX_GOOD=0
RX_LAST=-1
RX_TICK=0

say() {
    echo "[watchdog] $1"
}

# The receiver's exit status, decoded the way the donor's exit_text does: above 128 it is a signal.
rc_text() {
    if [ "$1" -gt 128 ]; then
        echo "rc=$1 (signal $(( $1 - 128 )))"
    else
        echo "rc=$1"
    fi
}

# frames= out of analog.status; empty when the file or the key is missing.
frames_now() {
    sed -n 's/^frames=//p' "$STATUSF" 2>/dev/null
}

# Start the receiver and give it a moment to come up. Our daemon writes no ready marker; it
# snapshots the analog.cmd EOF at once, so RX_START_S is enough before set-mode is re-sent.
start_receiver() {
    RX_TICK=0
    RX_GOOD=0
    RX_LAST=-1
    "$DAEMON" --daemon >>"$LOG" 2>&1 &
    RX_PID=$!
    sleep "$RX_START_S"
}

# Put the receiver back on the user's analog channel after a restart. The daemon starts in DIGITAL
# standby; only an existing analog-on flag means an analog session was live. Re-send the last
# set-mode line (the donor's last_set_mode); when it is missing or malformed, fall back to a bare
# "set-mode analog", which makes the daemon reload band/channel/frequency from analog.conf itself.
resume_analog() {
    [ -e "$ONF" ] || return 0
    last=$(grep '^set-mode ' "$CMDF" 2>/dev/null | tail -n 1)
    # The whole set/validate/rebuild happens inside the subshell so the rebuilt line uses the
    # fields split from $last, not this script's (empty) positional parameters.
    (
        set -- $last
        if [ "${3:-}" = band ] && [ "${5:-}" = ch ] && [ "${7:-}" = freq ] && [ -n "${8:-}" ]; then
            echo "set-mode analog band $4 ch $6 freq $8"
        else
            echo "set-mode analog"
        fi
    ) >>"$CMDF"
}

echo $$ >"$PIDF"
say "watchdog started (pid $$)"
start_receiver

# Every RX_TICK_S while the receiver lives: once it had to restart, count steady picture and reset
# the try counter after RX_GOOD_S of it, exactly like the donor's receiver_health.
while :; do
    if kill -0 "$RX_PID" 2>/dev/null; then
        if [ "$RX_TRIES" -gt 0 ]; then
            RX_TICK=$(( RX_TICK + 1 ))
            if [ "$RX_TICK" -ge 5 ]; then
                RX_TICK=0
                fr=$(frames_now)
                case "$fr" in ''|*[!0-9]*) fr=-1 ;; esac
                if [ "$RX_LAST" -ge 0 ] && [ "$fr" -gt "$RX_LAST" ]; then
                    RX_GOOD=$(( RX_GOOD + 1 ))
                    if [ "$RX_GOOD" -ge "$RX_GOOD_S" ]; then
                        RX_TRIES=0
                        say "receiver fine for $RX_GOOD_S s after its restart"
                    fi
                fi
                RX_LAST=$fr
            fi
        fi
        sleep "$RX_TICK_S"
        continue
    fi

    # The receiver ended. Reap it and log why it ended.
    wait "$RX_PID" 2>/dev/null
    rc=$?
    RX_PID=

    if [ "$RX_TRIES" -ge "$RX_TRIES_MAX" ]; then
        say "receiver ended ($(rc_text "$rc")); stopped after $RX_TRIES_MAX restarts"
        wd_cleanup
        exit 1
    fi

    RX_TRIES=$(( RX_TRIES + 1 ))
    # 0.6 / 1.6 / 3 s of backoff — 3 / 8 / 15 turns, the donor's schedule.
    case "$RX_TRIES" in
        1) rx_wait=3 ;;
        2) rx_wait=8 ;;
        *) rx_wait=15 ;;
    esac
    say "receiver ended ($(rc_text "$rc")); restarting in $rx_wait turns (try $RX_TRIES of $RX_TRIES_MAX)"

    # Interruptible backoff: one turn at a time so a trapped --stop signal can still end us.
    i=0
    while [ "$i" -lt "$rx_wait" ]; do
        sleep "$RX_TICK_S"
        i=$(( i + 1 ))
    done

    start_receiver
    resume_analog
    say "receiver started again (try $RX_TRIES of $RX_TRIES_MAX)"
done