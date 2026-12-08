-- Small FrameXML stand-in. The test runner loads the actual addon in TOC order.
local frames = {}
UISpecialFrames, SlashCmdList = {}, {}
ChatFontNormal, UIParent, DEFAULT_CHAT_FRAME = {}, {}, {}
SECRET = {}
function issecretvalue(value) return rawequal(value, SECRET) or value == "protected-value" end
function GetServerTime() return 1700000000 end
function GetTime() return 15.125 end
function UnitName() return "Руна" end
function GetRealmName() return "Forever" end
C_EventUtils = {IsEventValid = function(event) return event ~= "CHAT_MSG_INSTANCE_CHAT_LEADER" end}

local widget = {}
for _, method in ipairs({"SetSize", "SetPoint", "SetBackdrop", "SetClampedToScreen", "SetMovable",
    "EnableMouse", "RegisterForDrag", "StartMoving", "StopMovingOrSizing", "SetAutoFocus",
    "SetFontObject", "SetFrameStrata", "SetMaxLetters", "SetJustifyH", "SetFading",
    "SetMaxLines", "EnableMouseWheel", "SetMultiLine"}) do
    widget[method] = function() end
end
function CreateFrame(kind, name, parent, template)
    local f = setmetatable({kind=kind, children={}, hooks={}, events={}, text="", messages={}, shown=true},
                           {__index=widget})
    frames[#frames + 1] = f
    if name then _G[name] = f end
    if parent and parent.children then table.insert(parent.children, f) end
    return f
end
function widget:CreateFontString() return CreateFrame("FontString", nil, self) end
function widget:SetScript(event, handler) self.hooks[event] = handler end
function widget:GetScript(event) return self.hooks[event] end
function widget:RegisterEvent(event)
    assert(C_EventUtils.IsEventValid(event))
    self.events[event] = true
end
function widget:fire(event, ...) if self.hooks[event] then self.hooks[event](self, ...) end end
function widget:SetText(text) self.text = text; self:fire("OnTextChanged", false) end
function widget:GetText() return self.text end
function widget:edit(text) self.text = text; self:fire("OnTextChanged", true) end
function widget:Show() self.shown = true end
function widget:Hide() self.shown = false end
function widget:IsShown() return self.shown end
function widget:SetFocus() self.focus = true end
function widget:ClearFocus() self.focus = false end
function widget:HighlightText() self.highlight = true end
function widget:SetCursorPosition(i) self.cursor = i end
function widget:Insert(text) self.text = self.text .. text end
function widget:AddMessage(text) table.insert(self.messages, text) end
function widget:Clear() self.messages = {} end
function widget:ScrollUp() self.direction = "up" end
function widget:ScrollDown() self.direction = "down" end
function dispatch(event, ...)
    for _, f in ipairs(frames) do
        if f.events[event] then f:fire("OnEvent", event, ...) end
    end
end
function child(parent, kind, text)
    for _, f in ipairs(parent.children) do
        if f.kind == kind and (not text or f.text == text) then return f end
    end
    error("Widget not found: " .. kind .. " " .. tostring(text))
end

ChatFrameUtil = {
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
