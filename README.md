# SonicOrigins-Native

Adaptação do [SXSG-Native](https://github.com/SFEZSergey/SXSG-Native) (`nx2android` / `nxnative`) para **Sonic Origins** (`01009FB016286000`, pacote `org.nx2a.t01009fb016286000`) com suporte nativo no dispositivo a **Updates (Patch NCA / BKTR)** e **DLCs (Add-On Content / `PublicData` NCA)**.

## Title IDs suportados

| Conteúdo | Title ID | Destino na extração |
| --- | --- | --- |
| Base (Sonic Origins) | `01009FB016286000` | `mods/` + `RomFS/` |
| Update (Patch v1.01–v2.0.1+) | `01009FB016286800` | Substitui `mods/` (ExeFS) e aplica camada BKTR sobre `RomFS/` |
| Plus Expansion Pack (DLC 1) | `01009FB016287001` | `aoc/1/` |
| Start Dash Pack (DLC 2) | `01009FB016287002` | `aoc/2/` |
| Premium Fun Pack (DLC 3) | `01009FB016287003` | `aoc/3/` |
| Classic Music Pack (DLC 4) | `01009FB016287004` | `aoc/4/` |

## O que foi implementado nesta adaptação

1. **Extrator de Updates no dispositivo (`nxnative/dm/android/nsp_extract.c`)**:
   - Suporta tanto arquivos separados (`Base .nsp/.xci` + `Update .nsp` + `DLC .nsp`s) quanto dumps unificados (*Super-NSP* / *Super-XCI*).
   - Quando um Update NCA (`enc_type == 4`) está presente, usa a seção 0 (ExeFS) do Update para os binários e aplica as tabelas **BKTR Indirect (`0x100`)**, **AesCtrEx (`0x120`)** e **Compression LZ4 (`0x178`)** sobre o RomFS Base.
   - Suporta `origins_mods.bin` (SXMP) de forma opcional: se presente e compatível com o `build_id`, aplica os patches; caso contrário, extrai os NSOs descomprimidos diretamente para `mods/`.
2. **Suporte completo a DLCs (`PublicData` NCA + `DM_AOC_DIR`)**:
   - Extrai a seção RomFS (`sec0`) de cada NCA de DLC (`ContentType == 5`) para `<filesDir>/aoc/<index>/`.
   - Atualiza `env.txt` com `DM_AOC_DIR=<filesDir>/aoc` e faz autodeteção em `front_android.c`, integrando diretamente com `nn::aoc::CountAddOnContent`, `nn::aoc::ListAddOnContent` (`hle_misc.c`) e `nn::fs::MountAddOnContent` (`hle_fs.c`).
3. **Launcher Android atualizado (`LauncherActivity.java` & `NspExtractor.java`)**:
   - Permite selecionar **Base NSP/XCI**, **`prod.keys`**, **Update NSP (opcional)** e **múltiplos DLC NSPs (opcional)**.
   - Inclui modo de atualização/instalação incremental de DLCs quando o jogo base já está extraído, e botão para abrir o gerenciador de Updates/DLCs sem apagar saves.
4. **Perfil do jogo (`nxnative/dm/games/01009FB016286000/`)**:
   - `game.tsv` e `android.tsv` configurados para Sonic Origins (programa único, sem `program1/`).

## Como integrar no repositório `SXSG-Native` e compilar

1. Copie os arquivos desta pasta mantendo a estrutura de diretórios sobre um clone de `SFEZSergey/SXSG-Native`.
2. Aplique a pequena adição em `nxnative/dm/android/front_android.c` descrita em `FRONT_ANDROID_AOC_PATCH.md` (autodeteção de `<g_root>/aoc` para `DM_AOC_DIR` e `shaders.dmsv` opcional).
3. Compile `libdmhost.so` + `libadrenotools` com o Android NDK:
   ```bash
   python3 nxnative/dm/android/build.py \
     --game 01009FB016286000 \
     --ndk "$ANDROID_NDK_HOME" \
     --release --adrenotools \
     --out .work/origins-release
   ```
4. Empacote o APK:
   ```bash
   python3 nxnative/dm/android/tools/pack_origins_apk.py \
     --libdmhost .work/origins-release/libdmhost.so \
     --adrenotools-dir .work/origins-release \
     --version-code 1 \
     --out .work/final-artifacts/SonicOrigins-Native.apk
   ```
   *(Opcionalmente passe `--shaders <caminho/shaders.dmsv>` e `--mods <caminho/origins_mods.bin>` se você gerar shaders pré-traduzidos ou patches SXMP para sua versão do jogo).*
