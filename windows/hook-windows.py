#!/usr/bin/env python3
"""Roda no Windows um script do dotfiles escrito para o Linux, sem alterar o script.

    python -X utf8 hook-windows.py [--hook | --avisa] SCRIPT [ARGUMENTOS]    script Python
    python -X utf8 hook-windows.py - [ARGUMENTOS]                            Python pela entrada padrão
    python -X utf8 hook-windows.py -c CODIGO [ARGUMENTOS]                    Python na linha de comando
    python -X utf8 hook-windows.py --bash SCRIPT [ARGUMENTOS]                script bash, no bash do Git
    python -X utf8 hook-windows.py --comando NOME [ARGUMENTOS]               comando do dotfiles, pelo nome

--hook   se SCRIPT não existir, sai com 0 em silêncio. O Python sairia com 2, que para o Claude e o
         Codex significa "bloquear": apagar ou mover ~/dotfiles travaria todas as sessões.
--avisa  igual, mas mostra um aviso ao usuário. Usado só no início da sessão.

aplicar.ps1 instala este arquivo em ~/.config/orison. Usam-no os hooks do Claude e do Codex, os
atalhos de ~/bin e os scripts bash da camada linux/. O nome e o lugar são fixos: o Codex confia nos
hooks pelo texto exato do comando.
"""
import errno
import io
import json
import os
import runpy
import shutil
import signal
import subprocess
import sys
import time
import types

AQUI = os.path.dirname(os.path.abspath(__file__))
LINUX = os.path.join(AQUI, 'linux')
GIT = r'C:\Program Files\Git'
BASH = GIT + r'\usr\bin\bash.exe'
CLONE = os.path.join(os.environ.get('USERPROFILE', ''), 'dotfiles', 'bin', 'bin')

_abrir, _kill, _os_open, _sinal, _which = io.open, os.kill, os.open, signal.signal, shutil.which
_Popen = subprocess.Popen
SEM_LINK = 0x10000000  # O_NOFOLLOW não existe no Windows: bit livre, retirado antes da chamada real


# ---------- processos ----------

class Tarefa:
    """Job Object: o grupo de processos do Windows. Alcança netos que perderam o pai."""

    def __init__(self, morre_junto=False):
        import ctypes
        from ctypes import wintypes
        self.k32 = k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateJobObjectW.restype = k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
        k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
        self.handle = k32.CreateJobObjectW(None, None)
        if morre_junto:
            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (144 bytes em 64 bits), só com LimitFlags, no byte 16:
            # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            limites = ctypes.create_string_buffer(144)
            limites[16:20] = (0x2000).to_bytes(4, 'little')
            k32.SetInformationJobObject(self.handle, 9, limites, 144)

    def incluir(self, processo=None):
        alvo = self.k32.GetCurrentProcess() if processo is None else int(processo._handle)
        return bool(self.k32.AssignProcessToJobObject(self.handle, alvo))

    def encerrar(self):
        self.k32.TerminateJobObject(self.handle, 1)


GRUPOS = {}  # pid -> Tarefa dos processos abertos com start_new_session


def kill(pid, sinal):
    """No Linux, kill(pid, 0) só pergunta se o processo existe. No Windows, 0 é Ctrl+C."""
    if sinal != 0:
        return _kill(pid, sinal)
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    processo = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not processo:
        if ctypes.get_last_error() == 5:  # acesso negado: existe, mas é de outro usuário
            raise PermissionError(pid)
        raise ProcessLookupError(pid)
    try:
        codigo = wintypes.DWORD()
        if k32.GetExitCodeProcess(processo, ctypes.byref(codigo)) and codigo.value != 259:
            raise ProcessLookupError(pid)  # 259 é STILL_ACTIVE
    finally:
        k32.CloseHandle(processo)


def killpg(grupo, sinal):
    if grupo in GRUPOS:
        if sinal:
            GRUPOS[grupo].encerrar()
        return
    kill(grupo, sinal)


