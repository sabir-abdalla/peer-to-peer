(function () {
  "use strict";

  function showTabFromFragment() {
    var hash = window.location.hash;
    if (!hash || hash.length < 2) {
      return;
    }
    var triggers = document.querySelectorAll('[data-bs-toggle="tab"]');
    for (var i = 0; i < triggers.length; i += 1) {
      var target =
        triggers[i].getAttribute("href") || triggers[i].getAttribute("data-bs-target");
      if (target === hash) {
        if (window.bootstrap && window.bootstrap.Tab) {
          window.bootstrap.Tab.getOrCreateInstance(triggers[i]).show();
        } else {
          triggers[i].click();
        }
        return;
      }
    }
  }

  document.addEventListener("DOMContentLoaded", showTabFromFragment);

  // a same-page link can change only the fragment
  window.addEventListener("hashchange", showTabFromFragment);
}());
