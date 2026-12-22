const MENU_ID = "check-selection";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: MENU_ID,
    title: "Fact-check “%s”",
    contexts: ["selection"],
  });
});

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID || !tab) return;
  // Chrome only lets the panel open during the click itself, so this must come before any await.
  chrome.sidePanel.open({ windowId: tab.windowId });
  chrome.storage.session.set({ selection: { text: info.selectionText, windowId: tab.windowId } });
});
