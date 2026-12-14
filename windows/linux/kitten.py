"""kitten para o Windows Terminal: o bastante para o handoff e o transfer abrirem janelas.

    kitten @ ls
    kitten @ launch [--type=tab | --next-to id:N --location=vsplit] [--title T] [--cwd DIR]
                    [--env NOME=VALOR]... [--var NOME=VALOR]... [--keep-focus] COMANDO [ARGS]

O wt.exe não lista painéis. "ls" descreve a aba do Chief como o Kitty faria: a janela 1 é a dele, e
há uma janela 2, marcada como despacho, se um split aberto por ele segue vivo ou se não dá para abrir
split (fora do Windows Terminal ou em segundo plano). O registro de splits é o mesmo do painel.
"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

PAINEL = runpy.run_path(str(Path.home() / 'dotfiles/bin/bin/painel'))
MOTOR = runpy.run_path(str(Path(__file__).with_name('motor.py')))
SESSAO = os.environ.get('WT_SESSION', '')
BASH = r'C:\Program Files\Git\usr\bin\bash.exe'


def ls():
    janelas = [{'id': 1, 'user_vars': {}}]
    if not SESSAO or not PAINEL['split_free_wt'](SESSAO):
        janelas.append({'id': 2, 'user_vars': {'despacho': 'ocupado'}})
    print(json.dumps([{'tabs': [{'windows': janelas}]}]))


def launch(args):
    import tempfile
    opcoes, variaveis, marcas = {}, [], {}
    while args and args[0].startswith('--'):
        nome, tem_valor, valor = args.pop(0).partition('=')
        if nome == '--keep-focus':
            continue
        if not tem_valor:
            valor = args.pop(0)
        if nome == '--env':
            variaveis.append(valor)
        elif nome == '--var':
            marcas.update([valor.split('=', 1)])
        else:
            opcoes[nome] = valor
    pasta = os.path.abspath(opcoes.get('--cwd', '.'))
    titulo = (opcoes.get('--title') or opcoes.get('--tab-title') or args[0]).replace(';', ',')  # o wt separa por ;
    with tempfile.NamedTemporaryFile('wb', prefix='orison-', delete=False) as arquivo:
        arquivo.write(b''.join(c.encode() + b'\0' for c in [pasta, str(len(variaveis)), *variaveis, *args]))
    comando = [BASH, (Path(__file__).parent / 'janela').as_posix(), Path(arquivo.name).as_posix()]
    if SESSAO:
        estado = next((v.split('=', 1)[1] for v in variaveis if v.startswith('DESPACHO_ESTADO=')), '')
        pid = Path(MOTOR['LANCADOR']['nativo'](estado), marcas.get('despacho', ''), 'pid')
        PAINEL['wt_launch'](SESSAO, titulo, pasta, comando, pid, force_tab=opcoes.get('--type') == 'tab')
    else:
        # Se esta for a primeira janela do Windows Terminal, ela e as abas seguintes herdam este ambiente
        env = {k: v for k, v in MOTOR['ambiente']().items()
               if not k.startswith(('CLAUDE', 'CODEX', 'DESPACHO', 'HANDOFF', 'ORISON', 'VSCODE'))}
        subprocess.run(['wt.exe', '-w', 'orison-despacho', 'new-tab', '--suppressApplicationTitle', '--title', titulo,
                        '-d', pasta, '-p', 'Orison Despacho', *comando], check=True, timeout=10, env=env)
    print(1)


if sys.argv[1:3] == ['@', 'ls']:
    ls()
elif sys.argv[1:3] == ['@', 'launch']:
    launch(sys.argv[3:])
else:
    sys.exit('kitten: no Windows só existem "@ ls" e "@ launch".')
