#requires -Version 7
<#
Aplica o orisoncorp/dotfiles nesta máquina (Windows 11 x64), sem admin e sem Modo de Desenvolvedor.
Substitui o windows/install.ps1 do repositório, que é para ARM64, usa symlinks e tem os caminhos
do autor. O clone em ~/dotfiles fica intocado; tudo que é local mora nesta pasta, ~/Elpis/windows.

    pwsh -File aplicar.ps1              aplica; o que já existia vai para ~/.dotfiles-backup/<data>/
    pwsh -File aplicar.ps1 -Conferir    só compara, não altera nada (é o que o dotfiles-check roda)
    pwsh -File aplicar.ps1 -Forcar      regrava também os arquivos que você ou um app editou

Para atualizar: git -C ~/dotfiles pull   e rode aplicar.ps1 de novo.

Pastas viram junctions para o clone; arquivos viram cópias com os caminhos corrigidos. Um arquivo
editado depois de aplicado é mantido, a não ser que o original mude no repositório ou com -Forcar.

Diferenças deliberadas em relação ao repositório: identidade do git e instruções globais são do
usuário desta máquina; sem atalhos globais (AutoHotkey), sem alerta nem filtro de assunto do DNS do
autor, sem a skill asaas e com o MCP meta-ads do Codex desligado (pede token). Os hooks em Python
passam pelo hook-windows.py. Ficam fora os que servem só ao handoff do Linux: _espera_hook,
_agy_permissao, _agy_fim e o occ-event do agy.
#>
param([switch]$Conferir, [switch]$Forcar)
$ErrorActionPreference = 'Stop'

$repo = "$HOME\dotfiles"  # junction para o clone: se ele mudar de lugar, basta refazer este link
$gitDir = 'C:\Program Files\Git'
$estado = "$HOME\.local\state\dotfiles-aplicados.json"
$backup = "$HOME\.dotfiles-backup\$(Get-Date -Format 'yyyyMMdd-HHmmss')"
$utf8 = [Text.UTF8Encoding]::new($false)
$aplicados = if (Test-Path $estado) { Get-Content -Raw $estado | ConvertFrom-Json -AsHashtable } else { @{} }
$script:pendencias = 0

function nota([string]$t) { Write-Host "   $t" }
function destino([string]$p) { [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables(($p -replace '^~', $HOME))) }
function hash([string]$t) { [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($utf8.GetBytes($t))) }
function fonte([string]$rel) { [IO.File]::ReadAllText((Join-Path $repo $rel)) }

