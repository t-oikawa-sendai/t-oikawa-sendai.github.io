# t-oikawa-sendai.github.io

教材案内ホームページ（GitHub Pages）のソースです。

- 公開ページ： https://t-oikawa-sendai.github.io/
- 教材の追加、削除、表示名、説明文、公開方針、制作状況は `materials.yml` を編集します。
- `index.md` の `<!-- AUTO:START -->` から `<!-- AUTO:END -->` までは、GitHub Actions が書き換えます。区間は2つあり、教材カードと最近の更新です。
- 冒頭の案内文は `_layouts/default.html`、公開範囲の説明とポートフォリオ参考資料と末尾の連絡先は `index.md` にあります。
- ワークフロー「Update materials index」は毎時 07 分・37 分（日本時間、30分間隔）に動き、手動でも実行できます。`index.md` に差分があるときだけ commit します。取得に失敗した場合は commit しません。

## 公開と再実行

GitHub Pages の公開元は Deploy from a branch の main / (root) を使用します。設定が異なる場合は自動更新を停止します。起動時刻は混雑時に遅れる場合があります。

自動Push後に Pages のビルドを要求し、対象のコミットが built になったことを確認します。公開に失敗した場合は Actions の「Update materials index」を main で手動実行してください。手動実行では差分がなくても再公開を要求します。定期実行では差分がないときは公開を省略します。

## MATERIALS_READ_TOKEN の登録

非公開教材を読む fine-grained personal access token を、このリポジトリの Actions secret に登録します。トークンの値はファイルに書きません。

1. GitHub の Settings → Developer settings → Personal access tokens → Fine-grained tokens でトークンを作成します。
2. Resource owner は `OSLIB21-materials` にします。fine-grained PAT は、リソース所有者を1つしか選べません。
3. Repository access は次の2つに限定します。
   - `OSLIB21-materials/ai-setup-materials-student`
   - `OSLIB21-materials/design-document-templates-student`
4. Permissions は Contents を Read-only にします。
5. 組織が fine-grained PAT の承認を必須にしている場合は、承認されるまで待ちます。
6. `t-oikawa-sendai/t-oikawa-sendai.github.io` の Settings → Secrets and variables → Actions で、repository secret を追加します。Name は `MATERIALS_READ_TOKEN` です。
7. Actions の「Update materials index」を、branch `main` で Run workflow します。

fine-grained PAT はすべての公開リポジトリへの読み取りを含みます。`t-oikawa-sendai` の公開教材を Repository access へ追加する必要はありません。根拠は GitHub Docs の “Managing your personal access tokens” です。
