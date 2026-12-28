<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="manual/images/banner-dark.webp">
    <img src="manual/images/banner-light.webp" alt="Raízes: uma árvore genealógica desenhada, com retratos nos galhos" width="100%">
  </picture>
</p>

<p align="center"><strong>A árvore genealógica da sua família, no seu próprio site privado.</strong><br>Cada pessoa tem a sua página, com a história, as fotos e as receitas. Grátis e seu.</p>

<p align="center"><a href="README.md">English</a> · <a href="README.es.md">Español</a> · <b>Português</b></p>

<p align="center">
  <a href="#experimente-em-cinco-minutos">Experimente</a> ·
  <a href="#faça-a-árvore-da-sua-família">Faça a sua</a> ·
  <a href="#compartilhe-com-a-família">Compartilhe</a> ·
  <a href="manual/README.md">Manual (em inglês)</a>
</p>

![A página inicial, com o nome da família ao lado de uma árvore de retratos](manual/images/pt-br-home.webp)

## O que é

Você anota quem é quem. O Raízes desenha a árvore e faz uma página para cada pessoa. A
sua família abre no celular ou no computador com uma senha compartilhada.

| | |
|---|---|
| 🌳 **A árvore se desenha sozinha** | Você só diz quem são os pais e os casais. Também cabem novos casamentos, adoções e padrastos. |
| 📖 **Uma página por pessoa** | A história, as fotos, gravações de voz, receitas e os lugares da sua vida. |
| 📰 **Novidades todo dia** | Aniversários, "neste dia" e uma lembrança quando não há mais nada. |
| 🗺️ **Um mapa** | Onde a família nasceu, viveu e vive. |
| 🔍 **Quem é?** | Uma página para as fotos antigas com alguém que ninguém reconhece. |
| 🔒 **Privado** | É seu, pede senha e não aparece nos buscadores. |

O site e o painel estão em **português e espanhol**. Cada um escolhe o idioma na bandeira
do alto.

<table>
  <tr>
    <td width="50%"><img src="manual/images/pt-br-tree.webp" alt="A árvore da família inteira, com um retrato em cada círculo"></td>
    <td width="50%"><img src="manual/images/pt-br-person.webp" alt="A página de uma pessoa, com os dados e os parentes"></td>
  </tr>
  <tr>
    <td align="center"><b>A árvore</b></td>
    <td align="center"><b>A página de uma pessoa</b></td>
  </tr>
</table>

![As novidades, a árvore e a página de uma pessoa no celular](manual/images/pt-br-phones.webp)

> Todas as pessoas destas imagens são inventadas, e as fotos são desenhos.

## Experimente em cinco minutos

Você vai ver o site com uma família inventada. Não precisa saber programar: copie cada
quadro cinza, cole e aperte Enter.

