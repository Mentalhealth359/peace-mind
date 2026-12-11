// 先生画面の「LINE連携」欄：コードを表示している間だけ、連携が終わったかを数秒ごとに確認する。
(function () {
    const INTERVAL_MS = 4000;
    const pair = document.getElementById("linePair");
    if (!pair) return;
    let timer = null;

    function stop() {
        clearInterval(timer);
        timer = null;
    }

    async function check() {
        let status;
        try {
            const response = await fetch(pair.dataset.statusUrl, { headers: { Accept: "application/json" } });
            // ログインが切れていると、ログイン画面の HTML が返る
            if (!response.ok || response.redirected) return stop();
            status = await response.json();
        } catch (error) {
            return; // 一時的な通信エラー。次の回でもう一度確認する
        }
        if (timer === null) return;
        if (status.linked) {
            stop();
            location.reload();
        } else if (!status.code_active) {
            stop();
            pair.hidden = true;
            document.getElementById("lineReload").hidden = true;
            document.getElementById("lineExpired").hidden = false;
        }
    }

    timer = setInterval(check, INTERVAL_MS);
    // スマートフォンで LINE から戻ってきたときは、すぐに確認する
    document.addEventListener("visibilitychange", function () {
        if (timer !== null && !document.hidden) check();
    });
})();
