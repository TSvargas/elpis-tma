# shellcheck shell=bash disable=SC2034
# Prelúdio dos scripts bash do dotfiles no Git Bash do Windows.
#
# As cópias ajustadas (ajustes.py) carregam este arquivo na primeira linha útil; os bash que elas
# abrem o recebem por BASH_ENV. Ele supre o que os scripts esperam do Linux: python3, jq com \n,
# pkill, ps e os programas de exec/. Nada daqui chega ao Codex, ao Claude ou ao agy (motor.py limpa).
[ -z "${ORISON_PRELUDIO:-}" ] || return 0
ORISON_PRELUDIO=1

# C:\x ou C:/x vira /c/x; caminho relativo só troca as barras. Resposta em REPLY, sem abrir processo.
posix() {
  REPLY=${1//\\//}
  case $REPLY in [A-Za-z]:*) local letra=${REPLY:0:1}; REPLY="/${letra,,}${REPLY:2}" ;; esac
}

posix "${BASH_SOURCE[0]%[/\\]*}"; ORISON_LINUX=${REPLY%/exec/..}
ORISON_LANCADOR="${ORISON_LINUX%/*}/hook-windows.py"
posix "${USERPROFILE:-$HOME}"; ORISON_JQ="$REPLY/scoop/apps/jq/current/jq.exe"
[ -x "$ORISON_JQ" ] || ORISON_JQ=jq.exe
export BASH_ENV="$ORISON_LINUX/preludio.sh"
export LANG="${LANG:-C.UTF-8}"
# Antes do System32, que tem outros timeout, find e sort. Com exec/ já no PATH, a ordem é de quem o
# pôs lá: é assim que os testes deixam os simuladores deles na frente.
case ":$PATH:" in
  *":$ORISON_LINUX/exec:"*) ;;
  *) export PATH="$ORISON_LINUX/exec:/usr/bin:/mingw64/bin:$PATH" ;;
esac
# O kitten de exec/ faz o papel do Kitty no Windows Terminal. Variável vazia é respeitada.
export KITTY_LISTEN_ON="${KITTY_LISTEN_ON-Windows Terminal}" KITTY_WINDOW_ID="${KITTY_WINDOW_ID-1}"

# Argumentos para programa nativo, em NATIVOS. A conversão do MSYS também mexe em filtro de jq,
# texto de prompt e rota de API; aqui só muda o que é caminho absoluto inteiro.
nativos() {
  local x
  NATIVOS=()
  for x; do
    case $x in
      /[a-zA-Z]) x="${x:1:1}:/" ;;
      /[a-zA-Z]/*) x="${x:1:1}:${x:2}" ;;
      /tmp|/tmp/*) : "${ORISON_TMP:=$(cygpath -m /tmp)}"; x="$ORISON_TMP${x#/tmp}" ;;
    esac
    NATIVOS+=("$x")
  done
}

python3() { nativos "$ORISON_LANCADOR" "$@"; MSYS2_ARG_CONV_EXCL='*' python.exe -X utf8 "${NATIVOS[@]}"; }
jq() { nativos "$@"; MSYS2_ARG_CONV_EXCL='*' "$ORISON_JQ" -b "${NATIVOS[@]}"; }

# executar NOME [ARGUMENTOS]: comando do dotfiles, na cópia ajustada (ajustes.py) ou, sem ajuste, no
# original. É o que os atalhos de ~/bin chamam.
executar() {
  local alvo="$ORISON_LINUX/bin/$1" linha
  [ -f "$alvo" ] || alvo="$HOME/dotfiles/bin/bin/$1"
  shift
  read -r linha < "$alvo" || return 127
  case $linha in *python*) python3 "$alvo" "$@" ;; *) exec bash "$alvo" "$@" ;; esac
}

# PID do Windows (o que fica no estado dos despachos, lido também por programas nativos) para o PID
# do MSYS, em REPLY. Falha se o processo não existe mais.
pid_msys() {
  local p w
  for p in /proc/[0-9]*; do
    read -r w 2> /dev/null < "$p/winpid" && [ "$w" = "$1" ] && { REPLY=${p##*/}; return 0; }
  done
  return 1
}

# pkill [-SINAL] -P PAI [-x NOME | -f PADRAO]
pkill() {
  local sinal=TERM pai='' nome='' padrao='' p v achou=1
  local -a linha
  while [ $# -gt 0 ]; do
    case $1 in
      -P) pai=$2; shift 2 ;; -x) nome=$2; shift 2 ;; -f) padrao=$2; shift 2 ;;
      -*) sinal=${1#-}; shift ;; *) return 2 ;;
    esac
  done
  for p in /proc/[0-9]*; do
    read -r v 2> /dev/null < "$p/ppid" && [ "$v" = "$pai" ] || continue
    if [ -n "$nome" ]; then
      read -r v 2> /dev/null < "$p/exename" || continue
      v=${v##*/}; [ "${v%.exe}" = "$nome" ] || continue
    elif [ -n "$padrao" ]; then
      mapfile -d '' -t linha 2> /dev/null < "$p/cmdline" || continue
      [[ ${linha[*]} =~ $padrao ]] || continue
    fi
    if kill -s "$sinal" "${p##*/}" 2> /dev/null; then achou=0; fi
  done
  return "$achou"
}

# ps -o ppid= -p PID
ps() {
  if [ "$*" = "-o ppid= -p ${*: -1}" ]; then cat "/proc/${*: -1}/ppid" 2> /dev/null
  else command ps "$@"; fi
}

# Troca este processo pela CLI nativa (exec/codex, exec/claude, exec/agy). Os argumentos vão por
# arquivo: a linha de comando do Windows para em 32 mil caracteres e o prompt pode passar disso. O
# identificador do despacho vai no fim para os hooks reconhecerem uma sessão delegada.
motor() {
  local nome=$1 arquivo
  shift
  arquivo="$(mktemp)"
  [ $# -eq 0 ] || printf '%s\0' "$@" > "$arquivo"
  nativos "$ORISON_LINUX/motor.py" "$arquivo"
  MSYS2_ARG_CONV_EXCL='*' exec python.exe -X utf8 "${NATIVOS[0]}" "$nome" "${NATIVOS[1]}" ${HANDOFF_PARENT:+"$HANDOFF_PARENT"}
}
