"""Claude pela API: Anthropic (chave de API, cobrança por uso) ou Microsoft Foundry (Azure da empresa).

Diferente do Claude Code local, aqui o modelo não abre arquivos: as telas citadas no prompt
("telas_grade/…png") são anexadas à própria mensagem como imagens, e a resposta volta no
formato do esquema por meio da saída estruturada (output_config.format).
"""
import base64
import copy
import io
import json
import re
from pathlib import Path

from PIL import Image

from .base import ErroIA, ProvedorIA

MODELOS = {
    "economico": "claude-haiku-5-5",     # Claude Haiku 5.5
    "maxima": "claude-opus-5-5",         # Claude Opus 5.5
}
_IMAGEM = re.compile(r"telas_grade/[\w\-. ]+?\.png")
_LIMITE_IMAGEM = 4_500_000   # bytes por imagem (a API aceita até 5 MB)


# ------------------------------------------------------------------ esquema compatível
def esquema_para_api(esquema: dict) -> dict:
    """A saída estruturada não aceita restrições de tamanho de lista nem `type` em lista.
    Converte `{"type": ["object", "null"], ...}` em `anyOf` e remove minItems/maxItems etc.
    (o conteúdo continua descrito em `description`)."""
    def conv(n):
        if isinstance(n, list):
            return [conv(x) for x in n]
        if not isinstance(n, dict):
            return n
        n = {k: conv(v) for k, v in n.items()
             if k not in ("minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum")}
        t = n.get("type")
        if isinstance(t, list) and "null" in t and len(t) == 2:
            base = dict(n)
            base["type"] = next(x for x in t if x != "null")
            desc = base.pop("description", None)
            novo = {"anyOf": [base, {"type": "null"}]}
            if desc:
                novo["description"] = desc
            return novo
        return n
    return conv(copy.deepcopy(esquema))


def _imagem_base64(arq: Path) -> tuple[str, str]:
    with Image.open(arq) as im:
        im = im.convert("RGB")
        if max(im.size) > 2400:
            im.thumbnail((2400, 2400))
        buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
        tipo = "image/png"
        if buf.tell() > _LIMITE_IMAGEM:
            buf = io.BytesIO(); im.save(buf, "JPEG", quality=85); tipo = "image/jpeg"
    return base64.standard_b64encode(buf.getvalue()).decode(), tipo


def normalizar_endpoint(valor: str) -> dict:
    """Aceita o nome do recurso ('meu-recurso') ou qualquer endereço do recurso copiado do portal:
    o do modelo ('https://meu-recurso.services.ai.azure.com/anthropic/v1/messages'), o do projeto
    ('https://meu-recurso.services.ai.azure.com/api/projects/meu-projeto') ou o dos serviços
    cognitivos ('https://meu-recurso.cognitiveservices.azure.com/'). Os modelos Claude no Foundry
    atendem sempre em https://<recurso>.services.ai.azure.com/anthropic/."""
    from urllib.parse import urlparse
    v = (valor or "").strip()
    if not v:
        return {}
    if not v.startswith(("http://", "https://")):
        return {"resource": v.strip("/")}
    host = (urlparse(v).hostname or "").lower()
    for sufixo in (".services.ai.azure.com", ".cognitiveservices.azure.com", ".openai.azure.com"):
        if host.endswith(sufixo):
            return {"resource": host[: -len(sufixo)]}
    # Outro domínio (ex.: gateway da empresa): usa o caminho até /anthropic
    v = v.split("?")[0]
    i = v.find("/anthropic")
    base = v[: i + len("/anthropic")] if i >= 0 else v.rstrip("/") + "/anthropic"
    return {"base_url": base.rstrip("/") + "/"}


def _mensagem_status(e) -> str:
    msg = f"A API respondeu com erro {e.status_code}: {e.message}"
    if "api-version" in str(e.message):
        msg += ("\n\nEsse erro aparece quando o endereço aponta para a API genérica do Azure, e não para "
                "a dos modelos Claude. Use o endereço do recurso: "
                "https://<recurso>.services.ai.azure.com/anthropic/ (ou só o nome do recurso).")
    return msg


