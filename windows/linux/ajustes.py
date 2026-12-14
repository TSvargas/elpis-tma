"""Gera as cópias dos comandos do dotfiles que rodam no Windows.

    python ajustes.py ORIGEM DESTINO LINUX

ORIGEM   bin/bin do clone; não é alterado.
DESTINO  pasta das cópias.
LINUX    onde o prelúdio está instalado, no formato do Git Bash (/c/Users/...).

Cada comando é o original mais as trocas de AJUSTES. Uma troca cujo texto antigo não aparece
exatamente uma vez para tudo, com código 1 e sem gravar nada: o original mudou no repositório e o
ajuste precisa ser revisto à mão. Comando sem trocas entra como está, porque os outros o procuram na
própria pasta.
"""
from pathlib import Path
import sys

# ---------- handoff ----------

CARREGAR_VELHO = '''  est="$(jq -r .est "$f")"; titulo="$(jq -r .titulo "$f")"; dir="$(jq -r .dir "$f")"
  prefixo="$(jq -r .prefixo "$f")"; limite_s="$(jq -r .limite_s "$f")"; senior="$(jq -r .senior "$f")"
  mapfile -t escopo < <(jq -r '.escopo[]' "$f")
  mapfile -t mcps < <(jq -r '(.mcps // [])[]' "$f")
  trabalhador="$(jq -r '.trabalhador // false' "$f")"
  modelo="$(jq -r '.modelo // empty' "$f")"
  esforco="$(jq -r '.esforco // empty' "$f")"
  papel="$(jq -r '.papel // (if .trabalhador then "worker" else "chief" end)' "$f")"
  controlado="$(jq -r 'if .controlado != null then .controlado else (.trabalhador // false) end' "$f")"
  profundidade="$(jq -r '.profundidade // 1' "$f")"
  sem_memoria="$(jq -r '.sem_memoria // false' "$f")"
'''
CARREGAR_NOVO = '''  # Windows: um jq só; cada processo custa cerca de 0,1 s e o espera passa aqui duas vezes por despacho.
  local -a c
  mapfile -d '' -t c < <(jq -j '
    [.est, .titulo, .dir, .prefixo, .limite_s, .senior, (.trabalhador // false), (.modelo // ""), (.esforco // ""),
     (.papel // (if .trabalhador then "worker" else "chief" end)),
     (if .controlado != null then .controlado else (.trabalhador // false) end),
     (.profundidade // 1), (.sem_memoria // false), (.escopo | length)] + .escopo + (.mcps // []) |
    map("\\(.)\\u0000") | add' "$f")
  est=${c[0]}; titulo=${c[1]}; dir=${c[2]}; prefixo=${c[3]}; limite_s=${c[4]}; senior=${c[5]}; trabalhador=${c[6]}
  modelo=${c[7]}; esforco=${c[8]}; papel=${c[9]}; controlado=${c[10]}; profundidade=${c[11]}; sem_memoria=${c[12]}
  escopo=("${c[@]:14:c[13]}"); mcps=("${c[@]:14+c[13]}")
'''

RETRATO_VELHO = '''  { git -C "$top" -c core.quotePath=false diff --name-only --no-renames "$base"
    git -C "$top" -c core.quotePath=false ls-files --others --exclude-standard; } |
    LC_ALL=C sort -u | while IFS= read -r p; do
      if [ -f "$top/$p" ]; then printf '%s\\t%s\\n' "$(git -C "$top" hash-object -- "$p")" "$p"
      else printf 'apagado\\t%s\\n' "$p"; fi
    done
'''
RETRATO_NOVO = '''  # Windows: um hash-object para todos; um por arquivo estouraria os 30 s do hook num repositório sujo.
  local -a lista existem=() hashes=()
  mapfile -t lista < <({ git -C "$top" -c core.quotePath=false diff --name-only --no-renames "$base"
    git -C "$top" -c core.quotePath=false ls-files --others --exclude-standard; } | LC_ALL=C sort -u)
  for p in "${lista[@]}"; do [ ! -f "$top/$p" ] || existem+=("$p"); done
  [ ${#existem[@]} -eq 0 ] ||
    mapfile -t hashes < <(printf '%s\\n' "${existem[@]}" | git -C "$top" hash-object --stdin-paths)
  # Um arquivo ilegível interrompe o lote; um a um, só ele fica sem hash.
  [ ${#hashes[@]} -eq ${#existem[@]} ] || { hashes=(); for p in "${existem[@]}"; do hashes+=("$(git -C "$top" hash-object -- "$p")"); done; }
  local i=0
  for p in "${lista[@]}"; do
    if [ "$p" = "${existem[i]-}" ]; then printf '%s\\t%s\\n' "${hashes[i]}" "$p"; i=$((i + 1))
    else printf 'apagado\\t%s\\n' "$p"; fi
  done
'''

