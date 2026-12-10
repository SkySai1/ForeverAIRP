local addonName, A = ...
local L = A.L
local ui, panel = A.ui, ForeverAIRPTranslation
local settings = ui.window("ForeverAIRPSettings", L("ForeverAIRP · Settings"), 330, 114, 0, 0)
settings:SetFrameStrata("DIALOG")
local db

local function checkbox(name, label, y, click)
    local check = CreateFrame("CheckButton", name, settings, "UICheckButtonTemplate")
    check:SetSize(26, 26)
    check:SetPoint("TOPLEFT", 12, y)
    check:SetHitRectInsets(0, -274, 0, 0)
    ui.label(check, label, 31, -7)
    check:SetScript("OnClick", click)
    return check
end
local visible = checkbox("ForeverAIRPShowPanel", L("Show translation window"), -35, function(self)
    if self:GetChecked() then A.openTranslation() else A.hideTranslation() end
end)
local defaultHistory = checkbox("ForeverAIRPDefaultHistory", L("Include history in new sessions"), -68, function(self)
    db.shareHistory = not not self:GetChecked()
end)
function A.openSettings() settings:Show() end
function A.syncPanelVisibility()
    visible:SetChecked(panel:IsShown())
    if db then db.shown = panel:IsShown() end
end

local function placePanel(x, y)
    panel:ClearAllPoints()
    panel:SetPoint("TOPLEFT", UIParent, "TOPLEFT", x, y)
end
panel:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    local left, top = self:GetLeft(), self:GetTop()
    if db and left and top then
        db.x, db.y = left - UIParent:GetLeft(), top - UIParent:GetTop()
        placePanel(db.x, db.y)
    end
    self:SetUserPlaced(false)
end)

local function minimapButton()
    if not Minimap or ForeverAIRPMinimapButton then return end
    local b = CreateFrame("Button", "ForeverAIRPMinimapButton", Minimap)
    b:SetSize(32, 32)
    b:SetFrameLevel(Minimap:GetFrameLevel() + 8)
    local icon = b:CreateTexture(nil, "ARTWORK")
    icon:SetSize(20, 20)
    icon:SetPoint("TOPLEFT", 6, -5)
    icon:SetTexture("Interface\\Icons\\INV_Inscription_Tradeskill01")
    local ring = b:CreateTexture(nil, "OVERLAY")
    ring:SetSize(53, 53)
    ring:SetPoint("TOPLEFT")
    ring:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
    b:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")

    local angle = type(db.minimapAngle) == "number" and db.minimapAngle or math.pi * 0.75
    local function place()
        local x, y = math.cos(angle), math.sin(angle)
        if GetMinimapShape and GetMinimapShape() == "SQUARE" then
            local edge = math.max(math.abs(x), math.abs(y))
            x, y = x / edge, y / edge
        end
        b:ClearAllPoints()
        b:SetPoint("CENTER", Minimap, "CENTER", x * Minimap:GetWidth() / 2, y * Minimap:GetHeight() / 2)
    end
    local function followCursor()
        local cx, cy = Minimap:GetCenter()
        local scale, w, h = Minimap:GetEffectiveScale(), Minimap:GetWidth(), Minimap:GetHeight()
        if not cx or not cy or scale <= 0 or w <= 0 or h <= 0 then return end
        local x, y = GetCursorPosition()
        x, y = (x / scale - cx) / w, (y / scale - cy) / h
        if x == 0 and y == 0 then return end
        angle = math.atan2(y, x)
        place()
    end
    place()
    Minimap:HookScript("OnSizeChanged", place)
    b:RegisterForClicks("LeftButtonUp", "RightButtonUp")
    b:RegisterForDrag("LeftButton")
    local dragged = false
    b:SetScript("OnMouseDown", function() dragged = false end)
    b:SetScript("OnDragStart", function(self)
        dragged = true
        GameTooltip:Hide()
        self:SetScript("OnUpdate", followCursor)
        followCursor()
    end)
    b:SetScript("OnDragStop", function(self)
        followCursor()
        self:SetScript("OnUpdate", nil)
        db.minimapAngle = angle
    end)
    b:SetScript("OnClick", function(_, button)
        if dragged then dragged = false; return end
        if button == "RightButton" then
            if settings:IsShown() then settings:Hide() else A.openSettings() end
        else A.openTranslation() end
    end)
    b:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:SetText(L("ForeverAIRP\nLeft-click to translate\nRight-click for settings\nDrag around the minimap rim."))
        GameTooltip:Show()
    end)
    b:SetScript("OnLeave", function() GameTooltip:Hide() end)
end

local loader = CreateFrame("Frame")
loader:RegisterEvent("ADDON_LOADED")
loader:SetScript("OnEvent", function(self, event, name)
    if event == "ADDON_LOADED" then
        if name ~= addonName then return end
        self:UnregisterEvent(event)
        if type(ForeverAIRPDB) ~= "table" then ForeverAIRPDB = {} end
        db = ForeverAIRPDB
        if type(db.x) == "number" and type(db.y) == "number" then placePanel(db.x, db.y) end
        defaultHistory:SetChecked(db.shareHistory == true)
        if db.shown == true then A.openTranslation() end
        A.syncPanelVisibility()
        if not Minimap then self:RegisterEvent("PLAYER_LOGIN") end
    else self:UnregisterEvent(event) end
    minimapButton()
end)
