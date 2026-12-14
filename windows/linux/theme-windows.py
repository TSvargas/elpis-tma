"""Último adaptador do comando theme no Windows: entrega aos programas daqui o que os outros geraram.

A cópia ajustada do theme (ajustes.py) carrega este arquivo depois dos adaptadores do repositório. No Linux
cada programa lê direto de ~/.local/state/theme; aqui alguns só leem do próprio lugar. Delta, Neovim, painel e as
linhas de status do Claude e do agy já leem de lá e não passam por este arquivo.
"""
import json
import os
from pathlib import Path
import re
import runpy
import shutil

NOME = "windows"
ORDEM = 90


def _gravar(alvo, texto):
    alvo.parent.mkdir(parents=True, exist_ok=True)
    temporario = alvo.with_name(alvo.name + ".tmp")
    temporario.write_text(texto, encoding="utf-8")
    os.replace(temporario, alvo)


def _original(ctx, nome):
    return runpy.run_path(str(ctx.dotfiles / "theme/adaptadores" / f"{nome}.py"))


def _yazi(ctx):
    try:
        _original(ctx, "yazi")["aplicar"](ctx)
    except OSError:
        pass  # o texto já foi gerado; o resto são links, que pedem o Modo de Desenvolvedor
    shutil.copyfile(ctx.estado / "yazi-theme.toml", Path(os.environ["APPDATA"], "yazi/config/theme.toml"))


def _fastfetch(ctx):
    """O Windows Terminal mostra o banner por Sixel, e as cores daqui são as da configuração do Windows."""
    texto = (ctx.dotfiles / "windows/fastfetch/config.jsonc").read_text(encoding="utf-8")
    config = json.loads(re.sub(r"(?m)^\s*//.*$", "", texto))
    config["logo"]["source"] = (ctx.estado / "fastfetch/orison-banner.png").as_posix()
    gerada = json.loads((ctx.estado / "fastfetch/config.jsonc").read_text(encoding="utf-8"))["display"]
    if ctx.paleta.get("acento"):
        config["display"]["color"]["keys"] = gerada["color"]["keys"]
        config["display"]["percent"] = gerada["percent"]
    _gravar(ctx.home / ".config/fastfetch/config.jsonc", json.dumps(config, ensure_ascii=False, indent=2) + "\n")


def _terminal(ctx):
    """Cores e fundo no settings.json em uso: o Windows Terminal recarrega sozinho."""
    alvo = Path(os.environ["LOCALAPPDATA"], "Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json")
    if not alvo.is_file():
        return
    original = _original(ctx, "windows_terminal")
    nome = original["ESQUEMAS"][ctx.tema]
    config = json.loads(alvo.read_text(encoding="utf-8"))
    config["schemes"] = [e for e in config["schemes"] if e["name"] != nome] + [original["esquema"](nome, ctx.paleta)]
    padrao = config["profiles"]["defaults"]
    padrao["colorScheme"] = nome
    fundo = Path(_original(ctx, "kitty")["_fundo"](ctx))
    if not fundo.is_file():  # a paleta cita ~/.config/kitty, que aqui só existe no repositório
        fundo = ctx.dotfiles / "kitty/.config/kitty/backgrounds" / fundo.name
    if fundo.is_file():
        padrao["backgroundImage"] = str(fundo)
    else:
        padrao.pop("backgroundImage", None)
    _gravar(alvo, json.dumps(config, ensure_ascii=False, indent=4) + "\n")


def aplicar(ctx):
    if not ctx.recarregar:
        return "· windows (arquivos gerados; programas como estavam)"
    for gerado, alvo in (("starship.toml", ".config/starship.toml"), ("glow.json", ".config/glow/orison.json"),
                         ("codex/orison.tmTheme", ".codex/themes/orison.tmTheme")):
        _gravar(ctx.home / alvo, (ctx.estado / gerado).read_text(encoding="utf-8"))
    for parte in (_yazi, _fastfetch, _terminal):
        parte(ctx)
    return "✓ windows (Terminal já; Starship, Fastfetch, Glow, Yazi e Codex ao reabrir)"
