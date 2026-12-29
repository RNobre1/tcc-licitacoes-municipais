#!/bin/bash
# Double-click on the Mac: turns on the database, the private network and the server, checks that the
# address answers, and opens the stopwatch of the session. Leaving it turns off what it turned on, and only
# that: a collection, a test or another terminal may be using what was already on.
# The messages are in Portuguese because the person who runs it is not at a developer's prompt.

cd "$(dirname "$0")/.." || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

CONTAINERS="preparatory-phase-support-postgres-1 preparatory-phase-support-qdrant-1"
PAGES="$(cd .. && pwd)/dados-dominio/avaliacao/sessao-tempo"
LOG="$HOME/Library/Logs/tcc-system.log"
LOCK="$HOME/Library/Logs/tcc-system.pid"
PORT=$(sed -n 's/^APP_PORT=//p' .env)
PORT=${PORT:-8000}
# The address Django accepts is the address of this Mac on the private network.
ADDRESS=$(sed -n 's/^CSRF_TRUSTED_ORIGINS=//p' .env | cut -d, -f1)
LOGIN=/accounts/login/
SERVER=""
STARTED=""
CONNECTED=""
PUBLISHED=""

say() { printf '\n%s\n' "$1"; }

fail() {
    printf '\nPAREI: %s\n' "$1"
    read -r -p "Aperte Enter para fechar. "
    exit 1
}

# wait_for <tries> <command>...: one try per second.
wait_for() {
    local tries=$1
    shift
    until "$@" >/dev/null 2>&1; do
        tries=$((tries - 1))
        [ "$tries" -gt 0 ] || return 1
        sleep 1
    done
}

healthy() {
    local name
    for name in $CONTAINERS; do
        [ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" = healthy ] || return 1
    done
}

answers() { curl -fsS -o /dev/null --max-time 10 "$1$LOGIN"; }

updating_prices() { pgrep -f 'manage.py (catch_up|update)_daily_index' >/dev/null; }

server_settled() { answers "http://127.0.0.1:$PORT" || ! server_alive; }

server_alive() { [ -n "$SERVER" ] && kill -0 "$SERVER" 2>/dev/null; }

another_window() {
    local pid
    pid=$(cat "$LOCK" 2>/dev/null)
    [ -n "$pid" ] && ps -p "$pid" -o command= | grep -q start-system.command
}

turn_off() {
    trap '' INT TERM HUP
    [ -z "$SERVER$PUBLISHED$CONNECTED$STARTED" ] || say "Desligando..."
    if [ -n "$SERVER" ]; then
        kill -TERM -- "-$SERVER" 2>/dev/null
        wait "$SERVER" 2>/dev/null
    fi
    [ -z "$PUBLISHED" ] || tailscale serve --https=443 off >/dev/null 2>&1
    [ -z "$CONNECTED" ] || tailscale down
    # shellcheck disable=SC2086
    [ -z "$STARTED" ] || docker stop -t 180 $STARTED >/dev/null
    rm -f "$LOCK"
    if [ "$STARTED" = "$CONTAINERS" ]; then
        say "Tudo desligado. Pode fechar esta janela."
    elif [ -n "$SERVER" ]; then
        say "O sistema foi desligado. O banco já estava ligado antes e continua ligado. Pode fechar esta janela."
    fi
}
open_stopwatch() {
    if [ -f "$PAGES/$1" ]; then
        open -a "Google Chrome" "$PAGES/$1"
    else
        say "não encontrei a página do cronômetro: $PAGES/$1"
    fi
}

create_account() {
    local name
    read -r -p "Nome de usuário dela: " name
    if ! printf '%s' "$name" | LC_ALL=C grep -qE '^[a-z0-9._-]+$'; then
        say "Use só letras minúsculas, sem espaço nem acento."
        return
    fi
    ACCOUNT="$name" uv run --env-file .env python manage.py shell -v 0 -c "
import os
from django.contrib.auth import get_user_model
account, new = get_user_model().objects.get_or_create(username=os.environ['ACCOUNT'])
if new:
    account.set_unusable_password()
    account.save()
" || return
    say "Agora é ela quem digita a senha, duas vezes: 8 caracteres ou mais. As letras não aparecem."
    uv run --env-file .env python manage.py changepassword "$name"
}

if answers "http://127.0.0.1:$PORT" 2>/dev/null; then
    say "O sistema já está no ar neste Mac: $ADDRESS"
    exit 0
fi
if another_window; then
    say "O sistema já está abrindo em outra janela. Use aquela e feche esta."
    exit 0
fi
mkdir -p "$(dirname "$LOCK")"
echo $$ >"$LOCK"
trap turn_off EXIT
trap 'exit 0' INT TERM HUP
if updating_prices; then
    fail "a base de preços está sendo atualizada. Espere terminar e abra de novo."
fi

say "1 de 4: banco de dados"
if ! docker info >/dev/null 2>&1; then
    open -ga OrbStack
    wait_for 60 docker info || fail "o OrbStack não abriu."
fi
for name in $CONTAINERS; do
    [ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ] || continue
    docker start "$name" >/dev/null || fail "o banco de dados não ligou."
    STARTED="${STARTED:+$STARTED }$name"
done
wait_for 120 healthy || fail "o banco de dados ligou, mas não respondeu em 2 minutos."

say "2 de 4: rede privada"
if ! tailscale status >/dev/null 2>&1; then
    open -ga Tailscale
    CONNECTED=1
fi
tailscale up || fail "a Tailscale não conectou. Abra o aplicativo dela, veja se está na sua conta e tente de novo."
tailscale serve status 2>/dev/null | grep -q "127.0.0.1:$PORT" || PUBLISHED=1
tailscale serve --bg "$PORT" >/dev/null || fail "a Tailscale não publicou o sistema na rede privada."

say "3 de 4: sistema (até 1 minuto, porque já faz a primeira busca)"
# Its own process group, so that make, uv and Python stop together.
set -m
make serve >"$LOG" 2>&1 </dev/null &
SERVER=$!
set +m
wait_for 180 server_settled
# Someone else may be answering at this port, so its own server has to be alive too.
if ! server_alive || ! answers "http://127.0.0.1:$PORT" 2>/dev/null; then
    tail -n 15 "$LOG"
    fail "o sistema não subiu. O motivo está nas linhas acima."
fi
# The Mac stays awake while the server lives.
caffeinate -dims -w "$SERVER" &

say "4 de 4: teste do endereço"
if wait_for 5 answers "$ADDRESS"; then
    say "Tudo no ar. Endereço para o notebook e o celular:"
else
    say "O sistema funciona neste Mac, mas o endereço não respondeu: o notebook não vai abrir."
fi
printf '\n    %s\n' "$ADDRESS"

while :; do
    printf '\n  1  abrir o cronômetro da SESSÃO\n'
    printf '  2  abrir o treino do cronômetro (página com a faixa ENSAIO)\n'
    printf '  3  criar uma conta, ou trocar a senha\n'
    printf '  s  desligar tudo\n\n'
    read -r -p "Deixe esta janela aberta. Escolha: " choice || break
    case "$choice" in
        1) open_stopwatch pagina-por-sessao/sessao.html ;;
        2) open_stopwatch ensaio/ensaio.html ;;
        3) create_account ;;
        s | S) break ;;
    esac
done
exit 0
