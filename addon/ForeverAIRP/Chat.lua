local _, A = ...
local prefix = "addon:ForeverAIRP:"
local pen = "|h|TInterface\\AddOns\\ForeverAIRP\\Media\\Pencil:14:14|t|h"

local function decorate(frame, event, text, ...)
    local row = A.captureForFrame(frame, event, text, ...)
    if not row then return false end
    return false, text .. " |H" .. prefix .. row.id .. pen, ...
end

local function clicked(link, _, button)
    if button ~= "LeftButton" or not A.codec.readable(link) or link:sub(1, #prefix) ~= prefix then return end
    local id = link:sub(#prefix + 1)
    for _, row in ipairs(A.journal) do
        if row.id == id then A.selectLine(row); return end
    end
    A.expiredLine()
end

if EventRegistry and EventRegistry.RegisterCallback then
    EventRegistry:RegisterCallback("SetItemRef", function(_, ...) clicked(...) end, A)
elseif hooksecurefunc and SetItemRef then
    hooksecurefunc("SetItemRef", clicked)
end

local events = CreateFrame("Frame")
local addFilter = ChatFrameUtil and ChatFrameUtil.AddMessageEventFilter or ChatFrame_AddMessageEventFilter
for event in pairs(A.events) do
    if not C_EventUtils or not C_EventUtils.IsEventValid or C_EventUtils.IsEventValid(event) then
        local registered = pcall(events.RegisterEvent, events, event)
        if registered and addFilter then addFilter(event, decorate) end
    end
end
events:SetScript("OnEvent", function(_, event, ...)
    if A.capture(event, ...) then A.refreshJournal() end
end)
