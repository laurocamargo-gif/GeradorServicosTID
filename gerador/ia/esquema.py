"""Formato (JSON Schema) da análise que a IA devolve. O mesmo formato é usado pelo
documento Word, pela tela de revisão e pelo arquivo salvo no projeto."""

_TXT = {"type": "string"}
_RET = {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4,
        "description": "Retângulo [x1, y1, x2, y2] em pixels da tela original"}

FIGURA = {
    "type": ["object", "null"],
    "properties": {
        "tela": {"type": "string", "description": "Nome do arquivo da tela, ex.: tela_00132.png"},
        "legenda": _TXT,
        "recorte": {"anyOf": [_RET, {"type": "null"}],
                    "description": "Região a mostrar (ex.: só a janela). null = tela inteira"},
        "destaques": {"type": "array", "items": _RET,
                      "description": "Regiões a contornar em vermelho (menu, botão, campo alterado)"},
    },
    "required": ["tela", "legenda", "recorte", "destaques"],
    "additionalProperties": False,
}

ANALISE = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string", "description": "Título curto do serviço"},
        "modulo": _TXT,
        "rotina": _TXT,
        "tipo_solicitacao": {"type": "string", "description": "Ex.: Alteração de regra, Nova funcionalidade, Correção, Relatório"},
        "abertura": {
            "type": "object",
            "properties": {
                "proposito": _TXT, "solicitante": _TXT, "caminho": _TXT,
                "descricao": _TXT, "tem_anexo": _TXT,
            },
            "required": ["proposito", "solicitante", "caminho", "descricao", "tem_anexo"],
            "additionalProperties": False,
        },
        "contexto": _TXT,
        "situacao_atual": _TXT,
        "situacao_desejada": _TXT,
        "passos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"texto": _TXT, "figura": FIGURA},
                "required": ["texto", "figura"],
                "additionalProperties": False,
            },
        },
        "regras": {
            "type": "array",
            "items": {"type": "object", "properties": {"id": _TXT, "texto": _TXT},
                      "required": ["id", "texto"], "additionalProperties": False},
        },
        "mensagem_sugerida": {"type": ["string", "null"]},
        "criterios": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": _TXT, "titulo": _TXT,
                    "linhas": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "palavra": {"type": "string", "enum": ["Dado", "E", "Quando", "Então", "Mas"]},
                                "texto": _TXT,
                            },
                            "required": ["palavra", "texto"], "additionalProperties": False,
                        },
                    },
                },
                "required": ["id", "titulo", "linhas"], "additionalProperties": False,
            },
        },
        "precondicao_testes": _TXT,
        "casos_teste": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": _TXT, "cenario": _TXT,
                    "passos": {"type": "array", "items": _TXT},
                    "resultado": _TXT,
                    "referencia": {"type": "string", "description": "Critério (CAxx) ou pergunta (Pxx) relacionada"},
                },
                "required": ["id", "cenario", "passos", "resultado", "referencia"],
                "additionalProperties": False,
            },
        },
        "perguntas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": _TXT,
                    "pergunta": _TXT,
                    "motivo": {"type": "string", "description": "Por que isso importa / o que o vídeo mostrou"},
                    "sugestao": {"type": "string", "description": "Resposta mais provável, para o usuário só confirmar"},
                },
                "required": ["id", "pergunta", "motivo", "sugestao"], "additionalProperties": False,
            },
        },
        "decisoes": {
            "type": "array",
            "items": {"type": "object", "properties": {"pergunta": _TXT, "resposta": _TXT},
                      "required": ["pergunta", "resposta"], "additionalProperties": False},
        },
    },
    "required": ["titulo", "modulo", "rotina", "tipo_solicitacao", "abertura", "contexto",
                 "situacao_atual", "situacao_desejada", "passos", "regras", "mensagem_sugerida",
                 "criterios", "precondicao_testes", "casos_teste", "perguntas", "decisoes"],
    "additionalProperties": False,
}


def _com_resumo(base: dict) -> dict:
    import copy
    s = copy.deepcopy(base)
    s["properties"]["resumo_mudancas"] = {
        "type": "string",
        "description": "O que mudou em relação à versão anterior, em até 6 linhas curtas começando com '- '",
    }
    s["required"] = s["required"] + ["resumo_mudancas"]
    return s


# Usado ao refazer uma análise: o mesmo formato, mais o resumo do que mudou.
ANALISE_COM_RESUMO = _com_resumo(ANALISE)
