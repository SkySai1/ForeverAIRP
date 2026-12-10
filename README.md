# ForeverAIRP

[English](README.md) · [Русский](docs/README.ru.md) · [Deutsch](docs/README.de.md) · [Français](docs/README.fr.md) · [Español](docs/README.es.md)

Translate player and NPC messages in WoW Forever and write replies in your character’s language. Click the pencil beside a chat line, choose **Translate**, **Compose reply** or **Compose RP reply**, then copy the selected request. The Windows assistant processes it in the background. After the ready sound, paste the result back into the same window.

## Installation

1. Copy the entire `addon\ForeverAIRP` directory into the Forever client’s `Interface\AddOns` folder. Check that `Interface\AddOns\ForeverAIRP\ForeverAIRP.toc` exists and enable the addon on the character selection screen. The TOC declares interface `16001`. Use `/dump select(4, GetBuildInfo())` to check your client.
2. Run `dist\ForeverAIRP.exe`. The built executable can be copied to another Windows computer. To run from source, install Python 3.11 or later with Tk and run the following in PowerShell from the project root.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m foreverairp
```

Subsequent launches can use `.\.venv\Scripts\foreverairp.exe`. When updating, replace the whole addon folder and restart the game client and the assistant together.

### Build the executable

Run `.\build-exe.ps1` from the repository root with 64-bit Python 3.11+ and Tk installed. The script creates `build\venv`, downloads dependencies and writes `dist\ForeverAIRP.exe` with its icon, interface translations, notification sounds and voice libraries. Download the speech model later on the **Languages and input** tab or choose a local model. To supply an icon, run `.\build-exe.ps1 -IconPath '.\my-icon.png'` with a square PNG of at least 256 × 256 pixels or an ICO. The default icon is a gold quill on a teal chat bubble.

On the build computer, enable **tcl/tk and IDLE** in the Windows Python installer. Before replacing the EXE in `dist`, the script opens the packaged interface in a temporary profile and checks that Tcl/Tk loaded from the bundle. You can copy that EXE to a Windows computer without Python.

## Connection and languages

The addon follows the WoW client's text language. The assistant follows the Windows display language by default. To override it, open **Languages and input → Interface language (after restart)**, choose a language, save settings and restart the assistant. Both interfaces support English, Russian, German, French and Spanish, with English as the fallback.

- **Compatible HTTP server.** Enter the base URL, such as `http://127.0.0.1:1234/v1`, and the server key if required. List the models or enter an ID. The assistant uses `GET /models` and `POST /chat/completions`. A local multilingual model that can return JSON lets translation, memory, recognition and read-aloud run on your PC. A remote provider receives the selected text and its context.
- **ChatGPT plan.** Sign in using the system browser and allow plan usage. Select a model from the account catalogue. **Add account** registers another account. Switching accounts refreshes the model list. The assistant uses public OAuth and the Responses API. [Sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Account models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- **Proxy.** Model requests, browser sign-in exchanges and Whisper downloads follow **Windows Settings → Network & Internet → Proxy**, including manual exceptions, PAC, WPAD and download redirects. Loopback hosts connect directly. For a terminal override, set `$env:FOREVERAIRP_PROXY_MODE = 'environment'` before starting the assistant. It then uses `HTTP_PROXY`, `HTTPS_PROXY` and `NO_PROXY`, falling back to Windows routing for protocols with no override. [Windows proxy selection](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpopen)

Set the source language (`auto` enables detection), the language for incoming translations and explanations, and the language for outgoing messages. These are independent of the interface. Automatic RP styling applies to voice, drafts in the assistant and journal actions. The main addon window lets you choose plain or RP style per message. Enable Windows read-aloud if desired and click **Save settings**. Settings live in `%LOCALAPPDATA%\ForeverAIRP\settings.json`. Server keys are bound to their base URL. Windows DPAPI protects keys and ChatGPT registrations in separate files.

## Translate a chat line and reply

1. Start the configured assistant. In game, left-click the minimap icon to open the translation window or right-click for settings. Drag the icon along the minimap rim to save its position for your character.
2. Click the **pencil** at the end of a chat line. The active session shows the author, channel and source message.
3. Choose an action from the table. The addon selects the metadata in **Request**. Choosing another action rewrites it. Press **Ctrl+C**. A short sound confirms receipt.
4. After the rising ready sound, press **Ctrl+V** in **Request** or **Message translation**. Read the translation and, when requested, the reply and its translation. [Clipboard interaction in WoW](https://us.forums.blizzard.com/en/wow/t/copying-text-from-message-frame/69118)
5. Review the reply. Editing clears its previous translation. To check a new wording, choose **Translate reply** and repeat the copy/paste exchange. **Insert into chat** fills the chat input. Check the channel and press **Enter** yourself. Long replies are inserted in chunks of up to 255 bytes. Click again after sending each part. Use **Ctrl+A**, **Ctrl+C** to copy any of the five fields.

| Action | Result |
| --- | --- |
| Translate | The selected message in your incoming translation language |
| Compose reply | Translation, conversational reply and a translation of the reply |
| Compose RP reply | Translation, in-character reply and its translation. The character profile or general RP instruction supplies the style |
| Translate reply | A new translation of the current reply after an edit, or for an older result without a reply translation |

`/fairp` opens the window. `/fairp settings` opens settings. `/fairp import` focuses a result input, opening the exchange window when no message is selected. `/fairp export` prepares a translation of the selected line or the latest line on first use.

### Write your own message

Choose **My message** in any session, write in **Your text** and choose **Translate** or **Translate RP**. Both use the outgoing message language. The RP button explicitly applies the character’s style or general RP instruction. Copy the request, wait for the sound, paste the result into **Request**, then edit **Translation for chat** if needed. **Insert into chat** prepares the message for manual sending. Finish any text already in the chat input first. Use **Write another** to start a new message or **Chat message** to return to the selected speaker. Each tab remembers its mode and draft.

### Sessions and history

Opening the window starts **Session 1**. The pencil selects a line in the active session and switches it to **Chat message** mode. The expanded window has a fixed size in every mode. Scroll long text inside its field. The title-bar **−** collapses the window and **+** expands it.

A gold underline marks the active tab. The **+** beside the tabs starts another conversation. **Delete session** asks you to confirm its number and removes its history and draft. A neighbour becomes active, or a fresh session opens if you deleted the last one. Closing the window and reopening it starts a new session. Older tabs remain available until deletion or a UI reload.

**History** shows speakers, their original messages and replies. It initially records the AI's proposal. Successfully inserting a reply into chat updates the history with the text at insertion time. **Include history** adds earlier complete turns from that tab to the request. Changing it updates the prepared packet. When the 49,152-character limit is reached, the latest whole turns are included and the window shows how many fit. The full history is still visible in game. Right-click the minimap icon to set the default for new sessions. It starts off.

### Clipboard transactions

In the assistant, **Ready for game** lists each transaction with its time, status, operation, author and text. The four labelled, coloured icons show its path.

| Stage | What happened |
| --- | --- |
| Waiting | The assistant is watching for a marked request |
| Loading | It picked up the clipboard packet and is reading its metadata |
| Translating | The model is processing this request |
| Delivered | The result was written to the clipboard and is ready to paste in game |

The list also identifies queued requests, voice input, a busy or changed clipboard, and failures. Double-click a row or select it and press **Enter** for timestamped events, the message, its result and the exact request and result packets. Copy either available packet from the detail window. Copying a request lets you retry it. A cached result can be delivered again without a new translation.

The assistant reads the body of packets marked `FARP2;Q,`. Before writing `FARP2;R,`, it checks both the sequence number and the original packet under the same Windows clipboard lock. If you have copied something else, **Clipboard changed** leaves the result available for manual copying. Double-click its row and choose **Copy result packet**. Paste into the addon with **Ctrl+V**. [Clipboard locking](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-openclipboard) · [Sequence numbers](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getclipboardsequencenumber)

Recopy the same request to retrieve a saved result, even after restarting the assistant. The addon matches the request ID, operation and original message and routes late results to their original tab. Repeated delivery preserves one result. Pencils refer to the latest 120 chat lines. Matching covers the latest 512 requests until the game UI reloads.

### Journal and character memory

`/fairp journal` offers **Explain**, three **Reply options**, **My message** and **Voice**. Write a draft such as `*Packs a pipe with tobacco.*` and choose **My message**. Choose **Without context** for a standalone message. Paste the result with **Paste result** and **Accept**. `/fairp history` opens translations with a channel filter. `/fairp draft` opens editable reply chunks. Each respects the 255-byte limit after escaping `|`.

On **Character memory**, select a character after their first successful request, or enter their exact full name in advance. Forever uses the full name and region when available, for example `Runa Windleaf (EU)`. Realm-based clients use `Runa-Forever`. Save a background, speaking style, lore and glossary. The personal style takes precedence over the general RP instruction. Profiles, selected messages and results are stored in `%LOCALAPPDATA%\ForeverAIRP\context.sqlite3`. The active session checkbox controls history sent by the main window. Legacy requests and journal actions may include up to eight earlier messages from the same speaker and channel.

### Game log and manual packets

Enable `/chatlog` in game. On **Languages and input**, select the client’s `Logs\WoWChatLog.txt` and start reading new lines. Reading starts at the end of an existing file. Bracketed channels and common speech/whisper forms in the five supported languages are recognized. Select lines with Ctrl or Shift and choose **Translate**. Copy your selected results and use `/fairp legacyimport` in game.

For manual `FARP1` exchange, `/fairp legacy` selects up to eight pending messages. Import the packet in the assistant, translate, copy the results and use `/fairp legacyimport`. Log lines and addon messages have different IDs. Choose one intake method per message.

### Local voice input

Download **Whisper small (486 MB)** on **Languages and input** or browse to a local CTranslate2 model. Downloads show progress, verify files and save the model under `%LOCALAPPDATA%\ForeverAIRP\models`. You can keep using chat, cancel a download, or resume using previously verified files. A source installation needs `.\.venv\Scripts\python.exe -m pip install -e ".[voice]"`. [Speech model](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

Select **Voice** in `/fairp journal` and copy the request. When the microphone is ready, hold **F8** while speaking and release it to recognize up to 60 seconds from the default Windows microphone. Audio is processed locally. The text provider receives the transcript and context. Paste the result after the sound. Turning the microphone off cancels a waiting voice request and releases the queue. Outside a voice request, recognition fills the assistant's draft editor. Translate it or keep the original and copy it for `/fairp legacyimport`. The hotkey works while the game is focused. Restart the microphone after changing the key or model.

## Development checks

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build\venv\Scripts\python.exe -m unittest discover -s tests -p test_build.py -v
```

Tests run the shipped Lua in Lua 5.1 with a simulated game API, Tk, a test clipboard and a local HTTP server. Voice tests use short PCM samples and device/model stand-ins. Build tests start the EXE and inspect its embedded resources and libraries.

For a live check, translate a player line and an NPC line, switch reply style before copying, edit and retranslate a reply, and verify insertion and session history. Open a second session, collapse and restore the window, move the minimap icon and check its position after `/reload`. During another request, copy unrelated text and recover the result from its transaction. Verify recording with the microphone hotkey. List the models for your server or signed-in account and translate a selected line.
