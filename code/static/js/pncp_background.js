/* The strip above the list: while the page is open, it asks PNCP for the prices still pending, in
   rounds, one request at a time. The list never changes by itself: the button opens the same
   address again, which is a normal load of the screen.

   It stops when the page is left, pauses in a hidden tab, and never takes the number back. Without
   JavaScript the strip stays hidden and the notice of the screen stays in place. */
(function () {
    "use strict";

    var strip = document.querySelector("[data-pncp-background]");
    if (!strip) {
        return;
    }

    var START_URL = strip.getAttribute("data-start-url");
    var PAUSE_MS = 250;
    var FILTERS = ["place", "unit", "price_min", "price_max", "qty_min", "qty_max", "awarded_only"];
    var text = strip.querySelector("[data-pncp-text]");
    var note = strip.querySelector("[data-pncp-note]");
    var show = strip.querySelector("[data-pncp-show]");
    var retry = strip.querySelector("[data-pncp-retry]");
    var bar = strip.querySelector("[data-pncp-bar]");
    var tokenField = strip.querySelector("input[name=csrfmiddlewaretoken]");
    var token = tokenField ? tokenField.value : "";

    var params = new URLSearchParams(window.location.search);
    params.delete("shown");
    var filtered = FILTERS.some(function (name) {
        return (params.get(name) || "") !== "";
    });
    var search = params.toString();

    var busy = false;
    var stopped = false;
    var shownConsulted = 0;
    var shownTotal = 0;
    var controller = null;
    // Each opening of the list gets its own key from the server: another tab on the same address
    // has another session, and this one is never overwritten by it.
    var sessionKey = "";

    function shownPrices() {
        return Array.from(document.querySelectorAll('tr[id^="candidate-"]'))
            .map(function (row) {
                return row.id.slice("candidate-".length);
            })
            .filter(function (id) {
                return /^\d+$/.test(id);
            })
            .join(",");
    }

    function openUrl() {
        return START_URL + "?" + (search ? search + "&" : "") + "shown=" + shownPrices();
    }

    // "open" is the GET that starts a session; the other actions are POSTs that name the session.
    function send(action) {
        controller = new AbortController();
        var isOpen = action === "open";
        var body = new URLSearchParams({
            action: action,
            key: sessionKey,
            csrfmiddlewaretoken: token,
        });
        return fetch(isOpen ? openUrl() : START_URL, {
            method: isOpen ? "GET" : "POST",
            body: isOpen ? undefined : body,
            credentials: "same-origin",
            headers: isOpen ? {} : { "X-CSRFToken": token },
            signal: controller.signal,
        }).then(function (response) {
            if (response.status === 409) {
                return { expired: true };
            }
            if (!response.ok) {
                throw new Error("status " + response.status);
            }
            return response.json();
        });
    }

    function plural(count, one, many) {
        return count === 1 ? one : many.replace("{n}", String(count));
    }

    function paint(state) {
        // The number shown never goes back, even if a session was opened again.
        shownConsulted = Math.max(shownConsulted, state.consulted || 0);
        shownTotal = Math.max(shownTotal, state.total || 0);
        var arrived = state.arrivedOnPage || 0;
        var failed = state.failed || 0;

        if (shownTotal === 0 || (state.done && failed === 0 && arrived === 0)) {
            strip.hidden = true;
            return;
        }
        strip.hidden = false;

        if (!state.done) {
            text.textContent =
                "Consultando preços no PNCP: " + shownConsulted + " de " + shownTotal;
            note.textContent = "Você já pode escolher os que apareceram.";
            bar.style.width = Math.round((shownConsulted / shownTotal) * 100) + "%";
        } else if (failed > 0) {
            text.textContent = plural(
                failed,
                "O PNCP não respondeu 1 preço.",
                "O PNCP não respondeu {n} preços."
            );
            note.textContent = filtered
                ? plural(
                      failed,
                      "Ele fica fora desta lista até a consulta dar certo.",
                      "Eles ficam fora desta lista até a consulta dar certo."
                  )
                : plural(
                      failed,
                      "Ele aparece com o preço estimado.",
                      "Eles aparecem com o preço estimado."
                  );
            bar.style.width = Math.round((shownConsulted / shownTotal) * 100) + "%";
        } else {
            text.textContent = "Todos os preços foram consultados.";
            note.textContent = "";
            bar.style.width = "100%";
        }

        retry.hidden = !(state.done && failed > 0);
        show.hidden = arrived === 0;
        if (arrived > 0) {
            show.textContent = plural(
                arrived,
                "Mostrar o que chegou",
                "Mostrar os {n} que chegaram"
            );
        }
    }

    function finish(state) {
        if (state.expired) {
            return false;
        }
        paint(state);
        return !state.done;
    }

    function next() {
        if (stopped || busy || document.hidden) {
            return;
        }
        busy = true;
        send("step")
            .then(function (state) {
                busy = false;
                if (state.expired) {
                    return open();
                }
                if (finish(state)) {
                    window.setTimeout(next, PAUSE_MS);
                }
            })
            .catch(function () {
                busy = false;
                if (!stopped) {
                    note.textContent = "A consulta parou. Atualize a página para continuar.";
                }
            });
    }

    function open() {
        busy = true;
        return send("open")
            .then(function (state) {
                busy = false;
                if (state.key) {
                    sessionKey = state.key;
                }
                if (!state.expired && finish(state)) {
                    window.setTimeout(next, PAUSE_MS);
                }
            })
            .catch(function () {
                busy = false;
                // No strip: the notice written for a page without JavaScript tells what is missing.
                document.querySelectorAll(".no-js-only").forEach(function (notice) {
                    notice.classList.remove("no-js-only");
                });
            });
    }

    // A normal load of the same address; waiting.js shows the wait, as for any other link.
    show.href = window.location.pathname + window.location.search;

    retry.addEventListener("click", function () {
        if (busy) {
            return;
        }
        busy = true;
        send("retry")
            .then(function (state) {
                busy = false;
                if (state.expired) {
                    return open();
                }
                if (finish(state)) {
                    next();
                }
            })
            .catch(function () {
                busy = false;
            });
    });

    document.addEventListener("visibilitychange", function () {
        if (!document.hidden) {
            next();
        }
    });

    window.addEventListener("pagehide", function () {
        stopped = true;
        if (controller) {
            controller.abort();
        }
    });

    // The back button can bring this page back as it was: the rounds go on from where they stopped.
    window.addEventListener("pageshow", function (event) {
        if (event.persisted) {
            stopped = false;
            busy = false;
            next();
        }
    });

    open();
})();