FECHAR_JANELA_VELHO = '''    vivo "$pid" || return 0
    cmd="$(tr '\\0' ' ' < "/proc/$pid/cmdline" 2> /dev/null || true)"
    if [ "$cmd" = "sleep infinity " ]; then kill "$pid" 2> /dev/null || true; return 0; fi
    [[ $cmd == *" _rodar $2 " ]] || return 0
    pkill -TERM -P "$pid" 2> /dev/null || true
'''
FECHAR_JANELA_NOVO = '''    pid_msys "$pid" || return 0
    cmd="$(tr '\\0' ' ' < "/proc/$REPLY/cmdline" 2> /dev/null || true)"
    [[ $cmd == *" _rodar $2 " ]] || return 0
    pkill -TERM -P "$REPLY" 2> /dev/null || true
'''

FECHAR_VELHO = '''  while vivo "$pai"; do
    case $(cat "$d/status" 2>/dev/null) in
      concluido|falhou|limite)
'''
FECHAR_NOVO = '''  local s
  while vivo "$pai"; do
    # Windows: leitura sem abrir processo. O laço dura o despacho inteiro.
    s=""; read -r s 2> /dev/null < "$d/status" || true
    case $s in
      concluido|falhou|limite)
'''

# O hook de permissão roda a cada ferramenta do Claude: sai antes de carregar o registro de motores.
REGISTRO_VELHO = '''motores_json="$(python3 "$ORISON_MOTORES_LIB")" || erro "não consegui carregar o registro de motores."
'''
REGISTRO_NOVO = '''case ${1:-} in
  _claude_permissao|_agy_permissao) motores_json='{}' ;;
  *) motores_json="$(python3 "$ORISON_MOTORES_LIB")" || erro "não consegui carregar o registro de motores." ;;
esac
'''

EVENTO = '''  # Windows: programa nativo não herda o descritor 3; o evento vai por arquivo.
  local evento
  evento="$(mktemp)"
  cat > "$evento"
'''
LER_EVENTO = '''    evento = Path(sys.argv[2])
    event = json.loads(evento.read_text(encoding='utf-8'))
    evento.unlink()
'''