class ClaudeAPI(ProvedorIA):
    def __init__(self, tipo: str, chave: str, modelo: str, endpoint: str = "", timeout_s: int = 1200):
        self.tipo = tipo                 # "anthropic" | "foundry"
        self.chave = chave
        self.modelo = modelo
        self.endpoint = endpoint
        self.timeout_s = timeout_s
        self.nome = "Claude (API da Anthropic)" if tipo == "anthropic" else "Claude (Microsoft Foundry)"
        self._stream = None
        self._cancelado = False

    # ---------------------------------------------------------------- cliente
    def _cliente(self):
        import anthropic
        if not self.chave:
            raise ErroIA("A chave da API não foi informada. Abra Configurações e informe a chave.")
        if self.tipo == "foundry":
            destino = normalizar_endpoint(self.endpoint)
            if not destino:
                raise ErroIA("Informe o endereço (endpoint) ou o nome do recurso do Microsoft Foundry em Configurações.")
            if not self.modelo:
                raise ErroIA("Informe o nome da implantação (deployment) do Microsoft Foundry em Configurações.")
            return anthropic.AnthropicFoundry(api_key=self.chave, timeout=self.timeout_s, **destino)
        return anthropic.Anthropic(api_key=self.chave, timeout=self.timeout_s)

    def verificar(self) -> str:
        self._cliente()
        return f"{self.nome} – modelo {self.modelo}"

    def testar_conexao(self) -> str:
        """Faz uma chamada mínima para validar chave, endereço e modelo."""
        import anthropic
        try:
            r = self._cliente().messages.create(
                model=self.modelo, max_tokens=64,
                messages=[{"role": "user", "content": "Responda apenas: ok"}])
        except ErroIA:
            raise
        except anthropic.AuthenticationError:
            raise ErroIA("Chave inválida: a API recusou a autenticação.")
        except anthropic.PermissionDeniedError:
            raise ErroIA("A chave não tem permissão para usar este modelo.")
        except anthropic.NotFoundError:
            raise ErroIA("Modelo, implantação ou endereço não encontrado. Confira o endpoint e o nome da implantação.")
        except anthropic.APIConnectionError:
            raise ErroIA("Não foi possível conectar. Verifique a internet, o proxy da empresa ou o endereço informado.")
        except anthropic.APIStatusError as e:
            raise ErroIA(_mensagem_status(e))
        return f"Conexão OK ({r.model})."

    # ---------------------------------------------------------------- geração
    def _conteudo(self, prompt: str, pasta: Path) -> list:
        nomes = list(dict.fromkeys(_IMAGEM.findall(prompt)))
        texto = prompt.replace("Abra TODAS com a ferramenta Read antes de responder:",
                               "Elas estão anexadas a esta mensagem, cada uma depois do seu nome:")
        texto = texto.replace("(abra com a ferramenta Read as que precisar;", "(elas estão anexadas a esta mensagem;")
        blocos = [{"type": "text", "text": texto}]
        for nome in nomes:
            arq = pasta / nome
            if not arq.exists():
                continue
            dados, tipo = _imagem_base64(arq)
            arquivo = Path(nome).name
            blocos.append({"type": "text", "text": f"Imagem {nome} (nas figuras, use no campo \"tela\" exatamente: {arquivo})"})
            blocos.append({"type": "image", "source": {"type": "base64", "media_type": tipo, "data": dados}})
        return blocos

    def gerar_json(self, prompt: str, esquema: dict, pasta_trabalho: Path, log: Path) -> dict:
        import anthropic
        self._cancelado = False
        log.parent.mkdir(parents=True, exist_ok=True)
        log.with_suffix(".prompt.txt").write_text(prompt, encoding="utf-8")
        cliente = self._cliente()
        params = dict(
            model=self.modelo,
            max_tokens=64000,
            messages=[{"role": "user", "content": self._conteudo(prompt, pasta_trabalho)}],
            output_config={"format": {"type": "json_schema", "schema": esquema_para_api(esquema)}},
        )
        if self.tipo == "anthropic":
            params["output_config"]["effort"] = "high"
        try:
            if self.tipo == "anthropic" and self.modelo == MODELOS["maxima"]:
                # Se um filtro de segurança recusar por engano, a API refaz a mesma pergunta
                # num modelo de reserva, dentro da mesma chamada.
                fluxo = cliente.beta.messages.stream(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
            else:
                fluxo = cliente.messages.stream(**params)
            with fluxo as s:
                self._stream = s
                resposta = s.get_final_message()
        except anthropic.AuthenticationError:
            raise ErroIA("Chave da API inválida. Confira em Configurações.")
        except anthropic.NotFoundError:
            raise ErroIA("Modelo, implantação ou endereço não encontrado. Confira em Configurações.")
        except anthropic.RateLimitError:
            raise ErroIA("Limite de uso da API atingido. Aguarde alguns minutos e clique em Continuar.")
        except anthropic.APIConnectionError:
            if self._cancelado:
                raise ErroIA("Operação cancelada pelo usuário.")
            raise ErroIA("Não foi possível conectar à API. Verifique a internet ou o proxy da empresa.")
        except anthropic.APIStatusError as e:
            raise ErroIA(_mensagem_status(e))
        except Exception:
            if self._cancelado:
                raise ErroIA("Operação cancelada pelo usuário.")
            raise
        finally:
            self._stream = None

        log.write_text(json.dumps({"modelo": resposta.model, "stop_reason": resposta.stop_reason,
                                   "uso": resposta.usage.model_dump() if resposta.usage else None},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        if resposta.stop_reason == "refusal":
            raise ErroIA("O Claude recusou o pedido por um filtro de segurança. Revise o conteúdo do vídeo/chamado.")
        if resposta.stop_reason == "max_tokens":
            raise ErroIA("A resposta da IA ficou maior que o limite e foi cortada. Tente novamente.")
        texto = next((b.text for b in resposta.content if getattr(b, "type", "") == "text"), "")
        try:
            return json.loads(texto)
        except ValueError:
            raise ErroIA("A IA não devolveu o JSON no formato esperado.")

    def cancelar(self) -> None:
        self._cancelado = True
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
