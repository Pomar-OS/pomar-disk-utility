🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Utilitário de Disco

Discos internos e externos com uso, saúde (S.M.A.R.T.), Primeiros Socorros, montar, ejetar e apagar pendrives.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Utilitário de Disco](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/utilitario-de-disco.webp)

## O que faz

- Nomes amigáveis: EFI, Macintosh HD (macOS), Recovery, Linux
- Barra de uso, dados do volume e S.M.A.R.T. sem senha
- Primeiros Socorros só leitura (fsck -n), em volume desmontado
- Apagar e Particionar só em disco removível, confirmando com o nome do dispositivo
- O disco do sistema nunca pode ser apagado: a regra é conferida de novo na hora

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

