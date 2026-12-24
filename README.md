# Super Ping-Pong Tennis — Edição Reino Cogumelo

Jogo de **Ping-Pong arcade para 1 jogador** inspirado em **Mario Tennis**, com gráficos 2.5D leves e coloridos (60 FPS), jogável pelo **Executável Windows (`SuperPingPongTennis.exe`)**, direto pelo **VS Code**, pelo **Navegador** ou via **Python** (**Teclado**, **Mouse** ou **Webcam**).

---

## Como Jogar pelo Executável (`SuperPingPongTennis.exe`)

No **Windows**, basta dar um **duplo clique em `SuperPingPongTennis.exe`** — funciona mesmo em computadores **sem Python, sem `pip` e sem CMD liberado**:

- **Modo Automático Inteligente**: se o PC tiver `Python` com `pygame` instalado junto ao arquivo `main.py`, abre a versão Python completa; caso contrário, inicia automaticamente uma **janela de aplicativo nativa sem bordas** (Edge/Chrome/Brave em modo App) com gráficos 2.5D completos, som, Teclado, Mouse e Webcam!
- **Portátil (Standalone)**: o arquivo `SuperPingPongTennis.exe` já traz `super_ping_pong_web.html` **embutido dentro dele**, então você pode copiá-lo sozinho para a Área de Trabalho ou um pendrive e ele continuará funcionando perfeitamente. Se estiver na pasta do projeto e você editar `super_ping_pong_web.html`, o executável lê a versão em disco ao vivo sem precisar recompilar.

### Opções de Linha de Comando do `SuperPingPongTennis.exe`

| Flag | O que faz |
|---|---|
| `--web` | Força a abertura da Versão Web em janela nativa de aplicativo (sem barra de navegador). |
| `--python` | Força a execução via Python (`main.py`), usando fallback automático para `tkinter` se não houver `pygame`. |
| `--tk` | Força o modo nativo `tkinter` (`main.py --tk`), sem exigir bibliotecas externas. |
| `--browser` | Abre a Versão Web no navegador padrão do sistema em vez de janela App. |
| `--port <N>` | Define a porta HTTP local usada pelo servidor embutido (padrão: `0`, porta automática). |
| `--no-open` | Sobe apenas o servidor HTTP local e imprime `URL: http://127.0.0.1:<porta>/super_ping_pong_web.html` no terminal, sem abrir janela. |

*(Também aceita `--auto`, `--version`, `--help` e repassa opções do jogo como `--difficulty`, `--control`, `--camera-mode`, `--camera-index` e `--quick-start` para o `main.py`.)*

---

## Como Abrir e Jogar pelo VS Code

1. **Extrair e Abrir a Pasta**:
   - Extraia `Super_Ping_Pong_Tennis.zip` e abra a pasta `Super_Ping_Pong_Tennis` no **VS Code** (`File > Open Folder`).
2. **Atalho Rápido (`Ctrl+Shift+B`)**:
   - Pressione **`Ctrl+Shift+B`** para rodar a task padrão (*Jogar Super Ping-Pong Tennis (.exe)*): inicia `SuperPingPongTennis.exe` direto pelo VS Code no Windows (ou `python3 main.py` automaticamente no Linux/macOS).
3. **Executar e Depurar (`F5` — Run and Debug)**:
   - Pressione **`F5`** (ou abra a aba *Run and Debug*) e escolha entre as 4 configurações prontas em `.vscode/launch.json`:
     - *Jogar Super Ping-Pong Tennis (Python - F5)*
     - *Jogar Versão Web (Servidor Local + Navegador)*
     - *Jogar Modo Tkinter (Sem Pygame)*
     - *Jogar com Webcam (Modo Híbrido)*
4. **Jogar Dentro de uma Aba do VS Code**:
   - **Opção A (Live Preview)**: Instale a extensão recomendada *Live Preview* (`ms-vscode.live-server`, sugerida automaticamente em `.vscode/extensions.json`), clique com o botão direito em `super_ping_pong_web.html` e selecione ***Show Preview***.
   - **Opção B (Simple Browser)**: Execute a task *Servidor Web para Simple Browser do VS Code* (`Terminal > Run Task...`), aguarde o servidor iniciar na porta `8765` e abra `http://127.0.0.1:8765/super_ping_pong_web.html` pelo comando **`Simple Browser: Show`** (`Ctrl+Shift+P`).
5. **Recompilar o `.exe` e Rodar Testes**:
   - **`python build_launcher.py`** (ou `python3 build_launcher.py`): copia `super_ping_pong_web.html` para `launcher/embedded_web.html`, executa os testes/vet em Go e recompila `SuperPingPongTennis.exe` (launcher nativo em Go puro com o HTML embutido).
   - **`python build_exe.py`**: gera um executável Windows standalone em Python (`dist/SuperPingPongTennis_Python.exe`) via PyInstaller usando `SuperPingPongTennis.spec` (passe `--replace-main` se quiser substituir o `SuperPingPongTennis.exe` da raiz).
   - Use **`Terminal > Run Test Task`** (*Rodar Testes do Jogo*) para executar toda a suíte `unittest` em `tests/`.

---

## Como Rodar no PC do SENAI / Laboratório (Sem `.bat` e sem bloqueios)

Em computadores institucionais, o Windows frequentemente bloqueia scripts `.bat` (`SmartScreen` / restrição de CMD) e a criação de executáveis `.exe` em `.venv`. Por isso, o projeto está pronto para rodar de **3 formas 100% compatíveis**:

