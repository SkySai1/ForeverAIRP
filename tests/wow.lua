-- Small FrameXML stand-in. The test runner loads the actual addon in TOC order.
function GetLocale() return "ruRU" end
local frames, filters, callbacks = {}, {}, {}
local focused
UISpecialFrames, SlashCmdList = {}, {}
StaticPopupDialogs = {}
function StaticPopup_Show(which, argument, _, data)
    local info = assert(StaticPopupDialogs[which])
    popup = {which = which, text = info.text:format(argument), data = data}
    return popup
end
function StaticPopup_Hide(which)
    if popup and popup.which == which then popup = nil end
end
function answerPopup(accept)
    local dialog = assert(popup)
    popup = nil
    if accept then StaticPopupDialogs[dialog.which].OnAccept(dialog, dialog.data) end
end
ChatFontNormal = {}
SECRET = {}
function issecretvalue(value) return rawequal(value, SECRET) or value == "protected-value" end
function GetServerTime() return 1700000000 end
function GetTime() return 15.125 end
function UnitName() return "Руна", "Ветролист" end
function RegionalUniqueNamesEnabled() return true end
function GetRealmName() return "" end
function GetCurrentRegionName() return "EU" end
C_EventUtils = {IsEventValid = function(event) return event ~= "CHAT_MSG_INSTANCE_CHAT_LEADER" end}

local widget = {}
for _, method in ipairs({"SetBackdrop", "SetClampedToScreen", "SetMovable", "SetBackdropBorderColor",
    "EnableMouse", "RegisterForDrag", "SetAutoFocus", "SetUserPlaced", "SetWordWrap",
    "SetFontObject", "SetFrameStrata", "SetMaxLetters", "SetJustifyH", "SetFading",
    "SetMaxLines", "EnableMouseWheel", "SetHighlightTexture", "SetOwner", "RegisterForClicks"}) do
    widget[method] = function() end