def despacho_ancestral(limite=12):
    """Identificador do despacho que abriu esta sessão, ou ''. O Codex não repassa o ambiente aos hooks;
    no Linux o arc procura a marca em /proc, aqui ela é a linha de comando do motor.py."""
    import ctypes
    import re
    from ctypes import wintypes
    k32, ntdll = ctypes.WinDLL('kernel32'), ctypes.WinDLL('ntdll')
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    ntdll.NtQueryInformationProcess.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.ULONG, wintypes.PULONG)
    pid = os.getppid()
    for _ in range(limite):
        processo = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not processo:
            return ''
        basico, linha, usado = (ctypes.c_void_p * 6)(), ctypes.create_string_buffer(66000), wintypes.ULONG()
        ntdll.NtQueryInformationProcess(processo, 0, basico, ctypes.sizeof(basico), None)  # o pai é o sexto campo
        falhou = ntdll.NtQueryInformationProcess(processo, 60, linha, len(linha), ctypes.byref(usado))
        k32.CloseHandle(processo)
        texto = linha[16:16 + int.from_bytes(linha[:2], 'little')].decode('utf-16-le', 'replace')  # UNICODE_STRING
        achado = None if falhou else re.search(r'\bmotor\.py\b.* (\d{6}-\d{6}-\S+)$', texto)
        if achado:
            return achado[1]
        pid = basico[5] or 0
    return ''


def nativo(caminho):
    """/c/Users/x e /tmp/x, como o bash do Git escreve, no formato que o Windows abre."""
    if len(caminho) > 1 and caminho[0] == '/' and caminho[1].isalpha() and caminho[2:3] in ('', '/'):
        return f'{caminho[1]}:{caminho[2:] or "/"}'
    if caminho == '/tmp' or caminho.startswith('/tmp/'):
        import tempfile
        return tempfile.gettempdir().replace('\\', '/') + caminho[4:]
    return caminho


def interprete(caminho):
    """Programa do shebang ('python3', 'bash', 'sh', 'node'), ou '' se não for um script."""
    try:
        with _abrir(caminho, 'rb') as arquivo:
            linha = arquivo.readline(200)
    except OSError:
        return ''
    if not linha.startswith(b'#!'):
        return ''
    partes = [os.path.basename(p) for p in linha[2:].decode('utf-8', 'replace').split()]
    return (partes[1] if partes[:1] == ['env'] and len(partes) > 1 else partes[0]) if partes else ''


def da_camada(nome):
    """Comando do dotfiles: a cópia ajustada para o Windows (ajustes.py) ou, sem ajuste, o original.
    O agy do clone fica de fora: é um atalho que desliga os pedidos de permissão."""
    for pasta in (os.path.join(LINUX, 'bin'), CLONE):
        if nome != 'agy' and os.path.isfile(os.path.join(pasta, nome)):
            return os.path.join(pasta, nome)
    return None


def ajustado(script):
    """Os hooks e os atalhos citam o original, em ~/dotfiles; roda a cópia ajustada quando existe."""
    pasta, nome = os.path.split(os.path.abspath(nativo(script)))
    return os.path.normcase(pasta) == os.path.normcase(CLONE) and da_camada(nome) or script


def which(nome, mode=os.F_OK | os.X_OK, path=None):
    """Como no Linux, acha também scripts sem extensão. Os atalhos da própria camada não contam."""
    nome = os.fspath(nome)
    if nome in ('python3', 'python', 'bash', 'sh'):
        return BASH if nome in ('bash', 'sh') else sys.executable  # os mesmos que comando() abre
    if os.path.dirname(nome):
        alvo = nativo(nome)
        return alvo if os.path.isfile(alvo) else _which(alvo, mode, path)
    pastas = [nativo(p) for p in (path if path is not None else os.environ.get('PATH', '')).split(os.pathsep) if p]
    pastas.append(GIT + r'\usr\bin')
    executavel = os.path.splitext(nome)[1].lower() in ('.exe', '.com', '.cmd', '.bat')
    for pasta in pastas:
        if os.path.normcase(os.path.abspath(pasta)) == os.path.normcase(os.path.join(LINUX, 'exec')):
            continue
        alvo = os.path.join(pasta, nome)
        if os.path.isfile(alvo + '.shim') and (direto := da_camada(nome)):
            return direto  # atalho do aplicar.ps1: pula o .exe e o bash do meio
        for candidato in (alvo + '.exe', alvo + '.com'):
            if os.path.isfile(candidato):
                return candidato
        if os.path.isfile(alvo) and (executavel or interprete(alvo)):
            return alvo
        for candidato in (alvo + '.cmd', alvo + '.bat'):
            if os.path.isfile(candidato):
                return candidato
    return da_camada(nome)


