# Gerador de Serviços TID

Aplicação Windows que transforma um **vídeo explicativo** de um serviço em:

1. **Texto de abertura** no padrão TID (Propósito, Solicitante, Caminho, Descrição, Tem anexo?), pronto para copiar e colar no sistema;
2. **Especificação em Word** com a identidade visual da TID: telas do vídeo recortadas e destacadas, regras de negócio, decisões, **critérios de aceite** (Dado/Quando/Então) e **casos de teste**;
3. Transcrição do vídeo como anexo.

## Como funciona

| Etapa | O que acontece | Onde roda |
|---|---|---|
| Vídeo importado | O vídeo é copiado para a pasta do serviço, ou baixado do link informado (para chamado: o arquivo é copiado) | local / internet |
| Áudio transcrito | Whisper (faster-whisper) transcreve a fala | local, offline após baixar o modelo |
| Telas extraídas | ffmpeg captura cada mudança de tela, inclusive menus | local |
| Análise inicial | O Claude lê a transcrição, olha as telas e monta a especificação e as perguntas | Claude Code instalado na máquina |
| Perguntas respondidas | **O app pergunta na tela** o que o vídeo não deixou claro | você |
| Análise final | O Claude incorpora as respostas | Claude Code |
| Documentação gerada | Word + texto de abertura | local |

### Vídeo por arquivo ou por link

