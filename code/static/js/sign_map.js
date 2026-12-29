/* Sign the issued map with the certificate of the person, through the Assinador Serpro installed on
   the computer they are using. The page gives the PDF to that program and gets it back signed: the
   certificate and its password never leave the program. The name below is an address that Serpro
   points to the computer itself, with a certificate that the browser accepts. */
(function () {
    var SIGNER = "wss://assinador-desktop.serpro.gov.br:65166/signer";

    function toBase64(buffer) {
        var bytes = new Uint8Array(buffer);
        var text = "";
        for (var start = 0; start < bytes.length; start += 32768) {
            text += String.fromCharCode.apply(null, bytes.subarray(start, start + 32768));
        }
        return window.btoa(text);
    }

    function fromBase64(text) {
        return Uint8Array.from(window.atob(text.replace(/\s/g, "")), function (letter) {
            return letter.charCodeAt(0);
        });
    }

    /* Resolves with the answer of the program. Rejects with the reason, or with no reason when the
       program could not even be reached. */
    function askSigner(pdf, tell) {
        return new Promise(function (resolve, reject) {
            var id = String(Date.now());
            var connected = false;
            var socket = new WebSocket(SIGNER);
            socket.onopen = function () {
                connected = true;
                tell("Escolha o certificado na janela do Assinador Serpro.");
                socket.send(
                    JSON.stringify({ command: "sign", type: "pdf", inputData: pdf, requestId: id })
                );
            };
            socket.onmessage = function (event) {
                var answer = JSON.parse(event.data);
                if (answer.requestId !== undefined && String(answer.requestId) !== id) {
                    return;
                }
                if (answer.actionCanceled) {
                    reject(new Error("Assinatura cancelada. Nada mudou."));
                } else if (answer.signature) {
                    resolve(answer.signature);
                } else {
                    reject(new Error("O Assinador Serpro não assinou: " + (answer.error || "sem motivo informado") + "."));
                }
                socket.close();
            };
            socket.onclose = function () {
                reject(
                    connected ? new Error("O Assinador Serpro fechou antes de assinar. Nada mudou.") : null
                );
            };
        });
    }

    document.querySelectorAll("[data-sign-map]").forEach(function (box) {
        var button = box.querySelector("[data-sign]");
        var status = box.querySelector("[data-sign-status]");
        var help = box.querySelector("[data-sign-help]");
        var form = box.querySelector("form");

        function tell(text) {
            status.textContent = text;
        }

        button.hidden = false;
        button.addEventListener("click", function () {
            button.disabled = true;
            help.hidden = true;
            tell("Procurando o Assinador Serpro neste computador.");
            fetch(box.dataset.signMap)
                .then(function (response) {
                    if (!response.ok || response.redirected) {
                        throw new Error("Não consegui abrir o PDF do mapa. Atualize a página e tente de novo.");
                    }
                    return response.arrayBuffer();
                })
                .then(function (pdf) {
                    return askSigner(toBase64(pdf), tell);
                })
                .then(function (signed) {
                    var files = new DataTransfer();
                    files.items.add(
                        new File([fromBase64(signed)], "mapa-assinado.pdf", { type: "application/pdf" })
                    );
                    form.querySelector("input[type=file]").files = files.files;
                    tell("Guardando o PDF assinado.");
                    form.submit();
                })
                .catch(function (reason) {
                    button.disabled = false;
                    help.hidden = Boolean(reason);
                    tell(reason ? reason.message : "");
                });
        });
    });
})();