def via_bash(args):
    """Comando para o bash do Git. Os argumentos vão por arquivo: o bash.exe aberto por programa
    nativo expande curingas e chaves e trata apóstrofo como aspas."""
    import tempfile
    with tempfile.NamedTemporaryFile('wb', prefix='orison-', delete=False) as arquivo:
        arquivo.write(b''.join(a.encode() + b'\0' for a in ['', '0', *args]))
    return [BASH, os.path.join(LINUX, 'janela').replace('\\', '/'), arquivo.name.replace('\\', '/')]


def comando(args, path=None, pasta=None):
    """O Windows não lê o shebang nem acha programa sem extensão: troca pelo interpretador certo."""
    args = [os.fsdecode(a) for a in args]
    nome = os.path.basename(args[0])
    if nome in ('python3', 'python') or args[0] == sys.executable:
        return [sys.executable, '-X', 'utf8', os.path.abspath(__file__), *map(nativo, args[1:])]
    if nome in ('bash', 'sh'):
        return via_bash([nome, *args[1:]])
    if os.path.dirname(args[0]) and pasta:
        args[0] = os.path.join(pasta, nativo(args[0]))  # relativo à pasta em que o comando vai rodar
    alvo = which(args[0], path=path)
    if not alvo and os.path.isfile(os.path.join(LINUX, 'exec', nome)):
        alvo = os.path.join(LINUX, 'exec', nome)  # kitten e notify-send só existem na camada
    if not alvo:
        return args
    # O codex do npm é um script: direto no node, sem o bash nem o cmd no meio
    npm = os.path.join(os.path.dirname(alvo), r'node_modules\@openai\codex\bin\codex.js')
    if nome == 'codex' and os.path.isfile(npm):
        return [_which('node') or 'node', npm, *args[1:]]
    programa = interprete(alvo) or {'.py': 'python3', '.sh': 'bash'}.get(os.path.splitext(alvo)[1], '')
    if programa.startswith('python'):
        return [sys.executable, '-X', 'utf8', os.path.abspath(__file__), alvo, *args[1:]]
    if programa in ('bash', 'sh'):
        return via_bash([programa, alvo.replace('\\', '/'), *args[1:]])
    if programa == 'node':
        return [_which('node') or 'node', alvo, *args[1:]]
    return [alvo, *args[1:]]


class Popen(_Popen):
    def __init__(self, args, *resto, **opcoes):
        for so_linux in ('preexec_fn', 'pass_fds', 'restore_signals', 'umask'):
            opcoes.pop(so_linux, None)
        self._grupo = None
        sessao = opcoes.pop('start_new_session', False)
        ambiente = opcoes.get('env')
        if ambiente is not None:
            # Sem estas, nenhum programa do Windows abre; um script do Linux não sabe que precisa delas
            opcoes['env'] = {k: os.environ[k] for k in ('SYSTEMROOT', 'PATHEXT', 'TEMP', 'TMP', 'USERPROFILE',
                             'APPDATA', 'LOCALAPPDATA') if k in os.environ} | dict(ambiente)
        if opcoes.get('shell'):
            opcoes['shell'] = False
            args = via_bash(['sh', '-c', args if isinstance(args, str) else args[0]])
        elif not isinstance(args, (str, bytes)):
            args = comando(args, (ambiente or {}).get('PATH'), opcoes.get('cwd'))
        super().__init__(args, *resto, **opcoes)
        if isinstance(self.stdin, io.TextIOWrapper):
            self.stdin.reconfigure(newline='\n')
        # Com o bash ou o node no meio, encerrar só o primeiro processo deixaria o programa rodando
        if sessao or args[0] == BASH or 'node' in os.path.basename(args[0]):
            self._grupo = Tarefa()
            self._grupo.incluir(self)
            if sessao:
                GRUPOS[self.pid] = self._grupo

    def terminate(self):
        if self._grupo and self.poll() is None:
            return self._grupo.encerrar()
        return super().terminate()

    kill = terminate

    def send_signal(self, numero):
        return self.terminate() if numero in (signal.SIGTERM, 9) else super().send_signal(numero)


