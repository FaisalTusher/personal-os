// Tells web sites, in each request, that this is a PC that runs .exe programs (the "client hint" that names the
// platform). The same is told to the page itself by platform.js, and in the User-Agent line by the start-up file
// /etc/chromium.d/personal-os-windows.
//
// The rule is a "session rule": the browser keeps it in memory and builds it again at each start. A rule that was
// written in a file of this add-on would have to be indexed by the browser, and the browser writes that index into
// the add-on's own folder - which belongs to the administrator, so that the person who uses the browser cannot write
// there, and the add-on would not load at all.
"use strict";

var RULE = {
  id: 1,
  priority: 1,
  action: {
    type: "modifyHeaders",
    requestHeaders: [
      { header: "sec-ch-ua-platform", operation: "set", value: "\"Windows\"" }
    ]
  },
  condition: {
    urlFilter: "*",
    resourceTypes: ["main_frame", "sub_frame", "xmlhttprequest", "script", "image", "stylesheet", "font", "media", "ping", "other"]
  }
};

function put() {
  chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [RULE.id], addRules: [RULE] }, function () {
    // Nothing to do when it fails: the User-Agent line and the page's own answers still say it.
    void chrome.runtime.lastError;
  });
}

put();
chrome.runtime.onStartup.addListener(put);
chrome.runtime.onInstalled.addListener(put);