HANDOFF = [
    ('set -euo pipefail\n# Diretivas da linha 2',
     'set -euo pipefail\nsource "@LINUX@/preludio.sh"\n# Diretivas da linha 2'),
    ('event["tool_name"] != "Bash"', 'event["tool_name"] not in ("Bash", "PowerShell")'),
    (REGISTRO_VELHO, REGISTRO_NOVO),
    (CARREGAR_VELHO, CARREGAR_NOVO),
    # O arquivo pid guarda o PID do Windows: painel, arc, compact-estado e o OCC também o leem.
    (FECHAR_JANELA_VELHO, FECHAR_JANELA_NOVO),
    ('rodando) vivo "$pid" ||', 'rodando) pid_msys "$pid" ||'),
    ('  echo $$ > "$d/pid"\n', '  echo "$(< "/proc/$$/winpid")" > "$d/pid"\n'),
    # exec troca o PID do Windows, e quem espera a janela fechar procuraria um processo que não existe.
    ('    [ "$controlado" != true ] || return 0\n    exec sleep infinity\n',
     '    [ "$controlado" != true ] || return 0\n    sleep infinity\n'),
    ('  echo "$status" > "$d/status"\n  exec sleep infinity\n', '  echo "$status" > "$d/status"\n  sleep infinity\n'),
    (RETRATO_VELHO, RETRATO_NOVO),
    (FECHAR_VELHO, FECHAR_NOVO),
    ('        return ;;\n    esac\n    sleep 0.1\n  done\n}\n', '        return ;;\n    esac\n    sleep 0.5\n  done\n}\n'),
    # Caminhos: o git responde C:/..., o bash usa /c/..., e o agente pode escrever C:\\... ou src\\app.
    ('  [ -z "$dir_meta" ] || topo="$(git -C "$dir_meta" rev-parse --show-toplevel 2> /dev/null || true)"\n',
     '  [ -z "$dir_meta" ] || topo="$(git -C "$dir_meta" rev-parse --show-toplevel 2> /dev/null || true)"\n'
     '  posix "$topo"; topo=$REPLY\n'),
    ('    for e in "$@"; do\n      if [[ $e == /* ]]; then\n        # Escopo absoluto',
     '    for e in "$@"; do\n      posix "$e"; e=$REPLY\n      if [[ $e == /* ]]; then\n        # Escopo absoluto'),
    ('          --escopo) [ -z "$2" ] || escopo+=("$2") ;;\n          --requer)',
     '          --escopo) [ -z "$2" ] || { posix "$2"; escopo+=("$REPLY"); } ;;\n          --requer)'),
    ('--escopo) [ -z "$2" ] || escopo+=("$2") ;; --dir) dir=$2 ;; --limite)',
     '--escopo) [ -z "$2" ] || { posix "$2"; escopo+=("$REPLY"); } ;; --dir) dir=$2 ;; --limite)'),
    ('--arg titulo "$titulo" --arg dir "$dir" --arg prefixo "$prefixo"',
     '--arg titulo "$titulo" --arg dir "$(cygpath -w "$dir")" --arg prefixo "$prefixo"'),
    ('''  jq -e --arg thread "$(cat "$d/thread")" --arg cwd "$dir" '
    .session_id == $thread and .cwd == $cwd and''',
     '''  jq -e --arg thread "$(cat "$d/thread")" --arg cwd "$dir" '
    def caminho: gsub("\\\\\\\\"; "/") | ascii_downcase;
    .session_id == $thread and (.cwd | caminho) == ($cwd | caminho) and'''),
    ("os.environ.get('HANDOFF_AGY_RAIZES_ADICIONAIS', '').split(':')",
     "os.environ.get('HANDOFF_AGY_RAIZES_ADICIONAIS', '').split(os.pathsep)"),
    # ~/Elpis é um link para a pasta de trabalho, que também guarda o clone da Orison e as investigações.
    ("roots = [Path.home() / 'Elpis', Path.home() / 'Palantir']\n",
     "roots = [Path.home() / 'Elpis', Path.home() / 'Palantir']\n"
     "trabalho = roots[0].resolve().parent\n"
     "roots += [trabalho] if trabalho != Path.home().resolve() else []\n"),
    # Evento dos hooks de permissão.
    ('''  python3 - "$estado/$id/meta.json" 3<&0 <<'PY'\n''',
     EVENTO + '''  python3 - "$estado/$id/meta.json" "$evento" <<'PY'\n'''),
    ('''  python3 - "$estado/$1/meta.json" 3<&0 <<'PY'\n''',
     EVENTO + '''  python3 - "$estado/$1/meta.json" "$evento" <<'PY'\n'''),
    ('''    role = str(meta.get('papel') or 'worker')
    event = json.load(os.fdopen(3))
''', '''    role = str(meta.get('papel') or 'worker')
''' + LER_EVENTO),
    ('''    meta = json.loads(Path(sys.argv[1]).read_text())
    event = json.load(os.fdopen(3))
''', '''    meta = json.loads(Path(sys.argv[1]).read_text())
''' + LER_EVENTO),
    # O Codex abre o notify como programa nativo; o JSON dele não passa inteiro direto ao bash.exe.
    ('''    -c "notify=[\\"$eu\\", \\"_fim\\", \\"$id\\"]" "$prompt"
''', '''    -c "notify=[\\"python.exe\\", \\"-X\\", \\"utf8\\", \\"$(cygpath -m "$ORISON_LANCADOR")\\", \\"--bash\\", \\"$(cygpath -m "$eu")\\", \\"_fim\\", \\"$id\\"]" "$prompt"
'''),
    ('''  node_bin="$(command -v node 2>/dev/null || ls -1dv "$HOME/.nvm/versions/node"/*/bin/node 2>/dev/null | tail -n 1 || echo node)"
''', '''  node_bin=node
'''),
    ('''python3 - "$d/stop.json" "$modelo" "$esforco" "$HOME/bin/occ-event" 2>/dev/null''',
     '''python3 - "$d/stop.json" "$modelo" "$esforco" "$HOME/dotfiles/bin/bin/occ-event" 2>/dev/null'''),
    # A notificação do Windows leva cerca de 1 s e o status manda fechar a janela: ela vem antes.
    ('''  echo "$s" > "$d/status"
  notify-send "AGY ($papel): $s" "$titulo" 2>/dev/null || true
''', '''  notify-send "AGY ($papel): $s" "$titulo" 2>/dev/null || true
  echo "$s" > "$d/status"
'''),
    ('''  echo "$s" > "$d/status"
  notify-send "Claude ($papel): $s" "$titulo" 2>/dev/null || true
''', '''  notify-send "Claude ($papel): $s" "$titulo" 2>/dev/null || true
  echo "$s" > "$d/status"
'''),
    # O relatório íntegro do agy é achado pela pasta do transcript, que chega como C:\\...
    ('''    if [ -n "$tp" ] && [ -f "${tp%/*}/transcript_full.jsonl" ]; then
''', '''    posix "$tp"; tp=$REPLY
    if [ -n "$tp" ] && [ -f "${tp%/*}/transcript_full.jsonl" ]; then
'''),
    # A cópia do Linux traria de volta os caminhos e as regras do autor.
    ('''      cp -f "$HOME/dotfiles/snapshots/gemini/antigravity-cli/settings.json" "$HOME/.gemini/antigravity-cli/settings.json" 2>/dev/null || true
''', '''      : # Windows: quem aplica este arquivo é o aplicar.ps1
'''),
]