Na tela **Novo serviço**, escolha **Arquivo do computador** (arraste o vídeo ou clique para escolher) ou **Link da web** (cole o link gerado pela ferramenta de vídeos e clique em **Verificar** para ver título, duração e miniatura). O download usa o [yt-dlp](https://github.com/yt-dlp/yt-dlp) e funciona com links diretos (.mp4 etc.), páginas que exibem o vídeo e plataformas como YouTube, Vimeo, Loom e SharePoint. O link precisa abrir **sem login**. Se a ferramenta exigir login, gere um link público de compartilhamento ou baixe o vídeo e use a opção de arquivo.

### Arquivo de chamado

A terceira opção, **Chamado (arquivo)**, recebe o arquivo `.txt` exportado do sistema de chamados: o histórico do chamado em HTML, codificado em base64. O programa lê todas as mensagens (comentários internos, respostas à cliente e respostas do solicitante) e as imagens anexadas, descartando as assinaturas de e-mail. Também identifica número, cliente, caminho, app, solicitante e propósito, e preenche o nome do serviço e o solicitante. O que foi combinado com o cliente vira **decisão registrada** no documento. Como o chamado costuma trazer tudo, a IA só faz perguntas se faltar algo essencial. Cada serviço usa uma única fonte: vídeo, link ou chamado.

### Documento Word ou PDF

A quarta opção, **Word / PDF**, recebe um documento que já descreve as alterações (`.docx` ou `.pdf`; um `.doc` antigo deve ser salvo antes como `.docx`). O programa lê o texto na ordem, com títulos, listas e tabelas, e **aproveita as imagens do documento como figuras**. Imagens repetidas, ícones e formatos que não consegue abrir (EMF/WMF) são ignorados, com um aviso no histórico. Um PDF escaneado, sem texto, tem as páginas lidas como imagens. Como no chamado, a especificação é **fiel ao documento** por padrão, e a opção "Permitir que a IA sugira pontos pertinentes" vale também para esta fonte.

### Várias fontes no mesmo serviço

Em **Novo serviço**, escolha uma fonte e clique em **Adicionar outra fonte** quantas vezes precisar, combinando vídeos, links, chamados e documentos, sem limite. A fonte que estiver escolhida ao clicar em **Iniciar** também entra. Cada fonte é processada como numa fonte única, na pasta `fontes/fN`, e as telas e imagens recebem o prefixo da fonte (`f1_`, `f2_`…). A IA monta **uma única especificação** seguindo esta regra de prioridade:
- **chamado e documento definem** o serviço: o que fazer, a solução combinada e as regras;
- **o vídeo complementa**, com a explicação, o caminho nas telas e as figuras;
- **contradições entre as fontes viram perguntas**, mesmo no modo fiel, com a sugestão de seguir o chamado ou o documento.

Um serviço com uma fonte só continua funcionando como antes.

### Refazer a análise e versões

Na tela de resultado, **Refazer análise…** abre uma janela para passar instruções à IA. Vale para as quatro fontes: vídeo, link, chamado e Word/PDF.
- **Ajustar a análise atual** (recomendado): a IA muda só o que foi pedido e mantém o resto. É mais rápido e mais barato.
- **Refazer do zero**: a IA lê de novo a fonte e as telas e refaz tudo, levando as instruções em conta.
- **Atalhos** acrescentam pedidos comuns ao texto: mais testes de exceção, texto mais enxuto, não acrescentar nada, corrigir o caminho.
- Cada refação gera uma **nova versão** (v1, v2…), com o seu próprio Word e as instruções usadas, guardada em `versoes/`. A tela mostra **o que mudou** e permite abrir ou **voltar a usar** qualquer versão.
- A fidelidade ao chamado e ao documento continua valendo, e a abertura escrita na fonte segue literal, a não ser que a instrução fale da abertura.

### Word por partes (modelos por setor)

Nem todo setor precisa do documento inteiro. Em **Configurações › Documento Word** ficam os modelos, cada um com as seções que entram no Word:

| Modelo | Seções |
|---|---|
| Desenvolvimento | documento completo (padrão) |
| Solicitações | Contexto e objetivo, Caminho no sistema |
| Testes | Caminho no sistema, Critérios de aceite, Casos de teste |

- Os modelos podem ser editados, criados e excluídos em **Editar modelos…**.
- O **modelo padrão deste computador** é aplicado automaticamente quando a análise termina. Assim, a equipe de solicitações recebe só as partes dela.
- Na tela de resultado, **Gerar Word…** gera o documento com um ou mais modelos de uma vez (um arquivo por modelo, como `… - Solicitações.docx`) ou com seções avulsas. Funciona também em serviços já gerados e **não chama a IA** de novo.
- O documento parcial mantém a capa com o logo e a identificação do serviço, e as seções são renumeradas sem buracos.


Cada serviço fica em uma pasta própria (padrão: `Documentos\Servicos TID`). Ao terminar, cada etapa grava o seu resultado em `projeto.json`. Se o programa for fechado, pausado ou der erro, basta abrir o serviço na lista e clicar em **Continuar**: o que já foi feito não é refeito. Na tela de perguntas existe **Salvar e continuar depois**. **Refazer a partir de…** permite repetir uma etapa.

```
2026-12-01 1930 - Romaneio Valor Frete/
├─ projeto.json          estado, respostas e histórico
├─ video/                cópia do vídeo
├─ transcricao.json/.txt
├─ telas/  telas_grade/  telas capturadas (e com régua de coordenadas, para a IA)
├─ ia/                   análises, prompts e logs do Claude
├─ figuras/              figuras recortadas e destacadas
└─ saida/                abertura.txt e Especificacao - ....docx
```

## Requisitos na máquina

- Windows 10/11 64 bits.
- **Inteligência artificial**, em uma destas três formas (escolha em **Configurações › Inteligência artificial** e clique em **Testar conexão**):
  1. **Minha conta Claude (sem custo por serviço):** Claude Code de linha de comando instalado e com login feito. Para instalar, rode no PowerShell `irm https://claude.ai/install.ps1 | iex`, depois `claude` uma vez para fazer login (`/exit` para sair). O app encontra o Claude no PATH ou em `%USERPROFILE%\.local\bin\claude.exe`.
  2. **Chave de API da Anthropic (cobrança por uso):** chave criada em console.anthropic.com, guardada criptografada (DPAPI do Windows). *Econômico* usa o Claude Haiku 5.5 (cerca de US$ 0,02 por serviço) e *Máxima qualidade* usa o Claude Opus 5.5 (cerca de US$ 0,50 a 1,00 por serviço).
  3. **Azure · Claude no Microsoft Foundry (conta da empresa):** Endpoint (ou nome do recurso), Key e nome da implantação, copiados do portal do Foundry. A cobrança fica na assinatura Azure.
Nas opções 2 e 3, as telas são anexadas à mensagem como imagens e a resposta volta pela saída estruturada (JSON no formato de `gerador/ia/esquema.py`). Em nenhuma das opções o vídeo ou o áudio sai do computador.

## Instalar

1. Baixe `GeradorServicosTID-windows.zip` em **GitHub › Actions › Gerar executável Windows › (última execução) › Artifacts**.
2. Descompacte em uma pasta (ex.: `C:\Programas\GeradorServicosTID`).
3. Execute `GeradorServicosTID.exe`.

## Dicas para gravar o vídeo

- Grave em Full HD e com a janela do sistema maximizada ou bem visível.
- Fale o caminho de menus enquanto navega e diga o nome do campo/botão envolvido.
- Explique o comportamento atual, o desejado e as exceções que conhecer (valores limite, inclusão × alteração, permissões).

## Desenvolvimento

```bash
pip install -r requirements-dev.txt
python main.py                      # interface
python main.py --cli VIDEO "Nome"   # sem interface
python -m pytest -q tests
pyinstaller gerador.spec            # gera dist/GeradorServicosTID/
```

O padrão de abertura e as instruções da IA ficam em `gerador/ia/prompts.py`. A identidade visual fica em `gerador/marca.py`.

## Exemplo

`exemplos/romaneio-valor-frete/`: saída gerada a partir do vídeo do Romaneio (Valor Frete obrigatório).
