/* Waiting for an answer that takes a while: a running bar under the band, the list faded, and the
   message in place above the content. The one source of the messages is MESSAGES below; the markup
   only says which kind a form or a link starts, with data-waiting.

   It never gets stuck: it stops on the back button (a page restored from the cache), on Escape, when
   the wait is longer than GIVE_UP_MS, and on any answer. Clicks that open another tab or a file, and
   the ones with a modifier key, change nothing on this page, so they start no wait. The button of a
   form is not disabled while it sends: a disabled button would lose its name and value. */
(function () {
    "use strict";

    var SHOW_AFTER_MS = 250;
    var LONG_AFTER_MS = 8000;
    var GIVE_UP_MS = 60000;
    var MESSAGES = {
        search: {
            button: "Buscando…",
            title: "Buscando preços parecidos",
            note: "Os preços são conferidos no PNCP. Costuma levar alguns segundos.",
            longTitle: "Ainda buscando",
            longNote: "O PNCP está demorando mais que o normal. O sistema continua trabalhando."
        },
        item: {
            button: "Abrindo…",
            title: "Abrindo o item",
            note: "A lista de preços do item aparece em instantes.",
            longTitle: "Ainda abrindo o item",
            longNote: "A busca de preços deste item está demorando. O sistema continua trabalhando."
        },
        "import-read": {
            button: "Lendo a planilha…",
            title: "Lendo a planilha",
            note: "Os itens são conferidos antes de serem gravados.",
            longTitle: "Ainda lendo a planilha",
            longNote: "Planilhas grandes levam mais tempo. Nada foi gravado ainda."
        },
        import: {
            button: "Importando…",
            title: "Importando os itens",
            note: "Os itens são gravados no processo.",
            longTitle: "Ainda importando",
            longNote: "Muitos itens levam mais tempo. Não feche a página."
        },
        consolidate: {
            button: "Juntando…",
            title: "Juntando os itens iguais",
            note: "Os itens iguais viram um só.",
            longTitle: "Ainda juntando",
            longNote: "Processos com muitos itens levam mais tempo."
        },
        survey: {
            button: "Salvando…",
            title: "Salvando a pesquisa",
            note: "Os dados da pesquisa de preços são gravados.",
            longTitle: "Ainda salvando",
            longNote: "O sistema continua gravando a pesquisa."
        },
        issue: {
            button: "Gerando o mapa…",
            title: "Gerando o mapa de cotação",
            note: "O PDF e a planilha do tribunal são feitos no servidor.",
            longTitle: "Ainda gerando o mapa",
            longNote: "Com muitos preços a geração leva mais tempo. O sistema continua trabalhando."
        },
        decision: {
            button: "Gravando…"
        }
    };
    var GAVE_UP = "A ação não terminou. Tente de novo.";
    // What writes may still be running in the server: sending it again could do it twice.
    var GAVE_UP_WRITING =
        "A ação está demorando mais que o normal. Atualize a página para ver se terminou antes de tentar de novo.";

    var current = null;

    function message(kind) {
        return MESSAGES[kind];
    }

    function header() {
        return document.querySelector(".site-header");
    }

    function main() {
        return document.querySelector("main");
    }

    function clearTimers(wait) {
        window.clearTimeout(wait.showTimer);
        window.clearTimeout(wait.longTimer);
        window.clearTimeout(wait.giveUpTimer);
    }

    function paint(wait, long) {
        var words = message(wait.kind);
        if (!wait.panel) {
            return;
        }
        wait.panel.querySelector("b").textContent = long ? words.longTitle : words.title;
        wait.panel.querySelector("small").textContent = long ? words.longNote : words.note;
    }

    function showPanel(wait) {
        var words = message(wait.kind);
        var content = main();
        if (!content) {
            return;
        }
        var panel = document.createElement("div");
        panel.className = "waiting-message";
        panel.setAttribute("role", "status");
        panel.innerHTML =
            '<span class="waiting-spin" aria-hidden="true"></span><div><b></b><small></small></div>';
        content.insertBefore(panel, content.firstChild);
        content.classList.add("is-waiting");
        wait.panel = panel;
        wait.content = content;

        var band = header();
        if (band) {
            var bar = document.createElement("div");
            bar.className = "waiting-bar";
            bar.setAttribute("aria-hidden", "true");
            bar.innerHTML = "<i></i>";
            band.appendChild(bar);
            band.classList.add("is-waiting");
            wait.bar = bar;
            wait.band = band;
        }

        if (wait.control && wait.control.tagName === "BUTTON" && !wait.controlText) {
            wait.controlText = wait.control.textContent;
            wait.control.textContent = words.button;
        }
        if (wait.control && wait.control.tagName === "A" && !wait.controlText) {
            wait.controlText = wait.control.textContent;
            wait.control.textContent = words.button;
        }
        paint(wait, false);
    }

    function restoreControl(wait) {
        if (wait.control && wait.controlText !== undefined) {
            wait.control.textContent = wait.controlText;
        }
        if (wait.form) {
            delete wait.form.dataset.waitingBusy;
        }
    }

    function stop(gaveUp) {
        var wait = current;
        if (!wait) {
            return;
        }
        current = null;
        clearTimers(wait);
        restoreControl(wait);
        if (wait.panel) {
            wait.panel.remove();
        }
        if (wait.bar) {
            wait.bar.remove();
        }
        if (wait.band) {
            wait.band.classList.remove("is-waiting");
        }
        if (wait.content) {
            wait.content.classList.remove("is-waiting");
        }
        if (gaveUp) {
            var content = main();
            if (content) {
                var notice = document.createElement("p");
                notice.className = "notice notice-error waiting-gave-up";
                notice.setAttribute("role", "alert");
                notice.innerHTML = "<small></small>";
                notice.querySelector("small").textContent =
                    wait.form && wait.form.method !== "get" ? GAVE_UP_WRITING : GAVE_UP;
                content.insertBefore(notice, content.firstChild);
            }
        }
    }

    function begin(control, form, kind) {
        if (!message(kind)) {
            return;
        }
        stop(false);
        var wait = { kind: kind, control: control, form: form, controlText: undefined };
        current = wait;
        if (form) {
            form.dataset.waitingBusy = "1";
        }
        wait.showTimer = window.setTimeout(function () {
            if (current === wait) {
                showPanel(wait);
            }
        }, SHOW_AFTER_MS);
        wait.longTimer = window.setTimeout(function () {
            if (current === wait) {
                paint(wait, true);
            }
        }, LONG_AFTER_MS);
        wait.giveUpTimer = window.setTimeout(function () {
            if (current === wait) {
                stop(true);
            }
        }, GIVE_UP_MS);
    }

    function leavesThePage(link) {
        if (link.hasAttribute("download")) {
            return false;
        }
        var target = link.getAttribute("target");
        return !target || target === "_self";
    }

    document.addEventListener(
        "submit",
        function (event) {
            var form = event.target;
            var kind = form.getAttribute && form.getAttribute("data-waiting");
            if (!kind) {
                return;
            }
            if (form.dataset.waitingBusy && form.method !== "get") {
                // The same data is not sent twice. A search is different: a filter changed while the
                // first one loads starts again, now with both, and replaces it.
                event.preventDefault();
                return;
            }
            var submitter =
                event.submitter || form.querySelector('button[type="submit"], button:not([type])');
            begin(submitter, form, kind);
        },
        true
    );

    document.addEventListener(
        "click",
        function (event) {
            if (event.defaultPrevented || event.button !== 0) {
                return;
            }
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
                return;
            }
            var link = event.target.closest && event.target.closest("a[data-waiting]");
            if (!link || !leavesThePage(link)) {
                return;
            }
            begin(link, null, link.getAttribute("data-waiting"));
        },
        true
    );

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && current) {
            stop(false);
        }
    });

    window.addEventListener("pageshow", function (event) {
        if (event.persisted) {
            stop(false);
            document.querySelectorAll("form[data-waiting-busy]").forEach(function (form) {
                delete form.dataset.waitingBusy;
            });
        }
    });

    /* Decisions: the price's own button says it is being saved, and says its word again on failure. */
    var decisionTimers = new WeakMap();

    function decisionButton(target) {
        return target && target.tagName === "BUTTON" && target.matches("button[name=decision]")
            ? target
            : null;
    }

    function restoreDecision(button) {
        window.clearTimeout(decisionTimers.get(button));
        decisionTimers.delete(button);
        if (button.dataset.waitingOriginal !== undefined) {
            button.innerHTML = button.dataset.waitingOriginal;
            delete button.dataset.waitingOriginal;
        }
    }

    document.addEventListener("htmx:beforeRequest", function (event) {
        var button = decisionButton(event.target);
        if (!button) {
            return;
        }
        decisionTimers.set(
            button,
            window.setTimeout(function () {
                button.dataset.waitingOriginal = button.innerHTML;
                button.textContent = MESSAGES.decision.button;
            }, SHOW_AFTER_MS)
        );
    });

    document.addEventListener("htmx:afterRequest", function (event) {
        var button = decisionButton(event.target);
        if (button) {
            restoreDecision(button);
        }
    });

    ["htmx:responseError", "htmx:sendError", "htmx:timeout"].forEach(function (failure) {
        document.addEventListener(failure, function (event) {
            var button = decisionButton(event.target);
            if (button) {
                restoreDecision(button);
            }
        });
    });
})();