# ---------- transfer ----------

TRANSFER = [
    # git, cartao, arc e handoff levam mais tempo para abrir no Windows, e "indisponível" vai para o dossiê.
    ('capture_output=True, text=True, timeout=4)\n        return r.stdout.strip()',
     'capture_output=True, text=True, timeout=30)\n        return r.stdout.strip()'),
    ('stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3).returncode',
     'stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15).returncode'),
    # Quem conversa no VS Code recebe a aba no VS Code, pelo link da própria extensão.
    ('            subprocess.run(cmd, env=env, check=True, timeout=10, stdout=subprocess.DEVNULL)\n',
     '            if a.para == "claude" and os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-vscode":\n'
     '                import urllib.parse\n'
     '                os.startfile("vscode://anthropic.claude-code/open?prompt=" + urllib.parse.quote(prompt, safe=""))\n'
     '                print("Link entregue ao VS Code. Na primeira vez ele pergunta se o Claude Code pode abrir o link, e só o usuário "\n'
     '                      "confirma. A aba nova traz o texto pronto: falta ele apertar Enter. Se nada abrir, o texto está em "\n'
     '                      f"{p / \'prompt.txt\'}", file=sys.stderr)\n'
     '            else:\n'
     '                subprocess.run(cmd, env=env, check=True, timeout=30, stdout=subprocess.DEVNULL)\n'),
    # O agente escreve /c/Users/... no Git Bash; para o Python isso seria C:\\c\\Users.
    ('if not Path(caminho).exists():', 'if not Path(re.sub(r"^/([A-Za-z])/", r"\\1:/", caminho)).exists():'),
    # O shell -ic carregava o PATH do .zshrc. Aqui o motor.py entrega à CLI o ambiente do usuário.
    ('motor = [shutil.which(a.para) or a.para] +', 'motor = [a.para] +'),
    ('''shell, "-ic", 'exec "$@"', Path(shell).name] + motor''', '''"env", "ORISON_CHIEF=1"] + motor'''),
]

# O git responde C:/..., e o caminho do cartão também é lido por programa nativo.
CARTAO = [
    ('set -uo pipefail\n', 'set -uo pipefail\nsource "@LINUX@/preludio.sh"\n'),
    ('(cd "${1:-.}" && pwd)', '(cd "${1:-.}" && pwd -W)'),
]

