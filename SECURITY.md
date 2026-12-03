# Security Policy / 安全政策

## Reporting a vulnerability / 回報漏洞

Please **do not** open a public issue for security problems. Report them privately through
[GitHub Security Advisories](https://github.com/zhenzheHz/draw-a-fortune/security/advisories/new).

發現安全問題時，**請不要**開公開的 issue，請透過上面的 GitHub Security Advisories 私下回報。

## Supported versions / 支援的版本

Only the latest release receives security fixes. / 只有最新版本會收到安全性修正。

## If your bot token leaks / Token 外洩時

Reset it immediately in the Discord Developer Portal (**Bot → Reset Token**), then update `.env`.
A token committed to git stays in the history even after the file is deleted.

到 Discord Developer Portal 的 **Bot → Reset Token** 立刻重設，再更新 `.env`。
Token 一旦 commit 進 git，即使之後刪掉檔案，也還留在歷史紀錄裡。