def tratar_sinal(numero, tratador):
    try:
        return _sinal(numero, tratador)
    except ValueError:  # SIGHUP e outros que o Windows não tem
        return signal.SIG_DFL


def execvpe(programa, args, env=None):
    """No Windows, exec abre outro processo e encerra este: quem chamou deixaria de esperar."""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(subprocess.run([programa, *args[1:]], env=env).returncode)


# ---------- arquivos ----------

def abrir(arquivo, mode='r', buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
    """Grava texto com \\n, como no Linux: patch, retrato e lista lidos pelo bash quebram com \\r."""
    if newline is None and 'b' not in mode and mode[:1] in 'wax':
        newline = '\n'
    return _abrir(arquivo, mode, buffering, encoding, errors, newline, closefd, opener)


def os_open(caminho, flags, mode=0o777, *, dir_fd=None):
    if flags & SEM_LINK and os.path.islink(caminho):
        raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), caminho)
    return _os_open(caminho, (flags & ~SEM_LINK) | os.O_BINARY, mode)


LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8
PRAZO_DA_TRAVA = None  # segundos; None espera para sempre, como no Linux


def flock(arquivo, operacao):
    """Trava de arquivo; fechar o arquivo solta, como no Linux.

    Trava um byte além do fim do arquivo, porque no Windows ninguém mais lê um trecho travado. A
    compartilhada vira exclusiva. Num hook, desiste em 8 s, antes do limite dele: o escrita-externa
    trata o OSError negando ou perguntando, então a disputa nunca libera uma escrita.
    """
    import msvcrt
    fd = arquivo if isinstance(arquivo, int) else arquivo.fileno()
    posicao = os.lseek(fd, 0, os.SEEK_CUR)
    inicio = time.monotonic()
    try:
        while True:
            os.lseek(fd, 0x7FFFFFF0, os.SEEK_SET)
            try:
                return msvcrt.locking(fd, msvcrt.LK_UNLCK if operacao & LOCK_UN else msvcrt.LK_NBLCK, 1)
            except OSError:
                if operacao & LOCK_UN:
                    return None  # já estava solta
                if operacao & LOCK_NB:
                    raise BlockingIOError(errno.EWOULDBLOCK, 'trava ocupada') from None
                if PRAZO_DA_TRAVA and time.monotonic() - inicio > PRAZO_DA_TRAVA:
                    raise
                time.sleep(0.05)
    finally:
        os.lseek(fd, posicao, os.SEEK_SET)