### 1. Mais Fácil (Zero Instalação): Versão Web (`super_ping_pong_web.html`)
- Dê um **duplo clique em `super_ping_pong_web.html`** para abrir direto no **Google Chrome** ou **Microsoft Edge**.
- Funciona **offline**, sem Python, sem `pip install` e sem bloqueios — com gráficos 2.5D completos, som, Teclado, Mouse e Webcam!
- *Dica para Webcam no Chrome/Edge*: se o navegador bloquear a câmera ao abrir como arquivo local (`file://`), abra a pasta no **VS Code** e clique em **▶ Run** no arquivo `abrir_versao_web.py` (ele abre a mesma página via `http://127.0.0.1` usando apenas a biblioteca padrão do Python).

### 2. Python Direto no VS Code / IDLE (Sem `.bat`, sem `.venv`)
1. Extraia a pasta e abra no **VS Code** (ou no **IDLE** do Python).
2. Abra o arquivo `main.py` e clique em **▶ Run Python File** (ou `F5`).
3. O jogo carrega instantaneamente:
   - Se o PC já tiver `pygame` instalado, abre a versão completa em `pygame-ce` (com áudio e webcam opcionais).
   - Se o PC **não tiver nenhuma biblioteca instalada**, `main.py` entra **automaticamente no modo nativo `tkinter`** (100% Python padrão, zero `pip install`!).
   - Se quiser abrir direto em modo `tkinter` ou Web pelo terminal/VS Code:
     - `python main.py --tk`
     - `python main.py --web`

### 3. Instalação mínima opcional (apenas se o laboratório permitir `pip`)
Se quiser instalar só o `pygame-ce` na sua conta de usuário (sem precisar de OpenCV/MediaPipe):
```bash
python -m pip install --user -r requirements-minimo.txt
```
Ou para o conjunto completo Python (com rastreamento MediaPipe de mão no Python):
```bash
python -m pip install --user -r requirements.txt
```

*(Linux/macOS pessoal: `./jogar.sh` continua disponível normalmente.)*

---

## Controles do Teclado, Controle (Gamepad) e Mouse

Funciona **plug-and-play** com controles Xbox, PlayStation (DualShock / DualSense), Switch Pro e controles USB/Bluetooth genéricos tanto no **Python (`main.py`)** quanto na **Versão Web (`super_ping_pong_web.html`)**!

| Ação | Teclado (Python & Web) | Controle (Xbox / PlayStation) |
|---|---|---|
| **Mover / Mirar** | `W A S D`, `Setas` (ou **Mouse** na Web) | `Analógico Esquerdo` ou `D-Pad` |
| **Topspin (Vermelho)** — quique rápido para frente | `Clique Esq.`, `J` ou `Z` | `A` / `×` |
| **Curva / Slice (Azul)** — curva lateral forte | `K` ou `X` (`Clique Dir.` na Web) | `B` / `○` |
| **Smash / Plano (Roxo)** — velocidade pura (+ forte no Ponto Estrela!) | `L` ou `C` | `X` / `□` |
| **Lob (Verde)** — bola alta por cima do rival | `I` ou `V` | `Y` / `△` |
| **Curtinha (Drop Shot)** — cai logo após a rede | Segure `S` (`↓`) + `I` / `V` | Segure `Baixo` + `Y` / `△` |
| **Carregar Aura** | Segure qualquer tecla/botão de rebatida | Segure `A`/`B`/`X`/`Y` |
| **Super Tacada Especial** | **100% Energia** + `Clique Esq.` ou `E` | **100% Energia** + `RB` (`R1`) ou `RT` (`R2`) |
| **Auto-Rebate (Assistência)** | `T` | `LB` (`L1`) |
| **Calibrar Câmera** | `Tab` / `F1` (em jogo) ou `C` (menu/pausa) | — |
| **Ocultar/Mostrar Câmera PiP** | `F3` (Python) | — |
| **Pausar / Som Mudo** | `ESC` ou `P` (Pausa) • `M` / `F4` (Mudo) | `Start` / `Options` (Pausa) |

---

## Mecânicas Inspiradas em Mario Tennis

- **4 Tipos de Golpe com Cores**: Topspin (Vermelho), Curva/Slice (Azul), Smash/Plano (Roxo) e Lob/Curtinha (Verde).
- **Aura de Carga**: Segurar o botão antes da bola chegar gera uma aura brilhante, aumentando a velocidade, curva e ganho de Energia.
- **Pontos Estrela (★)**: Bolas altas ou devoluções fracas geram uma estrela brilhante na mesa. Rebatendo de lá com Smash (`L`/`C`), você dispara um **Smash Estrela**!
- **Barra de Energia & Super Tacada**: Ao atingir `100%`, dispare seu ataque especial exclusivo de cada personagem (`Clique Esq.` / `E` ou gesto rápido na câmera). Quem tentar defender sem carga sofre **recuo (knockback)**!
- **Itens Opcionais**: *Super Cogumelo* (raquete gigante), *Raio* (encolhe o rival), *Flor de Fogo* (bola flamejante) e *Super Estrela* (turbo + carga automática).
- **5 Personagens & 3 Copas**: Marco, Léo, Princesa, Rei Koopa e Dino enfrentando Copa Cogumelo (Fácil), Copa Flor (Normal) e Copa Estrela (Difícil).

---

## Controle por Movimento com Webcam

Tanto na **Versão Web (`super_ping_pong_web.html`)** quanto no Python (quando `opencv-contrib-python` estiver instalado), existem 3 modos de rastreamento:

1. **Mão**: Rastreia a posição da sua mão e reconhece gestos rápidos para cima (Topspin), lado (Curva) e baixo (Smash).
2. **Raquete / Cor (com 1 Clique)**: Segure qualquer objeto colorido (tampa de caneta, crachá colorido, raquete) e clique diretamente nele na prévia da câmera para calibrar em 1 clique!
3. **Movimento Corporal**: Detecta qualquer movimento na frente da câmera sem exigir objeto colorido.