1. **Instale o Python** 3.12 ou mais novo em
   [python.org](https://www.python.org/downloads/). Se o instalador mostrar a opção
   **Add python.exe to PATH**, marque.

2. **Baixe o Raízes:** na [página do GitHub](https://github.com/Viugomendes/RAIZES),
   aperte o botão verde **Code** e depois **Download ZIP**. Descompacte o arquivo.

3. **Abra um terminal na pasta descompactada,** a que tem o arquivo `manage.py`. No
   Windows, clique com o botão direito em um espaço vazio da pasta e escolha **Abrir no
   Terminal**. No Mac, clique com o botão direito na pasta e escolha **Novo Terminal na
   Pasta** (em *Serviços*).

4. **Prepare.** Só na primeira vez; leva um ou dois minutos.

   Windows:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

   macOS ou Linux:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

5. **Responda a algumas perguntas** ([o que cada uma pede](#as-perguntas-do-instalador)).
   No fim ele mostra a **senha do painel**: anote, ela só aparece uma vez.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar --demo
   ```

   macOS ou Linux:

   ```bash
   .venv/bin/python manage.py instalar --demo
   ```

6. **Carregue a família inventada.** Ele mostra a **senha para abrir o site**, que
   substitui a que você escolheu para a família no passo 5.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py load_demo
   ```

   macOS ou Linux:

   ```bash
   .venv/bin/python manage.py load_demo
   ```

7. **Ligue o site:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS ou Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

Agora abra <http://localhost:8000/> no navegador. 🎉

Para parar, aperte `Ctrl+C` no terminal. Para abrir de novo outro dia, abra o terminal na
mesma pasta e repita só o passo 7.

### As perguntas do instalador

| Pergunta | O que escrever |
|---|---|
| *Nome da família* | O nome que aparece no alto do site, por exemplo `Família Souza` |
| *Idioma (pt-br ou es)* | `pt-br` para português ou `es` para espanhol |
| *Seu e-mail* | O seu e-mail: você vai entrar no painel com ele |
| *Senha de visualização* | A senha que a família vai digitar, com 8 caracteres ou mais. **Ela não aparece enquanto você digita.** Depois, mais uma vez |

## Faça a árvore da sua família

1. **Instale para valer.** Se o `servir` estiver ligado, pare antes com `Ctrl+C`. Ele faz
   as mesmas perguntas, já no idioma que você escolheu, e começa com a árvore vazia. A família inventada fica à parte.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar
   ```

   macOS ou Linux:

   ```bash
   .venv/bin/python manage.py instalar
   ```

2. **Ligue o site:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS ou Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

3. **Abra o painel** em <http://localhost:8000/painel/> com o seu e-mail e a senha do
   painel.

4. **Adicione você, seus pais e seus avós** em *Pessoas*. Só o nome é obrigatório: o
   resto pode esperar.

5. **Diga quem forma par com quem** em *Uniões*: escolha um casal e os filhos. O site
   descobre os irmãos, os netos e os primos.

6. **Escolha quem fica no centro** da árvore, em *configurações do site*.

Depois adicione fotos, histórias e receitas aos poucos. O manual, em inglês, explica
[como preencher os dados](manual/the-panel.md#filling-in-the-data) e
[quais fotos e gravações funcionam](manual/photos-and-recordings.md).

### Guarde uma cópia

Isto salva a família inteira em um arquivo, dentro da pasta `backups`. Leve para outro
disco: quem tiver esse arquivo pode ler tudo.

Windows:

```powershell
.venv\Scripts\python manage.py backup
```

macOS ou Linux:

```bash
.venv/bin/python manage.py backup
```

## Compartilhe com a família

Comece pela primeira opção. Você pode mudar depois sem perder nada.

| Onde fica | Preço | Serve para | |
|---|---|---|---|
| **Só no seu computador** | Grátis | Preencher a árvore com calma | É o que você já tem |
| **No Wi-Fi de casa** | Grátis | Mostrar nos celulares de casa | [Como](manual/hosting.md#on-the-home-network) |
| **No seu computador, de qualquer lugar** | Grátis, ou um domínio (uns US$ 10 por ano) | Parentes longe, com o seu computador ligado | [Como](manual/hosting.md#my-computer--cloudflare-tunnel) |
| **Cloudflare Pages** | Grátis | Parentes longe, com o seu computador desligado | [Como](manual/cloudflare-pages.md) |
| **Um servidor alugado** | A partir de uns US$ 5 por mês | Sempre ligado, e editar de qualquer lugar | [Como](manual/hosting.md#paid-server--domain) |

As três últimas têm mais passos e os guias estão em inglês: peça ajuda a quem se dá melhor
com computadores na família. No Cloudflare Pages a família só olha: você edita no seu
computador e publica de novo. Com as outras duas você também pode
[convidar cada parente](manual/the-panel.md#inviting-a-relative) com um código QR ou uma
mensagem de WhatsApp, e o site conta o que cada pessoa é para ele ou ela.

## Os dados são seus

- A sua família fica na pasta `data`, no lugar onde você liga o Raízes. Ninguém mais recebe
  esses dados, a não ser que você escolha o Cloudflare Pages ou um servidor alugado: aí
  essa empresa guarda o site para você.
- As fotos e gravações aparecem sem os dados escondidos, como o lugar onde foram feitas.
  Os originais nunca são publicados.
- Nunca envie as pastas `data` ou `backups`, nem o arquivo `.env`, para o GitHub ou outro
  lugar público. O Git já ignora tudo isso.

## Se algo der errado

| O que acontece | O que fazer |
|---|---|
| Não reconhece "python" | Instale o Python de novo, marque **Add python.exe to PATH** se aparecer e abra um terminal novo |
| "can't open file manage.py" | O terminal está em outra pasta: volte ao passo 3 |
| Perdi a senha da família | Escolha outra no painel, em *configurações do site* |
| Esqueci a senha do painel | Use o link da página de entrada do painel. Sem e-mail configurado, [a mensagem fica salva em um arquivo](manual/email.md) |
| A página não abre | Olhe o terminal: o `servir` precisa estar ligado |

Outra coisa? [Abra um aviso](https://github.com/Viugomendes/RAIZES/issues), sem nomes,
fotos nem senhas da sua família: qualquer um pode ler.

## Para quem quer mais

O Raízes é feito com Django e SQLite, sem nada para compilar. O
**[manual](manual/README.md)**, em inglês, explica os servidores, os ajustes, as cópias e
[como o código está organizado](manual/code.md).

## Licença

Software livre, com licença [AGPL-3.0](LICENSE). Copyright (C) 2026 Viugomendes.

Use para a sua família, mude e compartilhe. Se você mudar o código e deixar outros usarem a
sua versão pela internet, parentes incluídos, ofereça o seu código com a mesma licença:
basta um link para a sua cópia do repositório. Usar sem mudanças não exige nada.

A letra dos títulos é a [Fraunces](https://github.com/undercasetype/Fraunces), com licença
[SIL Open Font License](static/vendor/fraunces/LICENSE.txt).
