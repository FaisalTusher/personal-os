// Tells a page what the User-Agent line says as well: this is a PC that runs .exe programs.
// (The same words go to the web site in the request, see rules.json.) Runs in the page itself, before the
// page's own programs, so that a download page that asks the browser what it is gets this answer.
(function () {
  "use strict";
  var NAME = "Windows";
  function define(object, name, value) {
    try {
      Object.defineProperty(object, name, { get: function () { return value; }, configurable: true, enumerable: true });
    } catch (error) { /* a page that closed it cannot be changed; leave it */ }
  }
  define(Navigator.prototype, "platform", "Win32");
  var data = navigator.userAgentData;
  if (!data) { return; }
  var proto = Object.getPrototypeOf(data);
  define(proto, "platform", NAME);
  var high = proto.getHighEntropyValues;
  if (typeof high === "function") {
    proto.getHighEntropyValues = function (hints) {
      return high.call(this, hints).then(function (values) {
        if ("platform" in values) { values.platform = NAME; }
        if ("platformVersion" in values) { values.platformVersion = "10.0.0"; }
        if ("architecture" in values) { values.architecture = "x86"; }
        if ("bitness" in values) { values.bitness = "64"; }
        return values;
      });
    };
  }
  var plain = proto.toJSON;
  if (typeof plain === "function") {
    proto.toJSON = function () {
      var value = plain.call(this);
      value.platform = NAME;
      return value;
    };
  }
})();
