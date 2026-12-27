# Configuration

PassKey keeps its settings in `data/config.json`. The file is created when settings are first saved. Everything except the language and window values can be changed in the desktop app under **Menu > Settings**.

| Key | Values | Default | Effect |
| --- | --- | --- | --- |
| `theme` | `dark`, `light`, `high-contrast` | `dark` | Colors of the desktop app |
| `idle_timeout_minutes` | whole number, 1 or more (1 to 60 in Settings) | `10` | Locks the desktop vault after this time without activity |
| `clipboard_auto_clear_seconds` | whole number, 0 or more (0 to 300 in Settings) | `30` | Clears a copied value in the desktop app. `0` turns it off |
| `read_only_mode` | `true`, `false` | `false` | Blocks adding, editing, deleting and restoring in the desktop app |
| `table_density` | `comfortable`, `compact` | `comfortable` | Row height |
| `confirm_on_exit` | `true`, `false` | `true` | Asks before closing the desktop app |
| `language` | `en`, `es`, `he` | `en` | Reserved. The interface is English only |
| `window_width`, `window_height`, `window_x`, `window_y` | pixels or `null` | `null` | Starting size and position |

A category is free text. Type a new one in the category field to create it.

Read-only mode prevents accidents. It is not an access control, because anyone who can edit `config.json` can turn it off.
