"""Projeto de um serviço: uma pasta com tudo que foi gerado e um projeto.json com o estado.

Cada etapa grava o seu resultado em disco antes de avançar. Assim, se o programa for
fechado (ou der erro) no meio, ao reabrir o projeto ele continua da etapa seguinte.
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

ARQUIVO = "projeto.json"

# Ordem das etapas. Uma etapa só é marcada como concluída depois que seu resultado foi salvo.
ETAPAS = [
    ("importado", "Vídeo importado"),
    ("transcrito", "Áudio transcrito"),
    ("telas", "Telas extraídas"),
    ("analisado", "Análise inicial (IA)"),
    ("respondido", "Perguntas respondidas"),
    ("refinado", "Análise final (IA)"),
    ("documento", "Documentação gerada"),
]
CHAVES = [e[0] for e in ETAPAS]


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(txt: str) -> str:
    txt = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", txt).strip()
    return re.sub(r"\s+", " ", txt)[:60] or "servico"


class Projeto:
    def __init__(self, pasta: Path, dados: dict):
        self.pasta = Path(pasta)
        self.dados = dados

    # ---------- criação / abertura ----------
    @staticmethod
    def _nova_pasta(pasta_base: str, nome: str) -> Path:
        base = Path(pasta_base)
        base.mkdir(parents=True, exist_ok=True)
        raiz = f"{datetime.now():%Y-%m-%d %H%M} - {_slug(nome)}"
        pasta, n = base / raiz, 2
        while pasta.exists():                  # mesmo nome no mesmo minuto
            pasta, n = base / f"{raiz} ({n})", n + 1
        pasta.mkdir()
        (pasta / "video").mkdir()
        return pasta

    @staticmethod
    def _dados(nome: str, solicitante: str) -> dict:
        return {
            "versao": 1,
            "nome": nome,
            "solicitante": solicitante,
            "video": None,
            "origem_url": None,
            "criado_em": _agora(),
            "atualizado_em": _agora(),
            "concluidas": [],
            "respostas": {},
            "historico": [{"quando": _agora(), "evento": "Projeto criado"}],
            "erro": None,
        }

    @classmethod
    def criar(cls, pasta_base: str, nome: str, video: str, solicitante: str = "") -> "Projeto":
        """Serviço a partir de um arquivo de vídeo do computador (copiado para a pasta)."""
        pasta = cls._nova_pasta(pasta_base, nome)
        destino = pasta / "video" / Path(video).name
        shutil.copy2(video, destino)
        dados = cls._dados(nome, solicitante)
        dados["video"] = str(destino.relative_to(pasta))
        dados["concluidas"] = ["importado"]
        p = cls(pasta, dados)
        p.salvar()
        return p

    @classmethod
    def criar_de_chamado(cls, pasta_base: str, nome: str, arquivo: str, solicitante: str = "",
                         sugestoes: bool = False) -> "Projeto":
        """Serviço a partir do arquivo de chamado (base64 do histórico em HTML)."""
        pasta = cls._nova_pasta(pasta_base, nome)
        (pasta / "video").rmdir()
        (pasta / "chamado").mkdir()
        destino = pasta / "chamado" / Path(arquivo).name
        shutil.copy2(arquivo, destino)
        dados = cls._dados(nome, solicitante)
        dados["origem_chamado"] = str(destino.relative_to(pasta))
        dados["chamado_sugestoes"] = bool(sugestoes)   # IA pode sugerir pontos além do chamado
        dados["concluidas"] = ["importado"]
        p = cls(pasta, dados)
        p.salvar()
        return p

    @classmethod
    def criar_de_documento(cls, pasta_base: str, nome: str, arquivo: str, solicitante: str = "",
                           sugestoes: bool = False) -> "Projeto":
        """Serviço a partir de um documento pronto (Word .docx ou PDF) com as alterações."""
        pasta = cls._nova_pasta(pasta_base, nome)
        (pasta / "video").rmdir()
        (pasta / "documento").mkdir()
        destino = pasta / "documento" / Path(arquivo).name
        shutil.copy2(arquivo, destino)
        dados = cls._dados(nome, solicitante)
        dados["origem_documento"] = str(destino.relative_to(pasta))
        dados["sugestoes_ia"] = bool(sugestoes)
        dados["concluidas"] = ["importado"]
        p = cls(pasta, dados)
        p.salvar()
        return p

    @classmethod
    def criar_de_link(cls, pasta_base: str, nome: str, url: str, solicitante: str = "") -> "Projeto":
        """Serviço a partir de um link da web. O download é feito pela etapa 'importado'."""
        pasta = cls._nova_pasta(pasta_base, nome)
        dados = cls._dados(nome, solicitante)
        dados["origem_url"] = url.strip()
        p = cls(pasta, dados)
        p.salvar()
        return p

    @classmethod
    def abrir(cls, pasta: str | Path) -> "Projeto":
        pasta = Path(pasta)
        arq = pasta / ARQUIVO
        if not arq.exists():
            raise FileNotFoundError(f"Não há {ARQUIVO} em {pasta}")
        return cls(pasta, json.loads(arq.read_text(encoding="utf-8")))

    @staticmethod
    def listar(pasta_base: str) -> list["Projeto"]:
        base = Path(pasta_base)
        if not base.exists():
            return []
        projetos = []
        for p in sorted(base.iterdir(), reverse=True):
            if (p / ARQUIVO).exists():
                try:
                    projetos.append(Projeto.abrir(p))
                except (OSError, ValueError):
                    continue
        return projetos

    def excluir(self, definitivo: bool = False) -> None:
        """Envia a pasta do serviço para a Lixeira (ou apaga de vez, se `definitivo`)."""
        if definitivo:
            shutil.rmtree(self.pasta)
        else:
            from send2trash import send2trash
            send2trash(str(self.pasta))

    # ---------- persistência ----------
    def salvar(self) -> None:
        self.dados["atualizado_em"] = _agora()
        tmp = self.pasta / (ARQUIVO + ".tmp")
        tmp.write_text(json.dumps(self.dados, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.pasta / ARQUIVO)   # gravação atômica: nunca deixa o arquivo pela metade

    def registrar(self, evento: str) -> None:
        self.dados["historico"].append({"quando": _agora(), "evento": evento})
        self.salvar()

    # ---------- etapas ----------
    def concluida(self, etapa: str) -> bool:
        return etapa in self.dados["concluidas"]

    def concluir(self, etapa: str) -> None:
        if etapa not in self.dados["concluidas"]:
            self.dados["concluidas"].append(etapa)
        self.dados["erro"] = None
        self.registrar(f"Etapa concluída: {dict(ETAPAS)[etapa]}")

    def reabrir_a_partir(self, etapa: str) -> None:
        """Desfaz a etapa informada e todas as seguintes (para refazer)."""
        i = CHAVES.index(etapa)
        self.dados["concluidas"] = [e for e in self.dados["concluidas"] if CHAVES.index(e) < i]
        self.registrar(f"Refazendo a partir de: {dict(ETAPAS)[etapa]}")

    def proxima_etapa(self) -> str | None:
        for e in CHAVES:
            if not self.concluida(e):
                return e
        return None

    def registrar_erro(self, etapa: str, msg: str) -> None:
        self.dados["erro"] = {"etapa": etapa, "mensagem": msg, "quando": _agora()}
        self.registrar(f"Erro em {dict(ETAPAS)[etapa]}: {msg[:300]}")

    # ---------- caminhos ----------
    @property
    def nome(self) -> str:
        return self.dados["nome"]

    @property
    def video(self) -> Path:
        if not self.dados.get("video"):
            raise RuntimeError("O vídeo ainda não foi baixado.")
        return self.pasta / self.dados["video"]

    @property
    def origem_url(self) -> str | None:
        return self.dados.get("origem_url")

    @property
    def chamado(self) -> Path | None:
        rel = self.dados.get("origem_chamado")
        return self.pasta / rel if rel else None

    @property
    def documento_fonte(self) -> Path | None:
        rel = self.dados.get("origem_documento")
        return self.pasta / rel if rel else None

    @property
    def sugestoes_ia(self) -> bool:
        """Chamado/documento: a IA pode sugerir pontos além do que está escrito (padrão: não)."""
        return bool(self.dados.get("sugestoes_ia", self.dados.get("chamado_sugestoes", False)))

    @property
    def tipo(self) -> str:
        """video (arquivo), link, chamado ou documento (Word/PDF)."""
        if self.dados.get("origem_chamado"):
            return "chamado"
        if self.dados.get("origem_documento"):
            return "documento"
        return "link" if self.dados.get("origem_url") else "video"

    def rotulo(self, etapa: str) -> str:
        if self.tipo == "chamado":
            especiais = {"importado": "Chamado importado", "transcrito": "Histórico do chamado lido",
                         "telas": "Imagens do chamado extraídas"}
            if etapa in especiais:
                return especiais[etapa]
        if self.tipo == "documento":
            especiais = {"importado": "Documento importado", "transcrito": "Texto do documento lido",
                         "telas": "Imagens do documento extraídas"}
            if etapa in especiais:
                return especiais[etapa]
        return dict(ETAPAS)[etapa]

    def sub(self, nome: str) -> Path:
        p = self.pasta / nome
        p.mkdir(exist_ok=True)
        return p

    def ler_json(self, rel: str):
        arq = self.pasta / rel
        return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None

    def gravar_json(self, rel: str, conteudo) -> Path:
        arq = self.pasta / rel
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(arq.suffix + ".tmp")
        tmp.write_text(json.dumps(conteudo, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(arq)
        return arq

    def descricao_status(self) -> str:
        prox = self.proxima_etapa()
        if prox is None:
            return "Concluído"
        if self.dados.get("erro"):
            return f"Parado com erro em: {dict(ETAPAS)[self.dados['erro']['etapa']]}"
        if prox == "respondido":
            return "Aguardando suas respostas"
        return f"Próxima etapa: {dict(ETAPAS)[prox]}"
