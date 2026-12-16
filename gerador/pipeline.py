"""Executa as etapas do projeto em ordem, salvando o resultado de cada uma.

Pode ser interrompido a qualquer momento: ao rodar de novo, pula o que já foi concluído.
"""
from pathlib import Path
from typing import Callable

from . import chamado, documento, download, fonte_documento, multiplas, transcricao, video
from .config import Config
from .ia import criar_provedor
from .ia import esquema, prompts
from .projeto import ETAPAS, Projeto

Aviso = Callable[[str, float | None], None]   # (mensagem, fração 0..1 ou None)


class Interrompido(Exception):
    """A execução parou para o usuário agir (responder perguntas)."""


class Pipeline:
    def __init__(self, projeto: Projeto, cfg: Config, aviso: Aviso | None = None):
        self.p = projeto
        self.cfg = cfg
        self.aviso = aviso or (lambda m, f=None: None)
        self.ia = None
        self._cancelado = False

    def cancelar(self):
        self._cancelado = True
        if self.ia:
            self.ia.cancelar()

    def _checar(self):
        if self._cancelado:
            raise Interrompido("Execução pausada. O progresso foi salvo.")

    # ------------------------------------------------------------------ etapas
    def baixar_video(self):
        url = self.p.origem_url
        if not url:
            raise RuntimeError("Este serviço não tem vídeo nem link de origem.")
        self.aviso("Conectando ao link do vídeo…", None)
        arq = download.baixar(
            url, self.p.sub("video"), self.cfg.ffmpeg(),
            progresso=lambda f, txt: self.aviso(f"Baixando o vídeo… {txt}", f),
            cancelado=lambda: self._cancelado)
        self.p.dados["video"] = str(arq.relative_to(self.p.pasta))
        self.p.concluir("importado")

    def ler_chamado(self):
        self.aviso("Lendo o histórico do chamado…", None)
        dados = chamado.extrair(self.p.chamado, None)
        self.p.gravar_json("chamado.json", {k: v for k, v in dados.items()})
        (self.p.pasta / "chamado.txt").write_text(chamado.como_texto(dados), encoding="utf-8")
        self.p.concluir("transcrito")

    def extrair_imagens_chamado(self):
        from PIL import Image
        self.aviso("Separando as imagens do chamado…", None)
        dados = chamado.extrair(self.p.chamado, self.p.sub("telas"))
        for im in dados["imagens"]:
            with Image.open(self.p.pasta / "telas" / im["arquivo"]) as pil:
                video.grade(pil).save(self.p.sub("telas_grade") / im["arquivo"])
        info = {"tipo": "chamado", "numero": dados["numero"], "nome_arquivo": self.p.chamado.name,
                "telas": [{**im, "tempo": None} for im in dados["imagens"]]}
        self.p.gravar_json("video.json", info)
        self.p.concluir("telas")

    def ler_documento(self):
        self.aviso("Lendo o documento…", None)
        dados = fonte_documento.extrair(self.p.documento_fonte, None)
        self.p.gravar_json("documento.json", dados)
        (self.p.pasta / "documento.txt").write_text(fonte_documento.como_texto(dados), encoding="utf-8")
        self.p.concluir("transcrito")

    def extrair_imagens_documento(self):
        from PIL import Image
        self.aviso("Separando as imagens do documento…", None)
        dados = fonte_documento.extrair(self.p.documento_fonte, self.p.sub("telas"))
        for im in dados["imagens"]:
            with Image.open(self.p.pasta / "telas" / im["arquivo"]) as pil:
                video.grade(pil).save(self.p.sub("telas_grade") / im["arquivo"])
        info = {"tipo": "documento", "nome_arquivo": self.p.documento_fonte.name,
                "telas": [{**im, "tempo": None} for im in dados["imagens"]]}
        self.p.gravar_json("video.json", info)
        if dados.get("imagens_ignoradas"):
            self.p.registrar(f"Aviso: {dados['imagens_ignoradas']} imagem(ns) do documento ignorada(s) "
                             "(repetidas, muito pequenas ou em formato não suportado, como EMF/WMF)")
        self.p.concluir("telas")

    def _tem(self, tipo: str) -> bool:
        """O serviço tem uma fonte deste tipo (fonte única ou entre as várias)?"""
        return self.p.tipo == tipo or any(f["tipo"] == tipo for f in self.p.fontes)

    def importar(self):
        if self.p.tipo == "multiplo":
            return multiplas.importar(self)
        return self.baixar_video()

    def transcrever(self):
        if self.p.tipo == "multiplo":
            return multiplas.ler(self)
        if self.p.tipo == "chamado":
            return self.ler_chamado()
        if self.p.tipo == "documento":
            return self.ler_documento()
        self.aviso("Extraindo o áudio do vídeo…", None)
        audio = video.extrair_audio(self.cfg.ffmpeg(), self.p.video, self.p.pasta / "audio.pcm")
        self._checar()
        self.aviso(f"Transcrevendo o áudio (modelo {self.cfg.modelo_whisper}). "
                   "Na primeira vez o modelo é baixado.", 0.0)
        segs = transcricao.transcrever(audio, self.cfg.modelo_whisper, self.cfg.pasta_modelos_whisper,
                                       lambda f: self.aviso("Transcrevendo o áudio…", f))
        if not segs:
            raise RuntimeError("Nenhuma fala foi reconhecida no vídeo. Verifique se o vídeo tem áudio.")
        self.p.gravar_json("transcricao.json", segs)
        (self.p.pasta / "transcricao.txt").write_text(transcricao.como_texto(segs), encoding="utf-8")
        audio.unlink(missing_ok=True)
        self.p.concluir("transcrito")

    def extrair_telas(self):
        if self.p.tipo == "multiplo":
            return multiplas.extrair(self)
        if self.p.tipo == "chamado":
            return self.extrair_imagens_chamado()
        if self.p.tipo == "documento":
            return self.extrair_imagens_documento()
        ff = self.cfg.ffmpeg()
        self.aviso("Identificando as mudanças de tela…", None)
        momentos = video.selecionar_momentos(ff, self.p.video)
        self._checar()
        self.aviso(f"Extraindo {len(momentos)} telas…", None)
        telas = video.extrair_telas(ff, self.p.video, self.p.sub("telas"), self.p.sub("telas_grade"), momentos)
        info = {"duracao": video.duracao(ff, self.p.video), "nome_video": self.p.video.name, "telas": telas}
        self.p.gravar_json("video.json", info)
        self.p.concluir("telas")

    def analisar(self):
        self.ia = criar_provedor(self.cfg)
        self.aviso(f"Verificando {self.ia.nome}…", None)
        self.ia.verificar()
        info = self.p.ler_json("video.json")
        if self.p.tipo == "multiplo":
            prompt = prompts.analise_multipla(self.p.nome, self.p.dados.get("solicitante", ""),
                                              multiplas.secoes(self.p), info["telas"],
                                              multiplas.campos_abertura(self.p), sugestoes=self.p.sugestoes_ia)
            self.aviso(f"O Claude está juntando as {len(self.p.fontes)} fontes numa só especificação. "
                       "Isso costuma levar de 3 a 8 minutos…", None)
        elif self.p.tipo == "chamado":
            dados = self.p.ler_json("chamado.json")
            prompt = prompts.analise_chamado(self.p.nome, self.p.dados.get("solicitante", ""), dados["numero"],
                                             chamado.como_texto(dados), info["telas"], dados.get("campos"),
                                             sugestoes=self.p.sugestoes_ia)
            self.aviso("O Claude está lendo o chamado e as imagens anexadas. "
                       "Isso costuma levar de 2 a 5 minutos…", None)
        elif self.p.tipo == "documento":
            dados = self.p.ler_json("documento.json")
            prompt = prompts.analise_documento(self.p.nome, self.p.dados.get("solicitante", ""),
                                               dados["nome_arquivo"], fonte_documento.como_texto(dados),
                                               info["telas"], dados.get("campos"), sugestoes=self.p.sugestoes_ia,
                                               digitalizado=bool(dados.get("digitalizado")))
            self.aviso("O Claude está lendo o documento e as imagens. Isso costuma levar de 2 a 5 minutos…", None)
        else:
            segs = self.p.ler_json("transcricao.json")
            prompt = prompts.analise_inicial(self.p.nome, self.p.dados.get("solicitante", ""),
                                             transcricao.como_texto(segs), info["telas"])
            self.aviso("O Claude está assistindo às telas e lendo a transcrição. "
                       "Isso costuma levar de 2 a 6 minutos…", None)
        refazer = self.p.dados.get("refazer") or {}
        esq = esquema.ANALISE
        if refazer.get("modo") == "zero":
            anterior = self.p.analise_da_versao(self.p.versao_atual) or self.p.ler_json("ia/analise_final.json")
            prompt += "\n" + prompts.bloco_refazer(refazer["instrucoes"], anterior)
            esq = esquema.ANALISE_COM_RESUMO
            self.aviso("Refazendo a análise do zero com as suas instruções. Isso costuma levar de 2 a 6 minutos…", None)
        an = self.ia.gerar_json(prompt, esq, self.p.pasta, self.p.pasta / "ia" / "analise_inicial.log")
        if refazer.get("modo") == "zero":
            refazer["resumo"] = str(an.pop("resumo_mudancas", "") or "").strip()
            self.p.dados["refazer"] = refazer
        an.pop("resumo_mudancas", None)
        self._ajustar(an)
        if self.p.tipo in ("chamado", "documento") and not self.p.sugestoes_ia:
            an["perguntas"] = []        # modo fiel: sem perguntas, a especificação sai direto da fonte
        self.p.gravar_json("ia/analise_inicial.json", an)
        self.p.concluir("analisado")
        if not an.get("perguntas"):
            # Nada a perguntar: as etapas de perguntas e refinamento são dispensadas.
            self.p.gravar_json("ia/analise_final.json", an)
            self.p.concluir("respondido")
            self.p.concluir("refinado")

    def salvar_respostas(self, respostas: dict[str, str], finalizar: bool):
        """Chamado pela tela de perguntas. Pode salvar parcialmente e continuar depois."""
        self.p.dados["respostas"] = respostas
        self.p.salvar()
        if finalizar:
            self.p.concluir("respondido")

    def ajustar_analise(self, refazer: dict):
        """Refazer no modo 'ajuste': aplica as instruções sobre a análise atual."""
        self.ia = criar_provedor(self.cfg)
        self.aviso(f"Verificando {self.ia.nome}…", None)
        self.ia.verificar()
        atual = self.p.ler_json("ia/analise_final.json")
        telas = (self.p.ler_json("video.json") or {}).get("telas", [])
        self.aviso("O Claude está ajustando a especificação com as suas instruções. "
                   "Isso costuma levar de 1 a 3 minutos…", None)
        final = self.ia.gerar_json(
            prompts.ajuste(atual, refazer["instrucoes"], telas, self.p.dados.get("solicitante", ""),
                           fonte_chamado=self._tem("chamado"), fonte_documento=self._tem("documento")),
            esquema.ANALISE_COM_RESUMO, self.p.pasta, self.p.pasta / "ia" / "ajuste.log")
        refazer["resumo"] = str(final.pop("resumo_mudancas", "") or "").strip()
        self.p.dados["refazer"] = refazer
        self._ajustar(final)
        final["perguntas"] = []
        self.p.gravar_json("ia/analise_final.json", final)
        self.p.concluir("refinado")

    def refinar(self):
        refazer = self.p.dados.get("refazer") or {}
        if refazer.get("modo") == "ajuste":
            return self.ajustar_analise(refazer)
        self.ia = criar_provedor(self.cfg)
        an = self.p.ler_json("ia/analise_inicial.json")
        resp = self.p.dados.get("respostas", {})
        lista = [{"id": q["id"], "pergunta": q["pergunta"],
                  "resposta": (resp.get(q["id"]) or "").strip() or f"(sem resposta; manter sugestão: {q['sugestao']})"}
                 for q in an["perguntas"]]
        self.aviso("O Claude está incorporando as respostas na especificação…", None)
        final = self.ia.gerar_json(prompts.analise_final(an, lista, self.p.dados.get("solicitante", ""),
                                                         fonte_chamado=self._tem("chamado"),
                                                         fonte_documento=self._tem("documento")),
                                   esquema.ANALISE, self.p.pasta, self.p.pasta / "ia" / "analise_final.log")
        self._ajustar(final)
        final["perguntas"] = []
        self.p.gravar_json("ia/analise_final.json", final)
        self.p.concluir("refinado")

    def gerar_documento(self):
        self.aviso("Montando o documento Word…", None)
        an = self.p.ler_json("ia/analise_final.json")
        saida = self.p.sub("saida")
        (saida / "abertura.txt").write_text(documento.texto_abertura(an["abertura"]), encoding="utf-8")
        modelo = self.cfg.modelo()                 # modelo padrão deste computador
        arq = self.gerar_word([modelo], an)[0]
        self.p.dados["documento"] = str(arq.relative_to(self.p.pasta))
        self._versionar(an)
        self.p.concluir("documento")

    def gerar_word(self, modelos: list[dict], an: dict | None = None) -> list[Path]:
        """Gera um Word por modelo ({"nome", "secoes"}) a partir da análise atual, sem chamar a IA."""
        an = an or self.p.ler_json("ia/analise_final.json")
        saida = self.p.sub("saida")
        arquivos = []
        for m in modelos:
            secoes = m.get("secoes")
            avisos: list[str] = []
            arq = documento.gerar(an, self.p.pasta / "telas", self.p.pasta / "figuras",
                                  self.p.ler_json("video.json"),
                                  saida / documento.nome_arquivo(an["titulo"], m.get("nome", ""), secoes),
                                  avisos, secoes, m.get("nome", ""))
            for a in avisos:
                self.p.registrar(f"Aviso: {a}")
            self.p.registrar(f"Word gerado ({m.get('nome') or 'personalizado'}): {arq.name}")
            arquivos.append(arq)
        return arquivos

    def _versionar(self, an: dict):
        """Cada refação vira uma nova versão; gerar o Word de novo só atualiza a versão atual."""
        refazer = self.p.dados.pop("refazer", None)
        if refazer:
            self.p.registrar_versao(refazer["modo"], refazer.get("instrucoes", ""), refazer.get("resumo", ""))
        elif not self.p.versoes:
            self.p.registrar_versao("original")
        elif self.p.analise_da_versao(self.p.versao_atual) != an:
            self.p.registrar_versao("respostas")       # ex.: "Revisar respostas" mudou a análise
        else:
            self.p.atualizar_versao_atual()

    @staticmethod
    def _limpar(valor):
        """Remove aspas escapadas que às vezes vêm no texto da IA (\\" em vez de ")."""
        if isinstance(valor, str):
            return valor.replace('\\"', '"')
        if isinstance(valor, list):
            return [Pipeline._limpar(v) for v in valor]
        if isinstance(valor, dict):
            return {k: Pipeline._limpar(v) for k, v in valor.items()}
        return valor

    def _ajustar(self, an: dict):
        an.update(self._limpar(an))
        ab = an["abertura"]
        instr = ((self.p.dados.get("refazer") or {}).get("instrucoes") or "").lower()
        muda_abertura = any(k in instr for k in ("abertura", "propósito", "proposito", "caminho",
                                                 "solicitante", "descrição", "descricao", "tem anexo"))
        if self.p.tipo in ("chamado", "documento", "multiplo") and not muda_abertura:
            # Fidelidade: o rascunho de abertura escrito na fonte entra literalmente.
            campos = (self.p.ler_json(f"{self.p.tipo}.json") or {}).get("campos", {})
            for chave in ("proposito", "caminho", "descricao", "solicitante", "tem_anexo"):
                if campos.get(chave):
                    ab[chave] = campos[chave]
        sol = self.p.dados.get("solicitante")
        if sol:
            ab["solicitante"] = sol

    # ------------------------------------------------------------------ execução
    def executar(self):
        """Roda da próxima etapa pendente até o fim, ou até precisar do usuário."""
        passos = {
            "importado": self.importar,
            "transcrito": self.transcrever,
            "telas": self.extrair_telas,
            "analisado": self.analisar,
            "refinado": self.refinar,
            "documento": self.gerar_documento,
        }
        while (etapa := self.p.proxima_etapa()) is not None:
            self._checar()
            if etapa == "respondido":
                raise Interrompido("Responda às perguntas para continuar.")
            try:
                passos[etapa]()
            except Interrompido:
                raise
            except Exception as e:
                if self._cancelado:
                    raise Interrompido("Execução pausada. O progresso foi salvo.")
                self.p.registrar_erro(etapa, str(e))
                raise
        self.aviso("Concluído.", 1.0)


def rotulo(etapa: str) -> str:
    return dict(ETAPAS)[etapa]
