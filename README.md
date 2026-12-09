# pdf_app: Compressor de PDF

Programa para Windows que deixa PDFs dentro do limite de tamanho dos sistemas de
peticionamento eletrônico (**10 MB**).

Por segurança, o app não mira no limite exato: com a opção **"Usar margem de segurança"**
(ligada por padrão), os arquivos gerados ficam com no máximo **9.500.000 bytes**, porque
alguns sistemas contam o tamanho de forma diferente e um arquivo de 9,9 MB pode ser
recusado. Com a opção desligada, o máximo é 10.000.000 bytes.

## O que ele faz

1. **Comprime** o PDF em níveis progressivos e para no primeiro que fica abaixo do limite:

   | Nível | O que muda |
   |---|---|
   | 1. sem perda | remove dados duplicados e recompacta, sem mexer nas imagens |
   | 2. leve | imagens a 200 DPI, qualidade JPEG 80 |
   | 3. médio | 150 DPI, qualidade 70 |
   | 4. forte | 120 DPI, qualidade 60 |
   | 5. máximo | 100 DPI, qualidade 50 (não desce disso para manter o texto legível) |

   Cada nível parte do arquivo original, então a perda de qualidade não se acumula.

2. **Divide** o arquivo, se nem o nível máximo bastar: usa a versão mais comprimida e
   separa em partes de páginas consecutivas, no menor número possível de partes, com
   tamanhos equilibrados e todas abaixo do limite (`Processo_parte1de3.pdf`, ...).

   Em processos do **SEI**, a opção **Manter documentos do SEI inteiros** (ligada por padrão)
   lê o número do documento no rodapé de cada página, como `Petição Inicial (7176197)`, e
   evita cortar um documento entre duas partes. É uma preferência: um documento maior que o
   limite é repartido, e se o PDF não tiver esse rodapé a divisão segue página a página.

3. **Mantém assinaturas visíveis**: assinaturas eletrônicas, carimbos e outras anotações são
   desenhados no conteúdo da página, como faz o "Imprimir > Salvar como PDF" do Chrome. Assim
   continuam aparecendo em qualquer leitor e em cada parte de um arquivo dividido. A validade
   criptográfica da assinatura digital não é preservada (isso vale para qualquer programa
   que altere o PDF, inclusive o Chrome); o que fica é a marca visual. Dá para desligar em
   **Opções**.

4. **Registra tudo** em um log de execução, mostrado na janela (cartão "Log de execução") e
   gravado em `%APPDATA%\CompressorPDF\log.txt`, longe da pasta dos PDFs.

O arquivo original nunca é alterado e nada é enviado para a internet.

A janela usa o WebView2 do Windows (já instalado no Windows 10 e 11). Se ele não estiver
disponível, o programa abre a janela clássica.

## Como usar

1. Baixe o `CompressorPDF-Instalador.exe` na página de [Releases](../../releases) e abra-o. Ele
   instala só para o seu usuário (não pede senha de administrador) e cria um atalho no menu
   Iniciar. Para atualizar, basta rodar o instalador da versão nova; suas opções são mantidas.
   Se preferir não instalar, baixe o `CompressorPDF-portatil.zip`, extraia a pasta inteira e
   abra o `CompressorPDF.exe` de dentro dela.
2. Abra o programa e arraste PDFs (ou uma pasta) para a área pontilhada, ou clique nela
   para selecionar arquivos. Também dá para arrastar PDFs para cima do ícone do `.exe`. Cada
   arquivo aparece com nome, número de páginas e tamanho.
3. Clique em **Comprimir**. O botão mostra o progresso, cada item mostra a etapa atual e o
   cartão "Como a compressão funciona" destaca o nível que está sendo testado.
4. Ao terminar, clique em **Conferir** em um item para ver o resultado dentro do programa:
   rolagem contínua pelas páginas, zoom, comparação com o original e o resumo (antes, depois e redução). Dali dá
   para abrir o arquivo ou a pasta.
5. Por padrão, os arquivos prontos ficam na mesma pasta de cada PDF. Em **Salvar os arquivos prontos**, dá
   para escolher outra pasta; nesse caso, um PDF que já cabia no limite é copiado para lá,
   para todos os prontos ficarem juntos. Os nomes são:
   - `<nome>_comprimido.pdf`, quando a compressão bastou;
   - as partes, quando foi preciso dividir, com o nome definido em **Nome das partes**.

### Nome das partes

Escolha um dos modelos prontos ou escreva o seu. Campos disponíveis:

| Campo | O que vira |
|---|---|
| `{nome}` | nome do PDF original, sem `.pdf` |
| `{parte}` | número da parte (`{parte:02d}` dá 01, 02...) |
| `{total}` | total de partes |
| `{inicio}` / `{fim}` | primeira e última página da parte |

Exemplos: `{nome}_parte{parte}de{total}` (padrão), `{nome} - Parte {parte} de {total}`,
`{nome}_{parte:02d}`, `{nome} - págs. {inicio}-{fim}`.

### Opções lembradas

A margem de segurança, o modelo de nome, a pasta de destino, a última pasta usada e o tema (claro, escuro ou do sistema), o tamanho do texto e o tamanho da janela ficam
salvos em `%APPDATA%\CompressorPDF\config.json` e voltam na próxima vez que o programa abrir.

> O Windows SmartScreen pode avisar que o programa não é reconhecido, porque o `.exe` não
> tem assinatura digital. Clique em "Mais informações" e depois em "Executar assim mesmo".

## Desenvolvimento

```bash
pip install -r requirements-dev.txt
python -m pytest            # testes
python -m pdf_app arquivo.pdf [--sem-margem]   # linha de comando
python app.py               # janela
```

O programa é gerado pelo GitHub Actions (`.github/workflows/build.yml`) em uma máquina
Windows, com o PyInstaller em modo pasta (`--onedir`) e o instalador do Inno Setup
(`instalador/CompressorPDF.iss`). A cada merge no `main`, o instalador e o zip portátil são
publicados em Releases com a versão de `pdf_app/__init__.py` (`__version__`). Para lançar uma
versão nova, aumente esse número.

Por que não um `.exe` único: nesse formato o Windows extrai o programa inteiro (~150 MB, quase
tudo PyMuPDF e WebView) para uma pasta temporária a cada abertura, e o antivírus confere tudo
de novo; era isso que fazia a janela demorar a aparecer. Pelo mesmo motivo, o PyMuPDF só é
carregado em segundo plano depois que a interface fica pronta (`pdf_app/_mupdf.py`).

Outros cuidados com a abertura (0.6.2): a janela fica num atributo privado da `Api`
(`_janela`), porque o pywebview percorre todo atributo público para montar a ponte com o
JavaScript, e percorrer a janela travava a interface; a retirada da "marca da internet" das
DLLs (`pdf_app/desbloquear.py`) roda só na primeira abertura de cada versão; e o log anota
quanto tempo a janela levou para ficar pronta ("Programa aberto ... janela pronta em X s").

Usa [PyMuPDF](https://pymupdf.readthedocs.io/) (licença AGPL).