WF = [
    # O Windows responde st_mode e st_ctime_ns diferentes para o arquivo aberto e para o caminho, sem que
    # ele tenha mudado. Volume, índice, tamanho e data de modificação continuam na comparação.
    ('''    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)
''', '''    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
'''),
    # Escopo não passa por atalho nem troca de disco. O Python vê a junction, o atalho comum do Windows,
    # como pasta, e "D:nome" ignora a raiz do projeto.
    ("""any(c in '*?[]"\\\\' or""", """any(c in '*?[]"\\\\:' or"""),
    ('        valid = stat.S_ISREG(mode) if i == len(parts) - 1 else stat.S_ISDIR(mode)\n',
     '        valid = stat.S_ISREG(mode) if i == len(parts) - 1 else stat.S_ISDIR(mode) and not path.is_junction()\n'),
    # Não há bit de execução: todo arquivo parece executável, e .py e .sh precisam do interpretador.
    ('if path.is_file() and not os.access(path, os.X_OK):', 'if path.is_file():'),
]

# ---------- arc e piece ----------

# Não há número de janela no Windows: o arc é da sessão. O hook a recebe no evento; o comando, no ambiente.
# O 1 é do kitten da camada, igual para todas as sessões.
ARC = [("""    window = os.environ.get('KITTY_WINDOW_ID', '')
    if window:
        return f'w{window}'
""", """    window = os.environ.get('KITTY_WINDOW_ID', '')
    if window and window != '1':
        return f'w{window}'
    session = session or os.environ.get('CLAUDE_CODE_SESSION_ID') or os.environ.get('CODEX_THREAD_ID') or ''
""")]

PIECE = [
    # As instruções globais desta máquina são geradas a partir de windows/instrucoes da base própria.
    ("GLOBAL_INSTRUCTIONS = ('.claude/CLAUDE.md', '.codex/AGENTS.md', 'roles/worker.md')",
     "GLOBAL_INSTRUCTIONS = ('.claude/CLAUDE.md', '.codex/AGENTS.md', 'roles/worker.md', 'windows/instrucoes/claude.md',\n"
     "                       'windows/instrucoes/codex.md', 'windows/instrucoes/agy.md')"),
    ('path = str(Path(target).expanduser())', 'path = Path(target).expanduser().as_posix()'),
    # Tira o ":linha" do fim do alvo sem cortar no "C:".
    ("path = Path(str(candidate).split(':')[0]).expanduser()",
     "path = Path(re.sub(r'(?<!^[A-Za-z]):.*', '', str(candidate))).expanduser()"),
]

# ---------- máquina ----------

THEME = [
    # Sem Kitty nem zsh; o do Yazi cria links e o do Windows Terminal grava no repositório. O theme-windows.py
    # entrega aos programas daqui o que os outros geram.
    ('    for arq in sorted(ADAPTADORES.glob("*.py")):\n',
     '    fora = ("kitty", "zsh", "yazi", "windows_terminal")\n'
     '    do_windows = Path(__file__).resolve().parents[1] / "theme-windows.py"\n'
     '    for arq in [*sorted(p for p in ADAPTADORES.glob("*.py") if p.stem not in fora), do_windows]:\n'),
]

