/*
 * Peer-to-Peer — small progressive enhancement.
 *
 * The application works without JavaScript: every form is a normal POST form,
 * the labels and placeholders are rendered by Django, and Bootstrap's own
 * bundle handles the dropdowns, dismissible alerts and tabs.  This file adds
 * one convenience only:
 *
 *   opening the tab named in the URL fragment, so the navigation bar's
 *   "payment requests" badge can link straight to
 *   /transactions/#pane-requests-received.
 *
 * The Content-Security-Policy only allows scripts from this origin, which is
 * why the code lives here rather than in a template.
 */
(function () {
  "use strict";

  /**
   * Activate the tab whose pane is named by the current URL fragment.
   *
   * The trigger is found by comparing its href/target with the fragment, never
   * by building a selector out of the fragment itself, so arbitrary text in
   * the URL cannot alter the document query.
   */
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

  // A same-page link can change only the fragment, so react to that too.
  window.addEventListener("hashchange", showTabFromFragment);
}());
