#!/usr/bin/env python3
"""Testa a camada Linux (hook-windows.py e linux/) sem instalar nada e sem tocar no estado real.

    python -X utf8 testes/camada.py

Confere os hooks do dotfiles do jeito que o Claude e o Codex os chamam, e o que a camada promete aos
scripts: argumentos intactos, caminhos, processos, travas e cópias ajustadas.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib

WINDOWS = Path(__file__).resolve().parents[1]
CASA = Path.home()
CLONE = CASA / 'dotfiles/bin/bin'
TEMP = Path(tempfile.mkdtemp(prefix='camada-'))
BASH = r'C:\Program Files\Git\usr\bin\bash.exe'
contagem = {True: 0, False: 0}

# Uma instalação completa numa pasta temporária, com as cópias ajustadas
LANCADOR = TEMP / 'orison/hook-windows.py'
shutil.copytree(WINDOWS / 'linux', TEMP / 'orison/linux', ignore=shutil.ignore_patterns('__pycache__'))
shutil.copy(WINDOWS / 'hook-windows.py', LANCADOR)
LINUX_BASH = '/' + str(TEMP)[0].lower() + (TEMP / 'orison/linux').as_posix()[2:]
subprocess.run([sys.executable, '-X', 'utf8', WINDOWS / 'linux/ajustes.py', CLONE, TEMP / 'orison/linux/bin', LINUX_BASH],
               check=True, stdout=subprocess.DEVNULL)


def checa(nome, certo, detalhe=''):
    contagem[bool(certo)] += 1
    print('ok     ' if certo else 'FALHA  ', nome, '' if certo else detalhe, sep='')


def ambiente(**extra):
    fora = ('PYTHONUTF8', 'KITTY_WINDOW_ID', 'KITTY_LISTEN_ON', 'HANDOFF_PARENT')
    return {k: v for k, v in os.environ.items() if k not in fora} | {
        'XDG_STATE_HOME': str(TEMP / 'estado'), 'ESCRITA_EXTERNA_ESTADO': str(TEMP / 'escrita'), 'ARC_SEM_COTAS': '1'} | extra


def rodar(*args, entrada=None, env=None):
    return subprocess.run([sys.executable, '-X', 'utf8', str(LANCADOR), *map(str, args)], capture_output=True, timeout=60,
                          input=None if entrada is None else entrada.encode(), env=env or ambiente())


def hook(script, *args, evento=None, env=None):
    entrada = evento if isinstance(evento, str) else json.dumps(evento or {}, ensure_ascii=False)
    return rodar('--hook', CLONE / script, *args, entrada=entrada, env=env)


def script(nome, texto):
    (TEMP / nome).write_text(texto, encoding='utf-8', newline='\n')
    return TEMP / nome


# ---------- trava de escrita externa ----------
def escrita(servico, operacao, entrada=None, env=None):
    r = hook('escrita-externa', 'hook', env=env, evento={
        'hook_event_name': 'PreToolUse', 'tool_name': f'mcp__{servico}__{operacao}', 'tool_input': entrada or {}})
    saida = r.stdout.decode().strip()
    decisao = json.loads(saida)['hookSpecificOutput']['permissionDecision'] if saida else 'passa'
    return decisao if r.returncode == 0 and not r.stderr else f'código {r.returncode}: {r.stderr.decode()[-200:]}'


for servico, operacao, entrada, esperado in (
        ('claude_ai_Gmail', 'search_threads', None, 'passa'), ('claude_ai_Gmail', 'create_draft', None, 'passa'),
        ('claude_ai_Gmail', 'send_message', None, 'ask'), ('claude_ai_Google_Calendar', 'create_event', None, 'ask'),
        ('plugin_Notion_notion', 'notion-search', None, 'passa'), ('plugin_Notion_notion', 'notion-delete-pages', None, 'deny'),
        ('plugin_Notion_notion', 'notion-update-page', {'allow_deleting_content': True}, 'deny'),
        ('rea', 'open_binary', None, 'passa')):
    obtido = escrita(servico, operacao, entrada)
    checa(f'escrita externa: {servico}.{operacao} dá {esperado}', obtido == esperado, obtido)
with concurrent.futures.ThreadPoolExecutor(8) as varios:
    juntos = list(varios.map(lambda _: escrita('claude_ai_Gmail', 'create_draft'), range(8)))
registro = [json.loads(linha) for p in (TEMP / 'escrita').glob('*.jsonl') for linha in p.read_text(encoding='utf-8').splitlines()]
# Sob carga, quem espera demais pela trava pergunta ao usuário; o que não pode é passar sem registro
checa('escrita externa: de 8 hooks ao mesmo tempo, nenhum passa sem registro',
      set(juntos) <= {'passa', 'ask'} and 'passa' in juntos
      and sum(r['operacao'] == 'create_draft' for r in registro) == 1 + juntos.count('passa'), (juntos, len(registro)))
checa('escrita externa: política ausente pergunta, não libera',
      escrita('claude_ai_Gmail', 'send_message', env=ambiente(ESCRITA_EXTERNA_POLITICA=str(TEMP / 'nao-existe.toml'))) == 'ask')
dono = subprocess.Popen([sys.executable, '-c', 'import msvcrt, os, sys, time; fd = os.open(sys.argv[1], os.O_RDWR); '
                         'os.lseek(fd, 0x7FFFFFF0, 0); msvcrt.locking(fd, msvcrt.LK_LOCK, 1); print(1, flush=True); time.sleep(20)',
                         str(TEMP / 'escrita/.lock')], stdout=subprocess.PIPE)
dono.stdout.readline()
inicio = time.monotonic()
decisao, durou = escrita('claude_ai_Gmail', 'create_draft'), time.monotonic() - inicio
dono.kill()
checa('escrita externa: trava ocupada pergunta antes do limite de 15 s do hook', decisao == 'ask' and durou < 12, (decisao, durou))

# Só o usuário, num terminal, concede exceção. O console faz o papel do terminal, e a concessão fica em TEMP
def autorizar(terminal=True, **marca):
    agente = ('CLAUDE', 'CODEX_', 'GEMINI_', 'AGY_', 'ANTIGRAVITY_')
    env = {k: v for k, v in ambiente().items() if not k.startswith(agente)} | marca
    comando = [sys.executable, '-X', 'utf8', str(LANCADOR), '--comando', 'escrita-externa', 'autorizar', 'asaas', 'delete /customers/*']
    with open('CONIN$', 'rb', buffering=0) as entrada, open('CONOUT$', 'wb', buffering=0) as tela:
        console = {'stdin': entrada, 'stdout': tela, 'stderr': tela} if terminal else {'capture_output': True}
        return subprocess.run(comando, env=env, timeout=60, **console).returncode


marcas = ('CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CODEX_THREAD_ID', 'HANDOFF_PARENT', 'AGY_TESTE')
checa('autorização: recusada sem terminal e em sessão de agente',
      [autorizar(terminal=False), *(autorizar(**{m: '1'}) for m in marcas)] == [3] * (1 + len(marcas)))
checa('autorização: aceita no terminal do usuário', autorizar() == 0)
with concurrent.futures.ThreadPoolExecutor(6) as varios:
    usos = sorted(varios.map(lambda i: rodar('--comando', 'escrita-externa', 'guarda', 'asaas', 'delete', f'/customers/{i}').returncode, range(6)))
checa('autorização: um uso não serve a duas operações simultâneas', usos == [0, 3, 3, 3, 3, 3], usos)

# ---------- estado depois da compactação, arc e piece ----------
transcript = script('t.jsonl', '{"type":"system","subtype":"compact_boundary","timestamp":"2026-01-01T00:00:00Z"}\n' * 4)
r = hook('compact-estado', evento={'source': 'compact', 'cwd': str(WINDOWS), 'transcript_path': str(transcript)})
saida = r.stdout.decode()
checa('compact-estado: mostra o commit de um repositório em pasta com acento', r.returncode == 0 and 'HEAD: ' in saida, r.stderr)
checa('compact-estado: da segunda compactação em diante pede a transfer', 'TRANSFER obrigatória' in saida)
checa('compact-estado: fora da compactação não diz nada', hook('compact-estado', evento={'source': 'startup'}).stdout == b'')

sessao = {'session_id': 's-teste', 'cwd': str(WINDOWS), 'prompt': 'oi', 'transcript_path': str(transcript)}
abre = hook('arc', 'hook', 'claude', evento=sessao | {'hook_event_name': 'UserPromptSubmit'})
atual = rodar('--comando', 'arc', 'atual', env=ambiente(CLAUDE_CODE_SESSION_ID='s-teste')).stdout.decode()
fecha = hook('arc', 'hook', 'claude', evento=sessao | {'hook_event_name': 'Stop'})
checa('arc: o hook abre e fecha sem erro', not (abre.returncode or fecha.returncode or abre.stderr or fecha.stderr), (abre.stderr, fecha.stderr))
checa('arc: o comando acha o arc da própria sessão', atual.startswith('arc-') and atual.endswith('-ss-teste\n'), atual)
checa('arc: o fechamento entra no registro', any((TEMP / 'estado').rglob('arcs.jsonl')))
# O Codex não repassa o ambiente aos hooks: a sessão delegada é reconhecida pelo motor.py que a abriu
evento = json.dumps({'session_id': 's-delegada', 'cwd': str(WINDOWS), 'prompt': 'oi', 'hook_event_name': 'UserPromptSubmit'})
abre = 'import subprocess, sys; subprocess.run([sys.executable, "-X", "utf8", *sys.argv[1].split("|")], input=sys.argv[2].encode())'
partes = '|'.join(map(str, [LANCADOR, '--hook', CLONE / 'arc', 'hook', 'codex']))
for marca, esperado in ((['motor.py', 'codex', 'x', '261214-000000-codex'], False), ([], True)):
    subprocess.run([sys.executable, '-c', abre, partes, evento, *marca], env=ambiente(), timeout=60)
    abriu = any((TEMP / 'estado').rglob('*s-delegada*'))
    checa(f'arc: sessão {"do usuário abre" if esperado else "delegada não abre"} um arc', abriu == esperado)
projeto = TEMP / 'projeto'
subprocess.run(['git', 'init', '-q', projeto], check=True)
for alvo in (CASA / 'Elpis/windows/instrucoes/claude.md', CLONE.parents[1] / 'claude/.claude/CLAUDE.md'):
    r = rodar('--comando', 'piece', 'propor', '--arc', 'x', '--tipo', 'instrucao', '--alvo', alvo, '--dir', projeto,
              '--problema', 'p', '--mudanca', 'm')
    checa(f'piece: {alvo.parent.name}/{alvo.name} nasce reservado ao usuário', b' founder ' in r.stdout, r.stdout + r.stderr)
(projeto / 'x.py').touch()
r = rodar('--comando', 'piece', 'propor', '--arc', 'x', '--tipo', 'hook', '--alvo', f'{projeto / "x.py"}:12', '--reservado',
          '--problema', 'p', '--mudanca', 'm')
checa('piece: o cartão vai para o projeto do alvo', str(projeto) in r.stdout.decode(), r.stdout)

# ---------- arquivo ausente ----------
sumiu = CASA / 'dotfiles-sumiu/arc'
r = rodar('--hook', sumiu, 'hook')
checa('hook sem script: passa calado, não bloqueia', (r.returncode, r.stdout, r.stderr) == (0, b'', b''), r)
r = rodar('--avisa', sumiu)
checa('início de sessão sem script: avisa', r.returncode == 0 and b'systemMessage' in r.stdout, r)
checa('comando sem script: acusa com 127', rodar(sumiu).returncode == 127)

# ---------- argumentos e caminhos ----------
DIFICEIS = ['a b', 'aspas "duplas"', "apóstrofo d'água", 'barra final\\', '', '{a,b}', '*', '%PATH%', 'linha 1\nlinha 2', '-n', '--',
            '$HOME `x` $(y)', 'acentuação ✓', '/payments', 'C:\\pasta\\x', '[.[] | "\\(.a)"]']
eco = script('eco', '#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n')
eco_bash = script('eco-bash', f'#!/usr/bin/env bash\npython3 "{eco.as_posix()}" "$@"\n')
pede = script('pede', '#!/usr/bin/env python3\nimport json, subprocess, sys\n'
              'sys.stdout.write(subprocess.run([sys.argv[1], *json.loads(sys.argv[2])], capture_output=True, text=True).stdout)\n')
for nome, r in (('nativo para Python', rodar(eco, *DIFICEIS)), ('nativo para bash', rodar('--bash', eco_bash, *DIFICEIS)),
                ('Python para bash', rodar(pede, eco_bash, json.dumps(DIFICEIS)))):
    checa(f'argumentos intactos: {nome}', r.returncode == 0 and json.loads(r.stdout or 'null') == DIFICEIS, r.stdout + r.stderr)
r = rodar('--bash', script('caminhos', '#!/usr/bin/env bash\npython3 "$1" /c/Users /tmp/x relativo /payments\n'), eco)
traduzidos = json.loads(r.stdout or 'null')
checa('caminhos do Git Bash chegam ao Python no formato do Windows', traduzidos and traduzidos[0] == 'c:/Users'
      and traduzidos[1].lower() == Path(tempfile.gettempdir(), 'x').as_posix().lower() and traduzidos[2:] == ['relativo', '/payments'], r.stdout)
r = rodar('--bash', script('jq', '#!/usr/bin/env bash\nmapfile -t l < <(jq -r ".[]" <<< \'["a","b"]\'); printf "<%s>" "${l[@]}"\n'))
checa('jq não deixa \\r no fim das linhas', r.stdout == b'<a><b>', r.stdout)

# ---------- processos ----------
vivo = script('vivo', '#!/usr/bin/env python3\nimport os, sys\ntry:\n    os.kill(int(sys.argv[1]), 0); print("vivo")\n'
              'except PermissionError:\n    print("vivo")\nexcept ProcessLookupError:\n    print("morto")\n')
outro = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
checa('kill 0 só pergunta: processo vivo', rodar(vivo, outro.pid).stdout == b'vivo\n' and outro.poll() is None)
outro.kill()
outro.wait()
checa('kill 0 reconhece processo encerrado', rodar(vivo, outro.pid).stdout == b'morto\n')
neto = script('neto', '#!/usr/bin/env bash\npython3 -c "import os, time; print(os.getpid(), flush=True); time.sleep(60)"\n')
grupo = script('grupo', '#!/usr/bin/env python3\nimport os, signal, subprocess, sys\n'
               'p = subprocess.Popen([sys.argv[1]], stdout=subprocess.PIPE, text=True, start_new_session=True)\n'
               'print(p.stdout.readline().strip(), flush=True); os.killpg(p.pid, signal.SIGTERM); p.wait()\n')
pid = rodar(grupo, neto).stdout.decode().strip()
time.sleep(0.5)
checa('encerrar o grupo alcança o neto aberto pelo bash', pid.isdigit() and rodar(vivo, pid).stdout == b'morto\n', pid)
trava = script('trava', '#!/usr/bin/env python3\nimport fcntl, sys\na, b = (open(sys.argv[1], "w") for _ in "ab")\n'
               'fcntl.flock(a, fcntl.LOCK_EX)\ntry:\n    fcntl.flock(b, fcntl.LOCK_EX | fcntl.LOCK_NB); print("passou")\n'
               'except BlockingIOError:\n    print("ocupada")\nfcntl.flock(a, fcntl.LOCK_UN); fcntl.flock(b, fcntl.LOCK_EX | fcntl.LOCK_NB); print("livre")\n')
checa('flock: exclusiva, sem espera e liberada', rodar(trava, TEMP / 'trava.lock').stdout == b'ocupada\nlivre\n')

# ---------- despacho ----------
camada = runpy.run_path(str(LANCADOR))
checa('a cópia ajustada substitui o original citado pelo hook',
      Path(camada['ajustado'](str(CLONE / 'arc'))) == TEMP / 'orison/linux/bin/arc')
checa('o atalho do agy que desliga permissões nunca é usado', camada['da_camada']('agy') is None)
r = rodar('--comando', 'handoff', 'cotas', env=ambiente(HANDOFF_NO_ACTIVE_POLL='1'))
checa('handoff cotas responde', r.returncode == 0 and b'claude' in r.stdout, r.stderr)
for pasta in (CASA / 'Elpis', (CASA / 'Elpis').resolve().parent):
    r = rodar('--comando', 'handoff', 'rota', '--para', 'auto', '--papel', 'worker', '--perfil', 'macro', '--dir', pasta,
              env=ambiente(HANDOFF_NO_ACTIVE_POLL='1'))
    checa(f'agy fica fora de {pasta.name}', json.loads(r.stdout or '{}').get('agy_dir_restrito') is True, r.stdout + r.stderr)
motor = runpy.run_path(str(TEMP / 'orison/linux/motor.py'))
limpo = motor['ambiente']()
checa('a CLI recebe o PATH do usuário, sem a camada', 'BASH_ENV' not in limpo and str(TEMP) not in limpo['PATH'] and 'System32' in limpo['PATH'])
# Ninguém olha a janela de um Worker: a resposta automática ao Codex nunca pode ser a que concede confiança
hooks = "\n  Hooks need review\n  9 hooks are new or changed.\n{}1. Review hooks\n{}2. Trust all and continue\n{}3. Continue without trusting (hooks won't run)\n"
pasta = '\n  Folder access\n  C:\\x\n\n› 1. {}\n  2. Back to Agent Command Center\n'
telas = {hooks.format('› ', '  ', '  '): '3', hooks.format('  ', '› ', '  '): '3', hooks.format('  ', '  ', '› '): '\r',
         pasta.format('Open restricted'): '\r', pasta.format('Trust and continue'): '', '': '',
         '  >_ OpenAI Codex\n' + hooks.format('› ', '  ', '  '): ''}
checa('Codex: às perguntas do início, só a opção sem confiança', {t: motor['resposta'](t) for t in telas} == telas)
repo, config = TEMP / 'Repositório', TEMP / 'config.toml'
(repo / 'sub').mkdir(parents=True)
subprocess.run(['git', 'init', '-q', repo], check=True)
nome = motor['chave'](repo)
checa('Codex: nome da pasta em minúsculas, menos a letra acentuada', motor['chave'](r'C:\Área\ÉPOCA') == r'c:\Área\Época')
args = motor['restringir'](['-m', 'x', 'briefing'], repo / 'sub', config)
checa('Codex: repositório sem aprovação abre restrito e recebe a ordem de ler as regras',
      tomllib.loads(args[1]) == {'projects': {nome: {'trust_level': 'untrusted'}}} and args[2:4] == ['-m', 'x']
      and args[4].startswith('briefing\n') and 'AGENTS.md' in args[4], args)
config.write_text(f"[projects.'{nome}']\ntrust_level = \"trusted\"\n", encoding='utf-8')
checa('Codex: repositório aprovado e pasta sem git abrem como sempre',
      all(motor['restringir'](['briefing'], p, config) == ['briefing'] for p in (repo, repo / 'sub', TEMP)))

shutil.rmtree(TEMP, ignore_errors=True)
print(f'\n{contagem[True]} passaram, {contagem[False]} falharam')
sys.exit(bool(contagem[False]))
