# Submitting a mod / 投稿 MOD

English below · 中文在下方

> The host app and the tool that makes the lists have not been released yet, so mods cannot be used yet.

## Steps

1. Find out which adapter fits the game: see [Which adapter, which list](https://github.com/HapticBus/HapticBus/blob/main/docs/mod-format.md#which-adapter-which-list).
2. Copy the example that has the same kind of list to `mods/<your-game-id>` (lowercase, words joined by `-`, e.g. `mods/my-game`):

   | Example | For adapters | Its list |
   |---|---|---|
   | `mods/_examples/example-soundlist` | ending in `-soundlist` | `sounds.tsv` |
   | `mods/_examples/example-cuelist` | ending in `-cuelist` | `sounds.tsv`, with other columns |
   | `mods/_examples/example-routing` | ending in `-routing`; the lines depend on the adapter | `routing.tsv` |
   | `mods/_examples/example-clips` | ending in `-clips` | `clips.tsv` |

3. Edit `mod.json`:
   - `id` must equal the folder name.
   - `game.executables`: the game's `.exe` file name(s).
   - `game.gameVersions`: the version you tested, as Windows shows it: right-click the `.exe`, Properties, Details, File version.
   - `game.antiCheat`: must be `none`. Games with anti-cheat are not accepted for now, not even if they can be played without it. See the [anti-cheat policy](https://github.com/HapticBus/HapticBus/blob/main/docs/anticheat-policy.md).
   - `engine.adapter`: the adapter from step 1.
4. Put in your list. **Whatever is in it vibrates, and nothing else.** Music and speech must not be listed.
5. Optionally add a `README.md` in the folder with tested settings and known issues.
6. Check locally: `pip install jsonschema` then `python scripts/validate.py`. The host app skips fields that it does not know, so only this check finds a misspelled one.
7. Open a pull request and answer the questions in it. Say which game version and controller you tested with.

## Rules

- Only `mod.json`, the one list that the adapter reads, and `README*.md` are allowed in a mod folder. All of them are plain text (UTF-8).
- **No game assets** and no binaries. Game assets are audio, textures and in-game text, such as dialogue and descriptions.
- File names, hashes, lengths and categories of sounds are metadata and may be published.
- One game per mod; one mod per game. To improve an existing mod, edit it and bump `version`.
- You agree your mod is released under CC0-1.0.

---

> 主程式和產生清單的工具都還沒公開，所以 MOD 目前還不能實際使用。

## 步驟

1. 找出這款遊戲適用哪個轉接器：請看 [Which adapter, which list](https://github.com/HapticBus/HapticBus/blob/main/docs/mod-format.md#which-adapter-which-list)。
2. 挑一份清單種類相同的範例，複製成 `mods/<遊戲id>`（全小寫，單字用 `-` 連接，例如 `mods/my-game`）：

   | 範例 | 適用的轉接器 | 清單 |
   |---|---|---|
   | `mods/_examples/example-soundlist` | 結尾是 `-soundlist` | `sounds.tsv` |
   | `mods/_examples/example-cuelist` | 結尾是 `-cuelist` | `sounds.tsv`，欄位不同 |
   | `mods/_examples/example-routing` | 結尾是 `-routing`，內容依轉接器而不同 | `routing.tsv` |
   | `mods/_examples/example-clips` | 結尾是 `-clips` | `clips.tsv` |

3. 編輯 `mod.json`：
   - `id` 必須等於資料夾名稱。
   - `game.executables`：遊戲的 `.exe` 檔名。
   - `game.gameVersions`：你測過的版本，寫 Windows 顯示的那個：在 `.exe` 上按右鍵 →「內容」→「詳細資料」→「檔案版本」。
   - `game.antiCheat`：必須是 `none`。目前不收有反作弊的遊戲，可以關閉反作弊遊玩的也一樣，詳見[反作弊政策](https://github.com/HapticBus/HapticBus/blob/main/docs/anticheat-policy.md)。
   - `engine.adapter`：第 1 步找到的轉接器。
4. 放進你的清單。**列出來的就會震，沒列的不會。** 音樂和說話聲不可以列。
5. 可以在資料夾裡加一份 `README.md`，寫測試過的設定和已知問題。
6. 本機檢查：`pip install jsonschema` 後執行 `python scripts/validate.py`。主程式會略過不認得的欄位，所以打錯字只有這個檢查找得到。
7. 開 PR，回答裡面的問題，並註明測試的遊戲版本和手把。

## 規則

- MOD 資料夾裡只能有 `mod.json`、轉接器要讀的那一份清單，以及 `README*.md`，而且都必須是純文字（UTF-8）。
- **不能放遊戲素材**，也不能放執行檔。遊戲素材指音訊、貼圖，以及遊戲內的文字內容，例如台詞、說明文字。
- 音效的檔名、雜湊、長度、分類屬於中繼資料，可以公開。
- 一款遊戲一個 MOD。要改進現有的 MOD 就直接修改，並把 `version` 往上加。
- 投稿即表示你同意以 CC0-1.0 釋出。
