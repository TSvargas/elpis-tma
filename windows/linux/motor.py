"""Roda a CLI nativa do Codex, do Claude ou do agy num painel aberto pelo handoff.

    python -X utf8 motor.py NOME ARQUIVO [DESPACHO]

ARQUIVO traz os argumentos da CLI separados por NUL e é apagado. DESPACHO só marca a linha de comando, para
os hooks reconhecerem uma sessão delegada (despacho_ancestral, em hook-windows.py).

Entrega à CLI o ambiente normal do Windows, sem o que a camada linux/ acrescentou, e encerra a CLI e
tudo o que ela abriu quando o painel é encerrado. Numa sessão delegada, responde às perguntas de segurança
com que o Codex abre, sempre pela opção que não concede confiança: só o usuário aprova pastas e hooks.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import threading
import time
import tomllib
import winreg

LANCADOR = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'hook-windows.py'))
# Limite do CreateProcess, com folga para o executável. No Codex o limite é menor: a notificação de
# fim de turno devolve o prompt e o relatório inteiros numa linha de comando só.
MAXIMO = {'codex': 12_000}
DA_CAMADA = {'BASH_ENV', 'KITTY_LISTEN_ON', 'KITTY_WINDOW_ID', 'LANG', 'MSYS', 'MSYSTEM', 'MSYS2_ARG_CONV_EXCL',
             'OLDPWD', 'ORIGINAL_PATH', 'PWD', 'SHELL', 'SHLVL', 'TERM', 'HOME', '_'}


def ambiente():
    """Ambiente de um terminal recém-aberto: PATH do registro e nenhuma variável da camada."""
    pastas = []
    for raiz, chave in ((winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
                        (winreg.HKEY_CURRENT_USER, 'Environment')):
        with winreg.OpenKey(raiz, chave) as aberta:
            pastas.append(os.path.expandvars(winreg.QueryValueEx(aberta, 'Path')[0]).strip(';'))
    env = {k: v for k, v in os.environ.items() if k not in DA_CAMADA} | {'PATH': ';'.join(pastas)}
    # Quem está num painel de despacho não divide o painel em foco, que é de outra conversa (painel, kitten).
    # O Chief que recebe um transfer conversa com o usuário e divide normalmente.
    return env if env.pop('ORISON_CHIEF', '') else env | {'ORISON_SEGUNDO_PLANO': '1'}


def encurtar(nome, args):
    """Troca o que não cabe na linha de comando por um arquivo que a própria CLI lê."""
    if len(subprocess.list2cmdline(args)) <= MAXIMO.get(nome, 30_000):
        return args
    pasta = Path(os.environ['HANDOFF_ESTADO']) / os.environ['HANDOFF_PARENT']
    if '--append-system-prompt' in args:
        i = args.index('--append-system-prompt')
        (pasta / 'instrucoes.md').write_text(args[i + 1], encoding='utf-8', newline='\n')
        args[i:i + 2] = ['--append-system-prompt-file', str(pasta / 'instrucoes.md')]
    briefing = (pasta / 'briefing.md').read_text(encoding='utf-8').rstrip('\n')
    if args[-1].endswith(briefing):
        args[-1] = (args[-1][:-len(briefing)] + f'O briefing completo está em {pasta / "briefing.md"}. '
                    'Leia o arquivo inteiro antes de começar e execute o que ele pede.')
    if len(subprocess.list2cmdline(args)) > 32_000:
        raise SystemExit(f'motor: argumentos do {nome} não cabem na linha de comando do Windows.')
    return args


def chave(pasta):
    """Nome da pasta em [projects] do config.toml: o Codex só passa para minúsculas as letras sem acento."""
    return re.sub('[A-Z]+', lambda m: m[0].lower(), str(pasta))


def restringir(args, pasta, config):
    """Faz o Codex abrir restrito um repositório que o usuário ainda não aprovou.

    Sem isto ele só oferece confiar ou voltar. Fora de um repositório ele não pergunta.
    """
    raiz = next((p for p in (pasta, *pasta.parents) if (p / '.git').exists()), None)
    if raiz and (raiz / '.git').is_file():  # worktree: vale a aprovação do repositório principal
        alvo = Path((raiz / '.git').read_text(encoding='utf-8').partition(':')[2].strip())
        raiz = alvo.parents[2] if alvo.parent.name == 'worktrees' else raiz
    projetos = tomllib.loads(config.read_text(encoding='utf-8')).get('projects', {}) if config.is_file() else {}
    if not raiz or {chave(pasta), chave(raiz)} & projetos.keys():
        return args
    return ['-c', f'projects={{{json.dumps(chave(raiz), ensure_ascii=False)}={{trust_level="untrusted"}}}}', *args[:-1],
            args[-1] + '\n\nO Codex abriu esta pasta em modo restrito e não carregou as regras dela: leia o AGENTS.md e o '
                       'CLAUDE.md aplicáveis antes de executar o briefing.']


# Título de cada pergunta e o começo da opção que não concede confiança
PERGUNTAS = {'Folder access': 'Open restricted', 'Hooks need review': 'Continue without trusting'}


def resposta(tela):
    """Tecla para a pergunta que está na tela: o número da opção ou, com a seta já nela, Enter."""
    linhas = [linha.strip() for linha in tela.splitlines() if linha.strip()]
    for linha in linhas if linhas and linhas[0] in PERGUNTAS else ():
        achado = re.match(r'(›\s*)?(\d)\. ' + PERGUNTAS[linhas[0]], linha)
        if achado:
            return '\r' if achado[1] else achado[2]
    return ''


class Tela(ctypes.Structure):
    _fields_ = [('largura', ctypes.c_short), ('altura', ctypes.c_short), ('cursor', wintypes._COORD), ('cor', wintypes.WORD),
                ('janela', wintypes.SMALL_RECT), ('maximo', wintypes._COORD)]


class Tecla(ctypes.Structure):
    _fields_ = [('tipo', wintypes.WORD), ('apertada', wintypes.BOOL), ('vezes', wintypes.WORD), ('virtual', wintypes.WORD),
                ('fisica', wintypes.WORD), ('letra', wintypes.WCHAR), ('controle', wintypes.DWORD)]


def responder(segundos=60):
    """Lê a tela deste console enquanto o Codex abre e responde às perguntas, que o deixariam parado."""
    k32 = ctypes.WinDLL('kernel32')
    k32.CreateFileW.restype = wintypes.HANDLE
    entrada, saida = (wintypes.HANDLE(k32.CreateFileW(nome, 0xC0000000, 3, None, 3, 0, None)) for nome in ('CONIN$', 'CONOUT$'))
    n, fim = wintypes.DWORD(), time.monotonic() + segundos
    while time.monotonic() < fim:
        time.sleep(0.5)
        t = Tela()
        if not k32.GetConsoleScreenBufferInfo(saida, ctypes.byref(t)):
            return
        linhas = []
        for y in range(t.janela.Top, t.janela.Bottom + 1):
            texto = ctypes.create_unicode_buffer(t.largura + 1)
            k32.ReadConsoleOutputCharacterW(saida, texto, t.largura, wintypes._COORD(0, y), ctypes.byref(n))
            linhas.append(texto.value)
        letra = resposta('\n'.join(linhas))
        for apertada in (1, 0) if letra else ():
            evento = Tecla(1, apertada, 1, ord(letra), 0, letra, 0)
            k32.WriteConsoleInputW(entrada, ctypes.byref(evento), 1, ctypes.byref(n))


def main():
    nome, arquivo = sys.argv[1], Path(sys.argv[2])
    args = [LANCADOR['nativo'](a) for a in arquivo.read_bytes().decode().split('\0')[:-1]]
    arquivo.unlink()
    env = ambiente()
    cli = LANCADOR['comando']([nome], path=env['PATH'])
    if cli == [nome]:
        print(f"motor: '{nome}' não encontrado no PATH.", file=sys.stderr)
        return 127
    # Este processo entra no grupo e os filhos herdam: quando ele morre, todos morrem
    LANCADOR['Tarefa'](morre_junto=True).incluir()
    args = encurtar(nome, args)
    if nome == 'codex' and 'ORISON_SEGUNDO_PLANO' in env:
        args = restringir(args, Path.cwd().resolve(), Path(env.get('CODEX_HOME') or Path.home() / '.codex', 'config.toml'))
        threading.Thread(target=responder, daemon=True).start()
    processo = subprocess.Popen([*cli, *args], env=env)
    while True:
        try:
            return processo.wait()
        except KeyboardInterrupt:  # o Ctrl+C é da CLI, que divide este console
            continue


if __name__ == '__main__':
    sys.exit(main())
