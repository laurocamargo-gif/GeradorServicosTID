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
    def criar_multiplo(cls, pasta_base: str, nome: str, fontes: list[dict], solicitante: str = "",
                       sugestoes: bool = False) -> "Projeto":
        """Serviço com várias fontes. Cada fonte: {"tipo": video|link|chamado|documento, "origem": arquivo ou URL}."""
        if len(fontes) < 2:
            raise ValueError("Use os serviços de fonte única para uma fonte só.")
        pasta = cls._nova_pasta(pasta_base, nome)
        (pasta / "video").rmdir()
        lista = []
        for i, f in enumerate(fontes, 1):
            fid = f"f{i}"
            d = pasta / "fontes" / fid
            d.mkdir(parents=True)
            item = {"id": fid, "tipo": f["tipo"], "feito": []}
            if f["tipo"] == "link":
                item.update(url=f["origem"].strip(), nome=f["origem"].strip(), arquivo=None)
            else:
                destino = d / Path(f["origem"]).name
                shutil.copy2(f["origem"], destino)
                item.update(arquivo=str(destino.relative_to(pasta)), nome=destino.name, feito=["importado"])
            lista.append(item)
        dados = cls._dados(nome, solicitante)
        dados["fontes"] = lista
        dados["sugestoes_ia"] = bool(sugestoes)
        if all("importado" in f["feito"] for f in lista):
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

    # ---------- versões (refazer análise) ----------
    MODOS = {"original": "Original", "ajuste": "Ajuste", "zero": "Refeita do zero",
             "respostas": "Respostas revisadas"}

    @property
    def versoes(self) -> list[dict]:
        return self.dados.get("versoes", [])

    @property
    def versao_atual(self) -> int:
        return int(self.dados.get("versao_atual") or (len(self.versoes) or 0))

    def registrar_versao(self, modo: str, instrucoes: str = "", resumo: str = "") -> int:
        """Guarda a análise e o Word atuais como uma nova versão (versoes/vN)."""
        doc = self.pasta / self.dados.get("documento", "")
        if not doc.is_file():
            raise FileNotFoundError("Não há documento gerado para guardar como versão.")
        n = len(self.versoes) + 1
        pasta = self.pasta / "versoes" / f"v{n}"
        pasta.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.pasta / "ia" / "analise_final.json", pasta / "analise.json")
        abertura = self.pasta / "saida" / "abertura.txt"
        if abertura.exists():
            shutil.copy2(abertura, pasta / "abertura.txt")
        destino = pasta / f"{doc.stem} (v{n}){doc.suffix}"
        shutil.copy2(doc, destino)
        self.dados.setdefault("versoes", []).append({
            "n": n, "criado_em": _agora(), "modo": modo, "instrucoes": instrucoes, "resumo": resumo,
            "documento": str(destino.relative_to(self.pasta)), "documento_saida": self.dados.get("documento"),
        })
        self.dados["versao_atual"] = n
        self.registrar(f"Versão {n} registrada ({self.MODOS.get(modo, modo)})")
        return n

    def atualizar_versao_atual(self) -> None:
        """O Word foi gerado de novo para a mesma análise: atualiza os arquivos da versão atual."""
        v = next((v for v in self.versoes if v["n"] == self.versao_atual), None)
        doc = self.pasta / self.dados.get("documento", "")
        if not v or not doc.is_file():
            return
        shutil.copy2(doc, self.pasta / v["documento"])
        abertura = self.pasta / "saida" / "abertura.txt"
        if abertura.exists():
            shutil.copy2(abertura, self.pasta / "versoes" / f"v{v['n']}" / "abertura.txt")
        v["documento_saida"] = self.dados.get("documento")
        self.salvar()

    def analise_da_versao(self, n: int) -> dict | None:
        return self.ler_json(f"versoes/v{n}/analise.json")

    def restaurar_versao(self, n: int) -> None:
        """Volta a usar uma versão anterior: análise, abertura e Word passam a ser os dela."""
        v = next((v for v in self.versoes if v["n"] == n), None)
        if not v:
            raise ValueError(f"Versão {n} não existe.")
        pasta = self.pasta / "versoes" / f"v{n}"
        shutil.copy2(pasta / "analise.json", self.pasta / "ia" / "analise_final.json")
        if (pasta / "abertura.txt").exists():
            shutil.copy2(pasta / "abertura.txt", self.sub("saida") / "abertura.txt")
        saida = self.pasta / (v.get("documento_saida") or f"saida/{Path(v['documento']).name}")
        saida.parent.mkdir(exist_ok=True)
        shutil.copy2(self.pasta / v["documento"], saida)
        self.dados["documento"] = str(saida.relative_to(self.pasta))
        self.dados["versao_atual"] = n
        self.registrar(f"Voltou para a versão {n}")

    def preparar_refazer(self, modo: str, instrucoes: str) -> None:
        """Agenda a refação: 'ajuste' (sobre a análise atual) ou 'zero' (lê a fonte de novo)."""
        if modo not in ("ajuste", "zero"):
            raise ValueError(modo)
        if not self.versoes and self.dados.get("documento"):
            self.registrar_versao("original")          # serviços gerados antes das versões existirem
        self.dados["refazer"] = {"modo": modo, "instrucoes": instrucoes.strip(), "quando": _agora()}
        if modo == "zero":
            self.dados["respostas"] = {}       # perguntas novas não herdam respostas antigas
        self.reabrir_a_partir("refinado" if modo == "ajuste" else "analisado")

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
    def fontes(self) -> list[dict]:
        """Serviço com várias fontes; vazio nos serviços de fonte única."""
        return self.dados.get("fontes", [])

    @property
    def tipo(self) -> str:
        """video (arquivo), link, chamado, documento (Word/PDF) ou multiplo (várias fontes)."""
        if self.dados.get("fontes"):
            return "multiplo"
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
        if self.tipo == "multiplo":
            especiais = {"importado": f"Fontes importadas ({len(self.fontes)})",
                         "transcrito": "Fontes lidas (transcrições e textos)",
                         "telas": "Telas e imagens extraídas"}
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