end
function CreateFrame(kind, name, parent, template)
    local f = setmetatable({kind=kind, parent=parent, children={}, hooks={}, events={}, text="", messages={},
                            shown=true, enabled=true},
                           {__index=widget})
    frames[#frames + 1] = f
    if name then _G[name] = f end
    if parent and parent.children then table.insert(parent.children, f) end
    return f
end
function widget:CreateFontString() return CreateFrame("FontString", nil, self) end
function widget:SetFontString(label) self.fontString = label end
function widget:SetTextColor(...) self.textColor = {...} end
function widget:SetColorTexture(...) self.color = {...} end
function widget:SetBackdropColor(...) self.bgColor = {...} end
function widget:SetMultiLine(value) self.multiline = value end
function widget:SetAllPoints(target) self.allPoints = target or self.parent end
function widget:LockHighlight() self.locked = true end
function widget:UnlockHighlight() self.locked = false end
function widget:GetParent() return self.parent end
function widget:CreateTexture() return CreateFrame("Texture", nil, self) end
function widget:SetTexture(path) self.texture = path end
function widget:SetFrameLevel(level) self.level = level end
function widget:GetFrameLevel() return self.level or 1 end
function widget:SetPoint(...) self.point = {...} end
function widget:SetHitRectInsets(...) self.hitInsets = {...} end
function widget:ClearAllPoints() self.point = nil end
function widget:GetLeft() return self.left or 0 end
function widget:GetTop() return self.top or 0 end
function widget:StartMoving() self.moving = true end
function widget:StopMovingOrSizing() self.moving = false end
function widget:SetSize(w, h) self.width, self.height = w, h end
function widget:SetWidth(w) self.width = w end
function widget:SetHeight(h) self.height = h end
function widget:GetHeight() return self.height or 40 end
function widget:GetWidth() return self.width or 40 end
function widget:GetCenter() return self.cx, self.cy end
function widget:GetEffectiveScale() return self.scale or 1 end
function GetCursorPosition() return cursorX or 0, cursorY or 0 end
function widget:SetScrollChild(field) self.scrollChild = field end
function widget:SetVerticalScroll(offset) self.scroll = offset end
function widget:GetVerticalScroll() return self.scroll or 0 end
function widget:GetVerticalScrollRange() return self.scrollRange or 0 end
function widget:SetChecked(value) self.checked = value end
function widget:GetChecked() return self.checked end
function widget:Enable() self.enabled = true end
function widget:Disable() self.enabled = false end
function widget:SetScript(event, handler) self.hooks[event] = handler end
function widget:HookScript(event, handler)
    local old = self.hooks[event]
    self.hooks[event] = function(...) if old then old(...) end; handler(...) end
end
function widget:GetScript(event) return self.hooks[event] end
function widget:RegisterEvent(event)
    assert(C_EventUtils.IsEventValid(event))
    self.events[event] = true
end
function widget:UnregisterEvent(event) self.events[event] = nil end
function widget:fire(event, ...)
    if event == "OnClick" then
        if not self.enabled then return end
        if self.kind == "CheckButton" then self.checked = not self.checked end
    end
    if self.hooks[event] then self.hooks[event](self, ...) end
end
function widget:SetText(text)
    self.text, self.highlight = text, false
    if self.fontString then self.fontString:SetText(text) end
    self:fire("OnTextChanged", false)
end
function widget:GetText() return self.text end
function widget:edit(text) self.text, self.highlight = text, false; self:fire("OnTextChanged", true) end
function widget:Show() if not self.shown then self.shown = true; self:fire("OnShow") end end
function widget:Hide() if self.shown then self.shown = false; self:fire("OnHide") end end
function widget:IsShown() return self.shown end
function widget:IsVisible() return self.shown and (not self.parent or self.parent:IsVisible()) end
function widget:SetFocus()
    if self == focused then return end
    if focused then focused:ClearFocus() end
    focused, self.focus = self, true
    self:fire("OnEditFocusGained")
end
function widget:ClearFocus()
    self.focus = false
    if focused == self then focused = nil end
end
function widget:HighlightText() self.highlight = true end
function widget:SetCursorPosition(i) self.cursor = i end
function widget:Insert(text) self.text = self.text .. text end
function widget:AddMessage(text) table.insert(self.messages, text) end
function widget:Clear() self.messages = {} end
function widget:ScrollUp() self.direction = "up" end
function widget:ScrollDown() self.direction = "down" end
function dispatchEvent(event, ...)
    for _, f in ipairs(frames) do
        if f.events[event] then f:fire("OnEvent", event, ...) end
    end
end
UIParent = CreateFrame("Frame", "UIParent")
Minimap = CreateFrame("Frame", "Minimap", UIParent)
Minimap:SetSize(140, 140)
Minimap.cx, Minimap.cy = 100, 100
GameTooltip = CreateFrame("GameTooltip", "GameTooltip", UIParent)
DEFAULT_CHAT_FRAME = CreateFrame("ScrollingMessageFrame", "ChatFrame1", UIParent)
CreateFrame("ScrollingMessageFrame", "ChatFrame2", UIParent)
function filterChat(frame, event, ...)
    if filters[event] then return filters[event](frame, event, ...) end
    return false, ...
end
function displayChat(frame, event, ...)
    local suppressed, text = filterChat(frame, event, ...)
    if not suppressed then frame:AddMessage(text or (...)) end
end
function dispatch(event, ...)
    if filters[event] then displayChat(ChatFrame1, event, ...) end
    dispatchEvent(event, ...)
end

EventRegistry = {
    RegisterCallback = function(_, event, handler, owner) callbacks[event] = {handler, owner} end,
}
function SetItemRef(link, text, button, frame)
    lastLink = link
    local cb = callbacks.SetItemRef
    if cb then cb[1](cb[2], link, text, button, frame) end
end
function hooksecurefunc(name, handler)
    local original = _G[name]
    _G[name] = function(...) original(...); handler(...) end
end
function clickMessage(frame, index)
    local text = frame.messages[index or #frame.messages]
    local link = assert(text:match("|H(addon:ForeverAIRP:[^|]+)|h"), "Missing pen link")
    SetItemRef(link, text, "LeftButton", frame)
end
local function findChild(parent, kind, text)
    for _, f in ipairs(parent.children) do
        if f.kind == kind and (not text or f.text == text) then return f end
    end
    for _, f in ipairs(parent.children) do
        local found = findChild(f, kind, text)
        if found then return found end
    end
end
function child(parent, kind, text)
    local found = findChild(parent, kind, text)
    if found then return found end
    error("Widget not found: " .. kind .. " " .. tostring(text))
end

ChatFrameUtil = {
    AddMessageEventFilter = function(event, filter)
        assert(C_EventUtils.IsEventValid(event) and not filters[event])
        filters[event] = filter
    end,
    GetActiveWindow = function() return activeChat end,
    OpenChat = function(text, frame)
        activeChat = CreateFrame("EditBox", nil, frame)
        activeChat:SetText(text)
        activeChat:SetFocus()
    end,
}
sent = 0
function SendChatMessage() sent = sent + 1; error("Unexpected chat publication") end
C_ChatInfo = {SendChatMessage = SendChatMessage}
