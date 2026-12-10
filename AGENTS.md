# Developing ForeverAIRP

ForeverAIRP consists of an addon for World of Warcraft Forever and a Windows companion. The addon owns game events, windows and chat input. The assistant owns model connections, language settings, the microphone and the system-wide recording hotkey.

## Component boundaries

- Run `addon/ForeverAIRP` on Lua 5.1 in the Forever client. Before changing the TOC interface version, check the fourth return value of `GetBuildInfo()` on the target client. Check that event values are accessible before handling them.
- Use Python 3.11+ and Tk in `foreverairp`. Update widgets on the Tk thread. Run networking and speech recognition in the background. Dispatch recording events promptly from the system hotkey handler.
- Keep publication under the player's control. Insertion fills the chat input. The player reviews the draft, chooses a channel and presses Enter.
- Use the chat log and versioned text packets in the exchange field for in-session transfer. Change both implementations together when the format changes. Preserve UTF-8 boundaries, message IDs, ordering and repeat delivery.
- Use marked FARP2 requests and results for the main exchange. Match the request, operation and original message on import. Check and replace a still-current request under the same Windows clipboard lock. Manual FARP1 mode accepts older packets and log imports.
- Send message text to the model as user data. Set the source language, target language and user-supplied RP instruction separately. Bound timeouts and report actionable errors in the GUI.
- Support two independent connection methods. Use the configured URL and key for a compatible HTTP server. Use public OAuth and the selected account's model list for ChatGPT plan usage. Store credentials separately from game settings.
- Load voice dependencies when voice is enabled. Process audio locally. Use short PCM samples and substitute devices and models in tests.
- Localize interface text in the addon and assistant. Preserve packet markers, operation IDs, player text and names across languages. Record transaction delivery after a successful clipboard write.

## Verification

Maintain at least five independent behavioural tests for each of the four core addon features and ten core assistant features. Apply the same minimum to every new user-facing feature. Cover ordinary use, input boundaries, failures and repeat actions where applicable. Test changes across component boundaries end to end using the actual addon Lua files.

| Feature | Test suites in `tests` |
| --- | --- |
| Addon — chat capture and export | `test_addon.CaptureTests` |
| Addon — translation and draft import | `test_addon.ImportTests` |
| Addon — translation window and channel filter | `test_addon.TranslationWindowTests` |
| Addon — draft window and chat insertion | `test_addon.DraftWindowTests` |
| Assistant — chat intake | `test_intake.IntakeTests` |
| Assistant — server, ChatGPT sign-in, identity verification and plan model selection | `test_providers.ProviderTests`, `test_plan.PlanTests`, `test_plan.IdentityVerificationTests`, `test_integration.ExchangeTests` |
| Assistant — local speech recognition | `test_voice.RecognitionTests` |
| Assistant — speech model download | `test_asr_model.ModelDownloadTests`, `test_asr_model.DownloadGuiTests` |
| Assistant — push-to-talk recording | `test_voice.PushToTalkTests` |
| Assistant — roleplay styling | `test_service.RoleplayTests` |
| Assistant — languages and detection | `test_service.LanguageTests` |
| Assistant — graphical controls | `test_gui.GuiTests` |
| Assistant — Windows integration | `test_windows.WindowsTests` |
| Assistant — Windows system proxy | `test_proxy.SystemProxyTests` |
| Addon — journal selection and actions | `test_exchange.JournalTests` |
| Addon — minimap icon, window visibility and position | `test_panel.PanelSettingsTests` |
| Addon — inline pencil and chat link selection | `test_panel.ChatLinkTests` |
| Addon — compact translation window and result import | `test_panel.CompactTranslationTests` |
| Addon — session tabs and collapsing the window | `test_sessions.SessionWindowTests`, `test_sessions.CollapseTests` |
| Addon — moving the minimap icon and using the chat pencil | `test_sessions.MinimapDragTests`, `test_panel.ChatLinkTests` |
| Addon — session history and inserting an edited reply | `test_sessions.ConversationHistoryTests`, `test_sessions.ReplyInsertionTests` |
| FARP2 — active session history | `test_sessions.SessionPacketTests`, `test_integration.ExchangeTests` |
| Assistant — request received and result ready sounds | `test_request_gui.NotificationTests` |
| Addon — matching results and selecting a draft | `test_exchange.CorrelationTests` |
| FARP2 — markers and field boundaries | `test_exchange.PacketTests` |
| Assistant — clipboard monitoring, queuing and notification | `test_clipboard.ClipboardTests`, `test_clipboard.WindowsClipboardTests`, `test_request_gui.RequestGuiTests` |
| Assistant — profiles, conversation memory and redelivery | `test_context.ContextTests` |
| Assistant — term explanations | `test_pipelines.ExplanationTests` |
| Assistant — suggested replies | `test_pipelines.ReplyOptionsTests` |
| Assistant — translation with a conversational or in-character reply | `test_pipelines.TranslatedReplyTests` |
| Reply translation and reviewing manual edits | `test_pipelines.ReplyTranslationTests`, `test_sessions.ReplyReviewTests`, `test_integration.ExchangeTests` |
| Addon — empty sessions, navigation and window readability | `test_sessions.PanelErgonomicsTests` |
| Addon — composing, translating and inserting an original message | `test_composition.CompositionTests`, `test_integration.ExchangeTests` |
| Original messages — plain and explicit RP translations | `test_composition.CompositionTests`, `test_pipelines.CompositionStyleTests`, `test_integration.ExchangeTests` |
| Addon — mode selection, session deletion and fixed window size | `test_sessions.ModeSelectionTests`, `test_sessions.SessionDeletionTests`, `test_sessions.FixedPanelSizeTests` |
| Assistant — text and voice responses to a request | `test_pipelines.OutgoingPipelineTests`, `test_request_gui.VoiceRequestTests` |
| Assistant — local translation read-aloud | `test_request_gui.SpeechTests` |
| Windows executable — standalone Tk startup, icon, sounds and voice libraries | `test_build.BuildScriptTests`, `test_build.StandaloneStartupTests`, `test_build.ExecutableTests` |
| README language navigation | `test_localization.ManualTests` |
| Addon interface languages | `test_localization.AddonLocaleTests`, `test_integration.ExchangeTests` |
| Assistant interface languages | `test_localization.DesktopLocaleTests`, `test_build.ExecutableTests` |
| Assistant transaction list, details and clipboard progress | `test_transactions.TransactionTests`, `test_request_gui.RequestGuiTests`, `test_integration.ExchangeTests` |

Set up and run the test suite from the repository root on Windows.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

For a client check, follow the README from a chat event through manual submission of a reviewed draft. Report separately which checks used a real game client, a microphone and an authenticated provider.