function guardar([string]$path) {
    $rel = if ($path.StartsWith($HOME, [StringComparison]::OrdinalIgnoreCase)) { $path.Substring($HOME.Length).TrimStart('\') } else { $path.Replace(':', '') }
    $dest = Join-Path $backup $rel
    New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
    Move-Item -LiteralPath $path -Destination $dest -Force
    nota "backup: $path"
}

# Troca os caminhos do autor pelos desta máquina, nas três grafias em que aparecem
function caminhos([string]$t) {
    $t = $t.Replace('C:\\Users\\nobel\\scoop\\apps\\git\\current', $gitDir.Replace('\', '\\'))
    $t = $t.Replace('%USERPROFILE%\scoop\apps\git\current', $gitDir).Replace('$HOME\scoop\apps\git\current', $gitDir)
    $t = $t.Replace('C:\\Users\\nobel', $HOME.Replace('\', '\\')).Replace('C:\Users\nobel', $HOME)
    $t.Replace('C:/Users/nobel', $HOME.Replace('\', '/'))
}

# Grava $Texto em $Alvo. Mantém edição posterior do usuário enquanto a origem não muda.
function gravar([string]$Alvo, [string]$Texto) {
    $h = hash $Texto
    $existe = Test-Path -LiteralPath $Alvo
    if ($existe -and (hash ([IO.File]::ReadAllText($Alvo))) -eq $h) { $aplicados[$Alvo] = $h; return }
    $editado = $existe -and $aplicados[$Alvo] -eq $h
    if ($Conferir) {
        if ($editado) { nota "editado depois de aplicado (mantido): $Alvo" }
        else { $script:pendencias++; nota "$(if ($existe) { 'desatualizado' } else { 'ausente' }): $Alvo" }
        return
    }
    if ($editado -and -not $Forcar) { nota "mantida a sua edição: $Alvo"; return }
    if ($existe) { guardar $Alvo }
    New-Item -ItemType Directory -Force (Split-Path $Alvo) | Out-Null
    [IO.File]::WriteAllText($Alvo, $Texto, $utf8)
    $aplicados[$Alvo] = $h
    nota "gravado: $Alvo"
}

function juncao([string]$Alvo, [string]$Origem) {
    $item = Get-Item -LiteralPath $Alvo -Force -ErrorAction SilentlyContinue
    if ($item -and $item.LinkType -eq 'Junction' -and $item.Target -eq $Origem) { return }
    if ($Conferir) { $script:pendencias++; nota "junction ausente ou errada: $Alvo"; return }
    if ($item -and $item.LinkType) { $item.Delete() } elseif ($item) { guardar $Alvo }
    New-Item -ItemType Directory -Force (Split-Path $Alvo) | Out-Null
    New-Item -ItemType Junction -Path $Alvo -Target $Origem | Out-Null
    nota "junction: $Alvo"
}

# Dois hooks do autor ficam de fora. O filtro do NextDNS bloqueia qualquer texto que cite o DNS dele, que
# não é usado aqui. O do RTK reescreve os comandos do Claude, e o modo automático às vezes nega o comando
# reescrito; a ferramenta continua instalada e o Codex segue usando.
$semHooks = 'nextdns-agent-gate|rtk hook claude'

# Os hooks em Python passam pelo hook-windows.py, que supre o que só existe no Linux. $guarda cobre a
# falta do próprio hook-windows.py: o Python sairia com 2, que para o Claude significa "bloquear".
$lancador = "$HOME\.config\orison\hook-windows.py"
$guarda = "import sys;sys.path=[x for x in sys.path if x];import os,json,runpy;sys.argv=sys.argv[1:];p=sys.argv[0];runpy.run_path(p,run_name='__main__') if os.path.isfile(p) else None"
$guardaAvisa = $guarda -replace 'None$', "print(json.dumps({'systemMessage':'Hooks do dotfiles desligados: falta '+p}))"

# Tira os hooks de $semHooks e entrega cada hook em Python, já separado em partes, para $Montar
function adaptar_hooks($Hooks, [scriptblock]$Montar) {
    foreach ($ev in @($Hooks.Keys)) {
        $Hooks[$ev] = @(foreach ($g in $Hooks[$ev]) {
            $g.hooks = @($g.hooks | Where-Object { "$($_.command) $($_.args)" -notmatch $semHooks })
            foreach ($h in $g.hooks) {
                $partes = @(if ($h.command -eq 'python.exe') { $h.args } elseif ($h.command -match '^python (.+)$') { $Matches[1] -split ' ' })
                # O aviso de pasta ausente aparece uma vez, no início da sessão
                if ($partes.Count) { & $Montar $h $partes ($partes[0] -match 'caveman-hook$') }
            }
            if ($g.hooks.Count) { $g }
        })
        if (-not $Hooks[$ev].Count) { $Hooks.Remove($ev) }
    }
}

# Sem shell: o Git Bash come as barras invertidas
function hooks_claude($Hooks) {
    # No Linux o Claude relê o estado do projeto depois de compactar; o porte só ligou isso no Codex
    if (($Hooks | ConvertTo-Json -Depth 20) -notmatch 'compact-estado') {
        $Hooks.SessionStart += @([ordered]@{ matcher = 'compact'; hooks = @([ordered]@{
                    type = 'command'; command = 'python.exe'; args = @("$HOME\dotfiles\bin\bin\compact-estado"); timeout = 15 }) })
    }
    adaptar_hooks $Hooks {
        param($h, $partes, $avisa)
        $h.command = 'python.exe'
        $h.args = @('-X', 'utf8', '-c', ($avisa ? $guardaAvisa : $guarda), $lancador, ($avisa ? '--avisa' : '--hook')) + $partes
    }
}

# --- Claude Code: caminhos, modelSettings do usuário preservado, sem os dados da Orison no autoMode ---
function claude_settings {
    $j = caminhos (fonte 'windows/claude/settings.json') | ConvertFrom-Json -AsHashtable
    # O modelSettings de antes da primeira aplicação fica guardado: o resultado não muda a cada /model
    $guardado = "$HOME\.local\state\dotfiles-model-settings.json"
    $vivo = destino '~/.claude/settings.json'
    $meu = if (Test-Path $guardado) { Get-Content -Raw $guardado | ConvertFrom-Json -AsHashtable }
    elseif (Test-Path $vivo) { (Get-Content -Raw $vivo | ConvertFrom-Json -AsHashtable).modelSettings }
    if (-not $meu) { $meu = @{} }
    if (-not $Conferir -and -not (Test-Path $guardado)) {
        New-Item -ItemType Directory -Force (Split-Path $guardado) | Out-Null
        $meu | ConvertTo-Json -Depth 10 | Set-Content $guardado
    }
    foreach ($m in @($meu.Keys | Sort-Object)) { if (-not $j.modelSettings.Contains($m)) { $j.modelSettings[$m] = $meu[$m] } }
    # Depois da primeira aplicação, o que o usuário escolheu no /model prevalece
    if ($aplicados.ContainsKey($vivo) -and (Test-Path $vivo)) {
        $atual = Get-Content -Raw $vivo | ConvertFrom-Json -AsHashtable
        foreach ($k in 'model', 'modelSettings') { if ($atual.Contains($k)) { $j[$k] = $atual[$k] } else { $j.Remove($k) } }
    }
    hooks_claude $j.hooks
    $fora = 'Organization', 'Repository visibility', 'Source control', 'Primary use of Claude Code', 'Trusted repo', 'Cloud provider\(s\)'
    $j.autoMode.environment = @($j.autoMode.environment |
        Where-Object { $_ -notmatch "^\*\*($($fora -join '|'))\*\*" } |
        ForEach-Object { $_ -replace 'share only with Nobel or audiences he explicitly clears', 'share only with the user or audiences they explicitly clear' -replace 'Orison-internal tooling', 'local tooling' })
    ($j | ConvertTo-Json -Depth 20) + "`n"
}

# --- Codex: confiança só nesta home, hashes de hooks refeitos pelo próprio Codex, meta-ads desligado ---
function codex_config {
    $t = caminhos (fonte 'windows/codex/config.toml')
    $t = [regex]::Replace($t, "(?m)^\[projects\.'[^']+'\]\r?\ntrust_level = ""trusted""\r?\n\r?\n", '')
    $t = [regex]::Replace($t, "(?m)^\[hooks\.state\.'[^']+'\]\r?\ntrusted_hash = ""[^""]+""\r?\n\r?\n?", '')
    $t = $t.Replace('bearer_token_env_var = "META_ADS_ACCESS_TOKEN"', "bearer_token_env_var = ""META_ADS_ACCESS_TOKEN""`nenabled = false")
    $home_ = $HOME.ToLower()
    $t.Replace('[tui]', "[projects.'$home_']`ntrust_level = ""trusted""`n`n[projects.'$home_\dotfiles']`ntrust_level = ""trusted""`n`n[tui]")
}

# --- Codex: o comando vai inteiro para o cmd. O if exist faz o papel de $guarda; nada de aspas ---
function codex_hooks {
    $j = caminhos (fonte 'windows/codex/hooks.json') | ConvertFrom-Json -AsHashtable
    adaptar_hooks $j.hooks {
        param($h, $partes, $avisa)
        $h.command = "cmd /d /c if exist $lancador python -X utf8 $lancador $($avisa ? '--avisa' : '--hook') $partes"
    }
    ($j | ConvertTo-Json -Depth 20) + "`n"
}

# --- Git: herda o arquivo do repositório por include; identidade e editor atuais prevalecem ---
function git_config {
    $vivo = destino '~/.gitconfig'
    $marca = '# --- configuração própria desta máquina ---'
    $meu = if (Test-Path $vivo) { [IO.File]::ReadAllText($vivo) } else { '' }
    if ($meu.Contains($marca)) { $meu = ($meu -split [regex]::Escape($marca), 2)[1].TrimStart("`r", "`n") }
    @"
# Gerado por ~/Elpis/windows/aplicar.ps1. O que vem depois prevalece sobre o include.
[include]
	path = ~/dotfiles/git/.gitconfig
[core]
	# O repositório usa autocrlf=false e symlinks=true. Aqui valeria para os repositórios que já
	# existem (arquivos inteiros apareceriam alterados) e symlink pede o Modo de Desenvolvedor.
	autocrlf = true
	symlinks = false
[credential "https://github.com"]
	# Sem login no gh, o Git Credential Manager continua respondendo
	helper = manager
$marca

"@.Replace("`r`n", "`n") + $meu
}

function perfil_pwsh {
    $t = fonte 'windows/powershell/profile.ps1'
    $t = $t.Replace('$PSScriptRoot\OrisonMetrics.cs', '$HOME\dotfiles\windows\powershell\OrisonMetrics.cs')
    $t = $t.Replace('function cdorison { Set-Location "$HOME\Orison" }', '')
    $t.Substring(0, $t.IndexOf('# --- NextDNS:')).TrimEnd() + "`n"
}

# ---------------------------------------------------------------------------
$especiais = @{
    'claude/.claude/CLAUDE.md'            = { [IO.File]::ReadAllText("$PSScriptRoot\instrucoes\claude.md") }
    'codex/.codex/AGENTS.md'              = { [IO.File]::ReadAllText("$PSScriptRoot\instrucoes\codex.md") }
    'antigravity/.gemini/config/AGENTS.md' = { [IO.File]::ReadAllText("$PSScriptRoot\instrucoes\agy.md") }
    'windows/claude/settings.json'        = { claude_settings }
    'windows/codex/config.toml'           = { codex_config }
    'windows/codex/hooks.json'            = { codex_hooks }
    'git/.gitconfig'                      = { git_config }
    # Conectores desta máquina na trava de escrita externa. O arquivo do repositório vem inteiro antes
    'servicos/.config/orison/escrita.toml' = { (fonte 'servicos/.config/orison/escrita.toml').TrimEnd() + "`n`n" + ([IO.File]::ReadAllText("$PSScriptRoot\escrita-local.toml")).Replace("`r`n", "`n") }
    # O estilo em ~/.local/state/theme só existe com o comando theme, que não tem porte para Windows
    'glow/.config/glow/glow.yml'          = { (fonte 'glow/.config/glow/glow.yml').Replace('~/.local/state/theme/glow.json', "$($HOME.Replace('\', '/'))/.config/glow/orison.json") }
}
$ignorar = 'windows/bin', 'agents/.agents', 'antigravity/.gemini/config/hooks.json'

Write-Host '== Base própria (~/Elpis)'
# Caminho sem acento nem espaço, que o cmd e o Git Bash leem sem erro. Também é o caminho que o
# comando elpis usa e que o handoff protege do agy.
$base = "$HOME\Elpis"
if ((Split-Path $PSScriptRoot) -ne $base) { juncao $base (Split-Path $PSScriptRoot) }

Write-Host '== Configurações'
$mapa = Import-PowerShellDataFile "$repo\windows\links.psd1"
foreach ($l in $mapa.Links) {
    if ($l.Source -in $ignorar) { continue }
    $origem = Join-Path $repo $l.Source.Replace('/', '\')
    $alvo = destino $l.Target
    if ($especiais.ContainsKey($l.Source)) { gravar $alvo (& $especiais[$l.Source]) }
    elseif (Test-Path -LiteralPath $origem -PathType Container) { juncao $alvo $origem }
    elseif ($l.Source -match '\.png$') {
        if (-not (Test-Path $alvo) -or (Get-FileHash $alvo).Hash -ne (Get-FileHash $origem).Hash) {
            if ($Conferir) { $script:pendencias++; nota "desatualizado: $alvo" }
            else { New-Item -ItemType Directory -Force (Split-Path $alvo) | Out-Null; Copy-Item $origem $alvo -Force }
        }
    }
    else { gravar $alvo (caminhos (fonte $l.Source)) }
}
gravar $lancador ([IO.File]::ReadAllText("$PSScriptRoot\hook-windows.py"))
$agy = caminhos (fonte 'windows/snapshots/gemini/antigravity-cli/settings.json') | ConvertFrom-Json -AsHashtable
$agy.trustedWorkspaces = @()
gravar (destino '~/.gemini/antigravity-cli/settings.json') (($agy | ConvertTo-Json -Depth 10) + "`n")

Write-Host '== Scripts (~/bin)'
# Fora: instaladores que baixam ARM64, criam symlink ou desceriam a versão do Codex
$foraBin = '^(nvim|markdown|codex|apollo|visuals)-install|^dotfiles(-update)?(\.cmd)?$|^dotfiles-check\.ps1$'
foreach ($f in Get-ChildItem "$repo\windows\bin" -File) {
    if ($f.Name -match $foraBin) { continue }
    gravar (Join-Path "$HOME\bin" $f.Name) (caminhos ([IO.File]::ReadAllText($f.FullName)))
}
# Comandos que os hooks mandam usar (skill retro e autorização de escrita externa), sem porte no repositório
foreach ($c in 'arc', 'piece', 'escrita-externa') {
    gravar "$HOME\bin\$c.cmd" "@echo off`r`nrem Shim: script Python do repositorio, adaptado pelo hook-windows.py.`r`npython -X utf8 `"%USERPROFILE%\.config\orison\hook-windows.py`" `"%USERPROFILE%\dotfiles\bin\bin\$c`" %*`r`n"
    gravar "$HOME\bin\$c" (@'
#!/usr/bin/env bash
# Shim para o Git Bash: script Python do repositório, adaptado pelo hook-windows.py.
# Sem a conversão de caminhos do MSYS, que trocaria /payments por C:/Program Files/Git/payments.
raiz=$(cygpath -m "$HOME")
MSYS2_ARG_CONV_EXCL='*' exec python -X utf8 "$raiz/.config/orison/hook-windows.py" "$raiz/dotfiles/bin/bin/COMANDO" "$@"

'@.Replace("`r`n", "`n").Replace('COMANDO', $c))
}
gravar "$HOME\bin\dotfiles-check.ps1" "& `"`$HOME\Elpis\windows\aplicar.ps1`" -Conferir`n"

Write-Host '== Skills e papéis'
foreach ($s in Get-ChildItem "$repo\agents\.agents\skills" -Directory) {
    if ($s.Name -eq 'asaas') { continue }
    foreach ($base in '.agents\skills', '.claude\skills', '.codex\skills', '.gemini\config\skills') { juncao "$HOME\$base\$($s.Name)" $s.FullName }
}
gravar "$HOME\.agents\roles\worker.md" ([IO.File]::ReadAllText("$PSScriptRoot\instrucoes\agy.md"))

Write-Host '== PowerShell 7'
gravar "$HOME\.config\orison\profile.ps1" (perfil_pwsh)
gravar $PROFILE.CurrentUserCurrentHost ". `"`$HOME\.config\orison\profile.ps1`"`n"

Write-Host '== Ambiente do usuário'
$vars = [ordered]@{ EDITOR = 'nvim'; VISUAL = 'nvim'; BAT_THEME = 'ansi'; PYTHONUTF8 = '1' }
foreach ($k in $vars.Keys) {
    if ([Environment]::GetEnvironmentVariable($k, 'User') -eq $vars[$k]) { continue }
    if ($Conferir) { $script:pendencias++; nota "variável $k diferente"; continue }
    [Environment]::SetEnvironmentVariable($k, $vars[$k], 'User'); nota "$k=$($vars[$k])"
}
$path = @([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' | Where-Object { $_ })
foreach ($d in "$HOME\.local\bin", "$HOME\bin") {
    if ($path -contains $d) { continue }
    if ($Conferir) { $script:pendencias++; nota "fora do PATH: $d"; continue }
    $path = @($d) + $path
    [Environment]::SetEnvironmentVariable('Path', ($path -join ';'), 'User'); nota "PATH + $d"
}

Write-Host '== Claude Remote Control no logon'
$tarefa = 'Orison Claude Remote'
if (-not (Get-ScheduledTask -TaskName $tarefa -ErrorAction SilentlyContinue)) {
    if ($Conferir) { $script:pendencias++; nota "tarefa agendada ausente: $tarefa" }
    else {
        $usuario = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $acao = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless `"$HOME\scoop\apps\pwsh\current\pwsh.exe`" -NoLogo -NoProfile -ExecutionPolicy Bypass -File `"$HOME\bin\claude-remote.ps1`""
        $cfg = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        $quem = New-ScheduledTaskPrincipal -UserId $usuario -LogonType Interactive -RunLevel Limited
        try {
            Register-ScheduledTask -TaskName $tarefa -Action $acao -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $usuario) -Principal $quem -Settings $cfg | Out-Null
            nota "tarefa `"$tarefa`" criada (vale no próximo logon)"
        }
        catch { $script:pendencias++; nota "tarefa `"$tarefa`" não criada: $($_.Exception.Message)" }
    }
}

if (-not $Conferir) {
    New-Item -ItemType Directory -Force (Split-Path $estado) | Out-Null
    $aplicados | ConvertTo-Json | Set-Content $estado
    if (Test-Path $backup) { nota "backups em $backup" }
}
if ($script:pendencias) { Write-Host "dotfiles-check: $($script:pendencias) pendência(s)."; exit 1 }
Write-Host 'dotfiles-check: tudo certo.'