def selecionar(ler, escrever, excecao, prazo=None):
    """O select do Windows só aceita sockets; aqui aceita a saída de um processo."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    espiar = ctypes.WinDLL('kernel32', use_last_error=True).PeekNamedPipe
    espiar.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPDWORD)
    fim = None if prazo is None else time.monotonic() + prazo
    while True:
        prontos = []
        for item in ler:
            quantos = wintypes.DWORD()
            handle = msvcrt.get_osfhandle(item if isinstance(item, int) else item.fileno())
            # Cano fechado do outro lado também conta como pronto: a leitura devolve o fim
            if not espiar(handle, None, 0, None, ctypes.byref(quantos), None) or quantos.value:
                prontos.append(item)
        if prontos or escrever or (fim is not None and time.monotonic() >= fim):
            return prontos, list(escrever), []
        time.sleep(0.02)


# ---------- entrada ----------

def preparar():
    """Supre o que os scripts esperam do Linux. Vale só para este processo."""
    import builtins
    import select
    os.kill, os.killpg, os.open = kill, killpg, os_open
    os.getuid = os.geteuid = os.getgid = os.getegid = lambda: 0
    os.execvp = os.execv = execvpe
    os.execvpe = os.execve = execvpe
    for nome in ('O_NONBLOCK', 'O_CLOEXEC', 'O_DIRECTORY', 'O_NOCTTY'):
        if not hasattr(os, nome):
            setattr(os, nome, 0)
    os.O_NOFOLLOW = SEM_LINK
    signal.SIGKILL, signal.SIGHUP, signal.signal = 9, 1, tratar_sinal
    builtins.open = io.open = abrir
    subprocess.Popen, shutil.which, select.select = Popen, which, selecionar
    sys.modules['fcntl'] = types.SimpleNamespace(
        LOCK_SH=LOCK_SH, LOCK_EX=LOCK_EX, LOCK_NB=LOCK_NB, LOCK_UN=LOCK_UN, flock=flock)
    conta = types.SimpleNamespace(
        pw_name=os.environ.get('USERNAME', ''), pw_uid=0, pw_gid=0,
        pw_dir=os.path.expanduser('~'), pw_shell=BASH)
    sys.modules['pwd'] = types.SimpleNamespace(getpwuid=lambda _uid: conta, getpwnam=lambda _nome: conta)
    for saida in (sys.stdout, sys.stderr):
        if isinstance(saida, io.TextIOWrapper):
            saida.reconfigure(newline='\n')
    # No Linux a pasta do usuário vem de HOME; o Python do Windows só olha USERPROFILE
    if os.path.isdir(os.environ.get('HOME', '')):
        os.environ['USERPROFILE'] = os.environ['HOME']


def main():
    global PRAZO_DA_TRAVA
    args = sys.argv[1:]
    modo = args.pop(0) if args[0] in ('--hook', '--avisa') else None
    if args[0] == '--comando':
        args[1:2] = [da_camada(args[1]) or args[1]]
        if interprete(args[1]) in ('bash', 'sh'):
            args[0] = '--bash'
        else:
            del args[0]
    if args[0] == '--bash':
        processo = _Popen(via_bash(['bash', ajustado(args[1]).replace('\\', '/'), *args[2:]]))
        while True:
            try:
                return processo.wait()
            except KeyboardInterrupt:  # o Ctrl+C chega também ao bash, que decide o que fazer
                continue
    # Opções do interpretador que scripts passam ao python3 e que não mudam nada aqui
    while args and args[0] in ('-B', '-I', '-S', '-E', '-s', '-u', '-X', '-W'):
        del args[:2 if args[0] in ('-X', '-W') else 1]
    if args and args[0] in ('-', '-c', '-m'):
        preparar()
        if args[0] == '-m':
            sys.argv = args[1:]
            runpy.run_module(args[1], run_name='__main__', alter_sys=True)
            return 0
        codigo = sys.stdin.read() if args[0] == '-' else args[1]
        sys.argv = [args[0], *args[1 if args[0] == '-' else 2:]]
        principal = types.ModuleType('__main__')
        sys.modules['__main__'] = principal
        exec(compile(codigo, '<stdin>' if args[0] == '-' else '<string>', 'exec'), principal.__dict__)
        return 0
    script = args[0] = ajustado(args[0])
    if not os.path.isfile(script):
        if modo == '--avisa':
            print(json.dumps({'systemMessage': f'Hooks do dotfiles desligados: falta {script}'}))
        if modo:
            return 0
        print(f'comando indisponível: falta {script}', file=sys.stderr)
        return 127
    preparar()
    if modo:
        PRAZO_DA_TRAVA = 8
        if not os.environ.get('HANDOFF_PARENT') and (despacho := despacho_ancestral()):
            os.environ['HANDOFF_PARENT'] = despacho
    else:
        # O mesmo que o preludio.sh: o transfer abre janelas pelo kitten da camada
        os.environ.setdefault('KITTY_LISTEN_ON', 'Windows Terminal')
        os.environ.setdefault('KITTY_WINDOW_ID', '1')
    sys.argv = args
    sys.path[0:0] = [os.path.dirname(script)]
    runpy.run_path(script, run_name='__main__')
    return 0


if __name__ == '__main__':
    sys.exit(main())
