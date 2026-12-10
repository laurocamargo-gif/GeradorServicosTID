"""Configurações do usuário, gravadas em %APPDATA%/GeradorServicosTID/config.json."""
import json
import os
import shutil
from dataclasses import dataclass, asdict, field
from pathlib import Path


def pasta_app() -> Path:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    p = Path(base) / "GeradorServicosTID"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Config:
    pasta_projetos: str = field(default_factory=lambda: str(Path.home() / "Documents" / "Servicos TID"))
    provedor_ia: str = "claude_local"       # claude_local | claude_api | foundry
    caminho_claude: str = ""                # vazio = procurar "claude" no PATH
    modelo_claude: str = ""                 # vazio = padrão do Claude Code
    modelo_whisper: str = "small"           # tiny | base | small | medium | large-v3
    pasta_modelos_whisper: str = field(default_factory=lambda: str(pasta_app() / "modelos"))
    caminho_ffmpeg: str = ""                # vazio = ffmpeg embutido ou do PATH
    timeout_ia_min: int = 20
    tema: str = "claro"                     # claro | escuro
    chamado_sugestoes: bool = False         # última escolha de "Sugestões da IA" para chamados
    # Modelos de documento Word (conjuntos de seções) e o padrão deste computador
    modelos_documento: list = field(default_factory=lambda: [
        {"nome": "Desenvolvimento", "secoes": ["contexto", "caminho", "regras", "decisoes",
                                                "criterios", "testes", "pendencias"]},
        {"nome": "Solicitações", "secoes": ["contexto", "caminho"]},
        {"nome": "Testes", "secoes": ["caminho", "criterios", "testes"]},
    ])
    modelo_padrao: str = "Desenvolvimento"

    def modelo(self, nome: str | None = None) -> dict:
        """O modelo pelo nome (ou o padrão deste computador); se não existir, o primeiro."""
        nome = nome or self.modelo_padrao
        return next((m for m in self.modelos_documento if m["nome"] == nome),
                    self.modelos_documento[0] if self.modelos_documento else
                    {"nome": "Desenvolvimento", "secoes": None})
    # API da Anthropic (cobrança por uso)
    api_chave: str = ""                     # criptografada (ver gerador/segredo.py)
    api_qualidade: str = "maxima"           # economico (Haiku 5.5) | maxima (Opus 5.5)
    # Microsoft Foundry (Azure da empresa)
    foundry_endpoint: str = ""              # nome do recurso ou endereço copiado do portal
    foundry_chave: str = ""                 # criptografada
    foundry_implantacao: str = ""           # nome da implantação (deployment), ex.: claude-haiku-5-5

    @classmethod
    def carregar(cls) -> "Config":
        arq = pasta_app() / "config.json"
        cfg = cls()
        if arq.exists():
            try:
                dados = json.loads(arq.read_text(encoding="utf-8"))
                for k, v in dados.items():
                    if hasattr(cfg, k):
                        setattr(cfg, k, v)
            except (OSError, ValueError):
                pass
        return cfg

    def salvar(self) -> None:
        (pasta_app() / "config.json").write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    def ffmpeg(self) -> str:
        if self.caminho_ffmpeg:
            return self.caminho_ffmpeg
        from .marca import pasta_assets
        nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        embutido = pasta_assets().parent / "bin" / nome
        if embutido.exists():
            return str(embutido)
        return shutil.which("ffmpeg") or "ffmpeg"

    def claude(self) -> str | None:
        if self.caminho_claude:
            return self.caminho_claude
        return localizar_claude()


def localizar_claude() -> str | None:
    """Procura o Claude Code (CLI) no PATH e nos locais padrão de instalação.

    Programas abertos pelo Explorer só enxergam o PATH do momento do login, por isso,
    logo após instalar o Claude Code, ele pode não estar no PATH: procuramos direto
    nas pastas onde os instaladores o colocam.
    """
    achado = shutil.which("claude")
    if achado:
        return achado
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    candidatos = [
        home / ".local" / "bin" / "claude.exe",     # instalador oficial (install.ps1)
        home / ".local" / "bin" / "claude",
        appdata / "npm" / "claude.cmd",             # npm install -g @anthropic-ai/claude-code
        home / ".claude" / "local" / "claude.exe",
        home / ".claude" / "local" / "claude",
    ]
    for c in candidatos:
        if c.is_file():
            return str(c)
    return None


INSTRUCOES_CLAUDE = """Este programa usa o Claude Code de linha de comando (CLI), que é diferente do app Claude para desktop.

1. Abra o PowerShell (não precisa ser administrador) e rode:
       irm https://claude.ai/install.ps1 | iex
2. Ainda no PowerShell, rode:  claude
   Faça o login com a mesma conta Claude que você já usa e depois feche com /exit.
3. Volte aqui e clique em Configurações › Testar.

Se o Claude estiver instalado em outro local, informe o caminho do claude.exe em Configurações."""
