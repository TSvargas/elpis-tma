#!/usr/bin/env bash
# Roda as suítes do autor (~/dotfiles/tests) contra os comandos ajustados para o Windows.
#
#   bash testes/suites.sh handoff.sh [wf.sh motores.py ...]
#   bash testes/suites.sh handoff-2.sh      só uma das cinco partes em que handoff.sh é dividido
#
# Trabalha numa cópia temporária do repositório e da camada: editar a camada durante a rodada não a
# afeta. Os motores e as janelas são simulados pelas próprias suítes: nada abre na tela e nenhuma cota
# é gasta. Uma falha que consta em diferencas.txt é esperada no Windows e não reprova a rodada.
# MANTER=1 preserva a cópia temporária.
set -uo pipefail
aqui="$(cd "${BASH_SOURCE[0]%/*}" && pwd)"
espelho="$(mktemp -d)"
trap '[ -n "${MANTER:-}" ] || rm -rf "$espelho"' EXIT
git -C "$HOME/dotfiles" -c core.autocrlf=false archive HEAD | tar -x -C "$espelho" 2> /dev/null
mkdir "$espelho/.camada"
cp -r "$aqui/../linux" "$aqui/../hook-windows.py" "$espelho/.camada/"
linux="$espelho/.camada/linux"
python "$(cygpath -m "$linux/ajustes.py")" "$HOME/dotfiles/bin/bin" "$espelho/bin/bin" "$linux" || exit 1

# O que as suítes supõem do Linux: PATH separado por ":" e PID do bash igual ao PID do sistema.
sed -i -E -e 's/(PATH=f.\{[a-z_]+\}):(\{os\.environ)/\1{os.pathsep}\2/' \
  -e 's#echo (\$\$|"\$[a-z_0-9]+") > ("\$[^"]*/pid")#winpid \1 > \2#' "$espelho"/tests/*.sh "$espelho"/tests/*.py
winpid() { cat "/proc/$1/winpid" 2> /dev/null || echo "$1"; }
export -f winpid
# Abrir um processo custa cerca de 0,1 s: esperas curtas de conclusão ganham folga.
sed -i -E -e 's/--limite (2|10|15|20)s/--limite 90s/g' -e 's/in \$\(seq ([568]0)\)/in $(seq \10)/' \
  -e 's/(inicio \)\) -lt 1[05]) \]/\10 ]/' "$espelho"/tests/*.sh
# O evento do hook traz a pasta e o transcript no formato do Windows.
sed -i 's#"$fonte" "$td/proj" "$td/$tr"#"$fonte" "$(cygpath -m "$td/proj")" "$(cygpath -m "$td/$tr")"#' "$espelho/tests/compact-estado.sh"
# O JSON do cartão escapa as barras invertidas do caminho.
sed -i 's/str(external) in card.read_text()/json.dumps(str(external))[1:-1] in card.read_text()/' "$espelho/tests/wf.sh"
# No preludio, python3 é uma função, que o env não enxerga.
sed -i 's#"$(command -v python3)"#"$ORISON_LINUX/exec/python3"#' "$espelho"/tests/*.sh
# Link simbólico pede o Modo de Desenvolvedor; para pasta, a junction faz o mesmo papel.
ln() {
  if [ "$1" = -s ] && [ -d "$2" ]; then MSYS2_ARG_CONV_EXCL='*' cmd.exe /c mklink /J "$(cygpath -w "$3")" "$(cygpath -w "$2")" > /dev/null
  else command ln "$@"; fi
}
export -f ln

# handoff.sh tem 450 conferências em série, mais de uma hora aqui. As seções são independentes: cada
# parte leva o preparo comum e um grupo delas.
partes_do_handoff() {
  python - "$(cygpath -m "$espelho/tests")" <<'PY'
import re, sys
from pathlib import Path
pasta = Path(sys.argv[1])
secoes = re.split(r'(?m)^(?=# ---------- )', (pasta / 'handoff.sh').read_text(encoding='utf-8'))
inicio = next(i for i, s in enumerate(secoes) if s.startswith('# ---------- entrada '))
comum, corpo = ''.join(secoes[:inicio]), secoes[inicio:]
corpo[-1] = corpo[-1].replace('\nresumo_verificacao\n', '\n')
# Declarados numa seção e usados em outra: caminho do comando, mapas em JSON e dois arquivos de apoio
comum += ''.join(dict.fromkeys(re.findall(r"(?m)^(?:canonical=.*|[a-z_0-9]+='\{.*\}')\n", ''.join(corpo))))
comum += 'echo "briefing em arquivo" > "$T/briefing.md"\n'
comum += next(l for l in ''.join(corpo).splitlines(True) if '> "$T/gate-evidence.txt"' in l)
# Conta simulada do Claude e leitores dos argumentos dele, usados por mais de uma seção
claude = next(s for s in corpo if 'claude_hook() {' in s)
comum += claude[:claude.index('\n}\n', claude.index('claude_hook() {')) + 3]
partes, limite = [''], sum(map(len, corpo)) / 5
for s in corpo:
    if partes[-1] and len(partes[-1]) + len(s) / 2 > limite:
        partes.append('')
    partes[-1] += s
for n, parte in enumerate(partes, 1):
    (pasta / f'handoff-{n}.sh').write_text(comum + parte + '\nresumo_verificacao\n', encoding='utf-8', newline='\n')
    print(f'handoff-{n}.sh')
PY
}

# Dentro do VS Code o transfer abriria uma aba de verdade.
unset CLAUDE_CODE_ENTRYPOINT
export PATH="$linux/exec:$espelho/bin/bin:/usr/bin:/mingw64/bin:$PATH" BASH_ENV="$linux/preludio.sh"
source "$BASH_ENV"
# As suítes leem o arquivo pid do despacho, que no Windows guarda o PID do Windows.
kill() {
  local a
  local -a args=()
  for a; do
    if [[ $a =~ ^[0-9]+$ ]] && pid_msys "$a"; then a=$REPLY; fi
    args+=("$a")
  done
  builtin kill "${args[@]}"
}
export -f kill

rodar() {  # rodar SUITE ARQUIVO...: partes em paralelo, saída em ordem
  local suite=$1 f inicio=$SECONDS interprete=bash rc=0 nome motivo esperadas=0 inesperadas=0 resultado=passou
  shift
  local -a pids=()
  echo "=== $suite"
  [[ $suite != *.py ]] || interprete=python3
  for f; do "$interprete" "$espelho/tests/$f" > "$espelho/$f.saida" 2>&1 & pids+=($!); done
  for f in "${!pids[@]}"; do wait "${pids[f]}" || rc=1; done
  for f; do cat "$espelho/$f.saida"; done
  while IFS= read -r nome; do
    motivo="$(python - "$suite" "$nome" "$(cygpath -m "$aqui/diferencas.txt")" <<'PY'
import sys
suite, nome, arquivo = sys.argv[1:]
for linha in open(arquivo, encoding='utf-8'):
    partes = linha.rstrip('\n').split(' | ')
    if partes[:2] == [suite, nome]:
        print(partes[2])
PY
)"
    if [ -n "$motivo" ]; then esperadas=$((esperadas + 1)); echo "esperada no Windows: $nome ($motivo)"
    else inesperadas=$((inesperadas + 1)); echo "INESPERADA: $nome"; fi
  done < <(for f; do sed -n 's/^FALHA  *//p' "$espelho/$f.saida"; done)
  # Código diferente de zero sem FALHA escrita, ou suíte sem placar, é a suíte interrompida no meio.
  for f; do
    [[ $f == *.py ]] || grep -qE '^[0-9]+ passaram, [0-9]+ falharam$' "$espelho/$f.saida" || { echo "SEM PLACAR: $f"; resultado=REPROVOU; }
  done
  [ "$inesperadas" -eq 0 ] && { [ "$rc" -eq 0 ] || [ "$esperadas" -gt 0 ]; } || resultado=REPROVOU
  echo "=== $suite: $resultado em $((SECONDS - inicio)) s ($esperadas esperada(s), $inesperadas inesperada(s))"
  [ "$resultado" = passou ]
}

# O bash lê o script aos poucos. Numa função, tudo já está lido: editar este arquivo durante a rodada não a quebra.
principal() {
  reprovou=0
  cd "$espelho" || exit 1  # a pasta atual entra na política do agy, e ~/Elpis é raiz restrita
  for suite; do
    case $suite in
      handoff.sh) mapfile -t partes < <(partes_do_handoff | tr -d '\r'); rodar "$suite" "${partes[@]}" ;;
      handoff-[1-5].sh) partes_do_handoff > /dev/null; rodar handoff.sh "$suite" ;;
      *) rodar "$suite" "$suite" ;;
    esac || reprovou=1
  done
  [ -z "${MANTER:-}" ] || echo "cópia mantida em $espelho"
  exit "$reprovou"
}
principal "$@"
