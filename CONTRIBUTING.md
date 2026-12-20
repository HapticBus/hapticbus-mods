# Submitting a mod / 投稿 MOD

English below · 中文在下方

## Steps

1. Copy `mods/_examples/example-lv1` to `mods/<your-game-id>` (lowercase, words joined by `-`, e.g. `mods/my-game`).
2. Edit `mod.json`:
   - `id` must equal the folder name.
   - `game.executables`: the game's `.exe` file name(s).
   - `game.antiCheat`: what the game uses. Games with anti-cheat are accepted only if they can be played with it disabled. See the [anti-cheat policy](https://github.com/HapticBus/HapticBus/blob/main/docs/anticheat-policy.md).
   - `engine.type`: `wwise`, `fmod`, `unreal`, `unity` or `other`.
   - `routing`: which buses/events to keep out (or let in). Until Mod Studio is released, use the engine's tools or community knowledge to find bus names; for stripped Wwise names use ShortIDs.
   - Games without bus or event names need a [sound-list mod](https://github.com/HapticBus/HapticBus/blob/main/docs/mod-format.md#sound-list-mods) instead; start from `mods/_examples/example-soundlist`. The host app and the tool that makes the lists are not released yet, so these mods cannot be used yet.
3. Optionally add a `README.md` in the folder with tested settings and known issues.
4. Check locally: `pip install jsonschema` then `python scripts/validate.py`.
5. Open a pull request. Say which game version and controller you tested with.

## Rules

- Only `mod.json` and `README*.md` are allowed in a mod folder, plus `sounds.tsv` in a sound-list mod.
- **No game assets** and no binaries. Game assets are audio, textures and in-game text, such as dialogue and descriptions.
- File names, hashes, lengths and categories of sounds are metadata and may be published.
- One game per mod; one mod per game. To improve an existing mod, edit it and bump `version`.
- You agree your mod is released under CC0-1.0.

---

## 步驟

1. 把 `mods/_examples/example-lv1` 複製成 `mods/<遊戲id>`（全小寫，單字用 `-` 連接，例如 `mods/my-game`）。
2. 編輯 `mod.json`：
   - `id` 必須等於資料夾名稱。
   - `game.executables`：遊戲的 `.exe` 檔名。
   - `game.antiCheat`：遊戲使用的反作弊。有反作弊的遊戲，只有在能關閉反作弊遊玩時才會收錄，詳見[反作弊政策](https://github.com/HapticBus/HapticBus/blob/main/docs/anticheat-policy.md)。
   - `engine.type`：`wwise`、`fmod`、`unreal`、`unity` 或 `other`。
   - `routing`：要排除（或放行）哪些 bus／事件。Mod Studio 推出前，可以用引擎的工具或社群已知資訊找 bus 名稱；Wwise 名稱被剝除時用 ShortID。
   - 沒有 bus、事件名稱可用的遊戲，要改做[清單型 MOD](https://github.com/HapticBus/HapticBus/blob/main/docs/mod-format.md#sound-list-mods)，範本是 `mods/_examples/example-soundlist`。主程式和產生清單的工具都還沒公開，所以這種 MOD 目前還不能實際使用。
3. 可以在資料夾裡加一份 `README.md`，寫測試過的設定和已知問題。
4. 本機檢查：`pip install jsonschema` 後執行 `python scripts/validate.py`。
5. 開 PR，註明測試的遊戲版本和手把。

## 規則

- MOD 資料夾裡只能有 `mod.json` 和 `README*.md`；清單型 MOD 可以再加 `sounds.tsv`。
- **不能放遊戲素材**，也不能放執行檔。遊戲素材指音訊、貼圖，以及遊戲內的文字內容，例如台詞、說明文字。
- 音效的檔名、雜湊、長度、分類屬於中繼資料，可以公開。
- 一款遊戲一個 MOD。要改進現有的 MOD 就直接修改，並把 `version` 往上加。
- 投稿即表示你同意以 CC0-1.0 釋出。
