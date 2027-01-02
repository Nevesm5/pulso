<img src="src/pulso.svg" width="96" alt="Ícone do Pulso">

# Pulso

Overlay de desempenho para jogos no Linux, feito para CachyOS com KDE Plasma (Wayland).

![Ilustração do overlay](docs/pulso-ilustracao.png)

*A imagem acima é uma ilustração com valores de exemplo, não uma captura real.*

## Recursos
- FPS (Vulkan/Proton e OpenGL), uso de CPU, GPU, VRAM e RAM
- Temperatura do processador e da placa de vídeo, com nomes dos dois
- Sete layouts, em qualquer canto da tela, com frametime e intensidade do fundo ajustável
- Atalho configurável para ligar e desligar

## Layouts
Escolha em **Pulso → Layout**. As imagens são ilustrações, não capturas reais.

### Cartão
Completo, com gráfico de FPS.

![Layout Cartão](docs/layout-cartao.png)

### Barra horizontal
As informações em uma linha.

![Layout Barra horizontal](docs/layout-barra.png)

### Mínimo
Só FPS e temperaturas.

![Layout Mínimo](docs/layout-minimo.png)

### Clássico
Estilo RivaTuner: texto direto na tela, sem fundo.

![Layout Clássico](docs/layout-classico.png)

### Grande
Só o FPS e o frametime, em tamanho grande.

![Layout Grande](docs/layout-grande.png)

### Vertical
Coluna estreita para o canto da tela.

![Layout Vertical](docs/layout-vertical.png)

### Terminal
Texto monoespaçado.

![Layout Terminal](docs/layout-terminal.png)

## Frametime e fundo
- **Frametime em ms:** aparece junto do FPS e pode ser desligado. Cartão e Clássico mostram também o pico.
- **Intensidade do fundo:** vai de 0 (sem fundo) a 100. O Clássico nunca tem fundo.

## Windows (em teste)
Baixe o `Pulso-windows-x64.zip` em **Releases**, extraia e abra o `Pulso.exe` como administrador.
**F10** liga e desliga, **F9** troca o layout. Use o jogo em janela sem bordas.
O FPS vem do [PresentMon](https://github.com/GameTechDev/PresentMon) e não é lido sob Wine.

## Instalação
1. Baixe o `Pulso-x86_64.AppImage` em **Releases**.
2. `chmod +x Pulso-x86_64.AppImage` e abra. Na primeira vez ele pode instalar dependências.
3. Na Steam, use como opção de inicialização: `/home/SEU_USUARIO/.local/bin/pulso-jogo %command%`

Fora da Steam: `~/.local/bin/pulso-jogo ./jogo`

## Trocar de layout pelo teclado
**Meta+F11** passa para o próximo layout, sem sair do jogo. A tecla pode ser mudada nas configurações.

## Abertura automática
Com **Abrir sozinho nos jogos** marcado, não é preciso configurar a Steam. Vale para jogos Vulkan
ou Proton abertos pela Steam, e para jogos Wine com `WINEPREFIX`. Jogos OpenGL ou nativos fora da
Steam ainda usam `pulso-jogo`. O contador passa a ser carregado nos jogos: desmarque a opção antes
de jogar títulos com anti-cheat.

## Uso
O overlay abre junto com o jogo e encerra quando ele fecha. Abra o **Pulso** pelo menu para escolher
os itens, o layout, a posição e o atalho. Fechar essa janela encerra o overlay.

## Limitações
- Não funciona no GNOME. Uso de GPUs Intel não é lido.
- Alguns jogos OpenGL podem não informar o FPS, e sem FPS o overlay não aparece.
- Com Alt+Tab e o jogo rodando ao fundo, o overlay pode continuar visível.
- O contador é carregado dentro do jogo: evite em jogos online com anti-cheat.

## Desenvolvimento
No Ubuntu ou em um sistema com compiladores 32/64 bits e cabeçalhos Vulkan, rode `./build.sh`.
Cada push na `main` que altere `src/`, `build.sh` ou o workflow gera uma nova release automaticamente.

| Arquivo | Função |
|---|---|
| `src/pulso.py` | overlay e configurações |
| `src/pulso_layer.cpp` | contador de FPS em Vulkan |
| `src/pulso_gl.c` | contador de FPS em OpenGL |
| `src/AppRun` | instalação e inicialização pelo AppImage |

## Windows (experimental)
Baixe o `Pulso-Windows.zip` em **Releases**, extraia tudo e abra `Pulso.exe` como administrador.
Para a temperatura do processador, instale o driver [PawnIO](https://pawnio.eu).

- O overlay aparece quando a janela em foco ocupa a tela e está gerando quadros (vídeos em tela cheia também contam).
- Use o jogo em tela cheia sem bordas; em tela cheia exclusiva o overlay não aparece.
- Minimize a janela do Pulso para jogar. Fechá-la encerra o programa.
- O FPS vem do [PresentMon](https://github.com/GameTechDev/PresentMon) e os sensores do LibreHardwareMonitor.