SCREEN_TIME = [
    ('def default_history_path() -> Path:\n', '''def eventos_do_windows(now_secs: int) -> list[dict[str, int]]:
    """Tela ligada com o usuário na sessão, no formato do GNOME Shell, a partir do log de eventos do sistema."""
    import re
    import subprocess
    # Fim da suspensão, tela ligada e logon; suspensão, tela desligada, desligamento e logoff
    estados = {("Power", 107): 1, ("Power", 507): 1, ("Winlogon", 7001): 1,
               ("Power", 42): 0, ("Power", 506): 0, ("General", 13): 0, ("Winlogon", 7002): 0}
    filtro = " or ".join(f"EventID={numero}" for _, numero in estados)
    xml = subprocess.run(["wevtutil", "qe", "System", "/f:xml",
                          f"/q:*[System[({filtro}) and TimeCreated[timediff(@SystemTime) <= 777600000]]]"],
                         capture_output=True).stdout.decode("utf-8", "replace")
    eventos = re.findall(r"Provider Name='Microsoft-Windows-(?:Kernel-)?(\\w+)'.*?<EventID[^>]*>(\\d+)<.*?SystemTime='([^'.]+)", xml)
    historico, atual = [], 0
    for quando, origem, numero in sorted((hora, origem, int(numero)) for origem, numero, hora in eventos):
        novo = estados.get((origem, numero))
        segundos = int(dt.datetime.fromisoformat(quando.rstrip("Z") + "+00:00").timestamp())
        if novo is not None and novo != atual and segundos <= now_secs:
            historico.append({"oldState": atual, "newState": novo, "wallTimeSecs": segundos})
            atual = novo
    return historico


def default_history_path() -> Path:
'''),
    ('        raw = json.loads(history_path.read_text(encoding="utf-8"))\n    except (OSError, ValueError):\n',
     '        raw = (json.loads(history_path.read_text(encoding="utf-8")) if history_path != default_history_path()\n'
     '               else eventos_do_windows(now_secs))\n    except (OSError, ValueError):\n'),
]

REMOTO = [
    # dtach não existe aqui. O psmux, um tmux para Windows, guarda as sessões sem pasta de sockets.
    ('''dir="/run/user/$(id -u)/remoto"   # tmpfs do usuário; some no logout/reboot
mkdir -p "$dir"
chmod 700 "$dir"
''', '''command -v psmux > /dev/null || { echo "remoto: falta o psmux (scoop install psmux)." >&2; exit 127; }
'''),
    ('''  shopt -s nullglob
  sessions=()
  for s in "$dir"/*; do [ -S "$s" ] && sessions+=("$(basename "$s")"); done
''', '''  mapfile -t sessions < <(psmux list-sessions -F '#{session_name}' 2> /dev/null | tr -d '\\r')
'''),
    ('''# -A cria ou anexa · -z deixa o Ctrl+Z para o programa · -r winch redesenha ao anexar
exec dtach -A "$dir/$name" -z -r winch "$@"
''', '''# -A cria ou anexa; remoto.conf deixa todas as teclas para o programa
exec psmux -f "$(cygpath -w "@LINUX@/remoto.conf")" new-session -A -s "$name" "$@"
'''),
]

AJUSTES = {
    'handoff': HANDOFF,
    'despachar': [],
    'verificar': [('passou="${passou:-0}"\n', 'source "@LINUX@/preludio.sh"\npassou="${passou:-0}"\n')],
    'arc': ARC,
    'piece': PIECE,
    'handoff-audit': [],
    'runtime-label': [],
    'transfer': TRANSFER,
    'compact-estado': [],
    'cartao': CARTAO,
    'wf': WF,
    'theme': THEME,
    'screen-time': SCREEN_TIME,
    'remoto': REMOTO,
}


def gerar(origem, linux):
    """Devolve {nome: texto} ou levanta ValueError com todas as trocas que não casaram."""
    textos, falhas = {}, []
    for nome, trocas in AJUSTES.items():
        arquivo = Path(origem, nome)
        if not arquivo.is_file():
            falhas.append(f'{nome}: ausente em {origem}')
            continue
        texto = arquivo.read_text(encoding='utf-8')
        for velho, novo in trocas:
            vezes = texto.count(velho)
            if vezes != 1:
                falhas.append(f'{nome}: texto aparece {vezes} vez(es), esperada 1: {velho.strip().splitlines()[0][:100]}')
                continue
            texto = texto.replace(velho, novo.replace('@LINUX@', linux))
        textos[nome] = texto
    if falhas:
        raise ValueError('\n'.join(falhas))
    return textos


def main():
    origem, destino, linux = sys.argv[1:]
    try:
        textos = gerar(origem, linux)
    except ValueError as erro:
        print(f'O original mudou e o ajuste não casa mais:\n{erro}', file=sys.stderr)
        return 1
    Path(destino).mkdir(parents=True, exist_ok=True)
    for nome, texto in textos.items():
        Path(destino, nome).write_text(texto, encoding='utf-8', newline='\n')
    print(f'{len(textos)} comando(s) em {destino}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
