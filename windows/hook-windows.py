#!/usr/bin/env python3
"""Roda no Windows um script Python do dotfiles escrito para o Linux, sem alterar o script.

    python -X utf8 hook-windows.py [--hook | --avisa] SCRIPT [ARGUMENTOS]

--hook   se SCRIPT não existir, sai com 0 em silêncio. O Python sairia com 2, que para o Claude e o
         Codex significa "bloquear": apagar ou mover ~/dotfiles travaria todas as sessões.
--avisa  igual, mas mostra um aviso ao usuário. Usado só no início da sessão.

aplicar.ps1 instala este arquivo em ~/.config/orison. Usam-no os hooks do Claude e do Codex e os
comandos arc, piece e escrita-externa de ~/bin.
"""
import json
import os
import runpy
import subprocess
import sys
import time
import types

_kill = os.kill
_run = subprocess.run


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


def run(args, *resto, **opcoes):
    """O Windows não lê o shebang: um script do repositório chamado pelo caminho vai pelo Python."""
    if isinstance(args, list) and os.path.isabs(args[0]) and os.path.isfile(args[0]) \
            and not os.path.splitext(args[0])[1]:
        args = [sys.executable, '-X', 'utf8', os.path.abspath(__file__), *args]
    return _run(args, *resto, **opcoes)


def flock(arquivo, _operacao):
    """Trava exclusiva no primeiro byte; fechar o arquivo solta, como no Linux.

    Desiste em 3 s, antes dos 5 s do hook. O escrita-externa trata o OSError negando ou
    perguntando, então a disputa nunca libera uma escrita.
    """
    import msvcrt
    fd = arquivo if isinstance(arquivo, int) else arquivo.fileno()
    limite = time.monotonic() + 3
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            return msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            if time.monotonic() > limite:
                raise
            time.sleep(0.05)


def main():
    modo = sys.argv.pop(1) if sys.argv[1] in ('--hook', '--avisa') else None
    script = sys.argv[1]
    if not os.path.isfile(script):
        if modo == '--avisa':
            print(json.dumps({'systemMessage': f'Hooks do dotfiles desligados: falta {script}'}))
        if modo:
            return 0
        print(f'comando indisponível: falta {script}', file=sys.stderr)
        return 127
    os.kill = kill
    subprocess.run = run
    sys.modules['fcntl'] = types.SimpleNamespace(LOCK_EX=2, flock=flock)
    if os.path.basename(script) == 'compact-estado':
        # Da segunda compactação em diante ele exige o comando transfer, que não existe no Windows
        os.environ.setdefault('COMPACT_ESTADO_LIMIAR', '1000000')
    sys.argv = sys.argv[1:]
    sys.path[0:0] = [os.path.dirname(script)]
    runpy.run_path(script, run_name='__main__')
    return 0


if __name__ == '__main__':
    sys.exit(main())
