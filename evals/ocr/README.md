# 日本語手書き OCR の評価

[実験計画](../../docs/papers/japanese-handwriting-ocr-protocol.md)に沿って、同一の JaWildText 画像を Learnit の Apple Vision と Google Cloud Vision に通す。

## データと正解の再構築

リポジトリのルートから実行する。Python 3.13、Learnit の依存関係、Pillow 13.0.0、PyArrow 26.0.1、RapidFuzz 3.14.6 を使った。JPEG コーデックの版は `cohort-lock.json` にある。認識の実行には画像準備用の追加パッケージは不要。

```bash
python -m pip install pillow==13.0.0 pyarrow==26.0.1 rapidfuzz==3.14.6
study=output/ocr-ja/jawildtext-r1
paper=docs/papers/japanese-handwriting-ocr
revision=627ca7ea7c224ffe1accff8737991fc2240784fa
mkdir -p "$study/shards"

curl -fLsS "https://huggingface.co/api/datasets/llm-jp/jawildtext/tree/$revision/handwriting_ocr" \
  -o "$study/shards/tree.json"

for i in 0 1 2 3 4 5; do
  file="$(printf 'train-%05d-of-00006.parquet' "$i")"
  if [ ! -f "$study/shards/$file" ]; then
    curl -fLsS --continue-at - \
      "https://huggingface.co/datasets/llm-jp/jawildtext/resolve/$revision/handwriting_ocr/$file" \
      -o "$study/shards/$file.part" || break
    mv "$study/shards/$file.part" "$study/shards/$file"
  fi
done

python -m evals.ocr.prepare "$study" --reference-order "$paper/evidence/reference-order.json"
python -m evals.ocr.freeze "$study" "$study/reproduced"
cmp "$study/reproduced/cohort-lock.json" "$paper/evidence/cohort-lock.json"
```

準備コードは入力の Parquet ハッシュを照合し、原本と共通の前処理画像のハッシュを取る。公開版に `image_id` の衝突があるため、ケースは一意のファイル名全体で識別する。`freeze` は分割をまたぐ書き手・関連グループの重複と画像バイト列の重複を検査し、正解と画像のハッシュを記録する。取得済みのファイルを再利用して続けられる。別の Pillow や JPEG コーデックでハッシュが変わる場合は、記録した版で画像を再生成する。

読み順を再監査する場合は `python -m evals.ocr.audit "$study" pilot` と `python -m evals.ocr.audit "$study" heldout` で確認画像を作る。監査記録には行ポリゴン ID の順序と理由がある。変更した場合は `prepare` と `freeze` を再実行し、新しいマニフェストで実測する。

## 認識を実行

Apple は通常の macOS Terminal で、CLI の起動と実画像から文字が返ることを確認する。Google は Learnit の既存設定と認証をそのまま使う。ローカル設定が別の場所にある場合はランナーに `--env-file` を指定できる。

```bash
swiftc -o "$study/apple-ocr" evals/ocr/main.swift learnit-deck/learnit-deck/ImageOCR.swift

python -m evals.ocr.run apple "$study/prepared-smoke.jsonl" "$study/apple-smoke.jsonl" \
  --media-root "$study" --apple-cli "$study/apple-ocr"
python -m evals.ocr.run google "$study/prepared-smoke.jsonl" "$study/google-smoke.jsonl" \
  --media-root "$study"

bash evals/ocr/run-study.sh "$study" "$(command -v python)"
```

`run-study.sh` は監査済みのパイロット、最終評価の順に実行し、認識結果を `terminal-runs/` に保存する。Apple の事前試験が失敗しても Google は独立に進む。エンジンや件数を指定して再開する例を以下に示す。

パイロットは逐次実行する。Google の最終評価は既定で最大8件を並行実行し、各リクエストは同じアダプターで画像1枚を処理する。最終評価も逐次計測する場合は `--workers 1` を指定する。並列数を変える場合は新しい出力先を使う。並列数と通信経路が異なる実行の待ち時間は各条件で報告する。

```bash
python -m evals.ocr.run google "$study/pilot.jsonl" "$study/terminal-runs/google-pilot.jsonl" \
  --media-root "$study" --smoke-manifest "$study/prepared-smoke.jsonl" \
  --lock "$study/cohort-lock.json" --limit 10
```

最後まで実行するには `--limit` を外す。変更した画像や別のエンジン設定を混ぜず、同じマニフェストと出力ファイルで再開する。認証または接続が失敗した時点で処理を停止し、正常なレコードを保持する。各実行の事前試験は採点対象外の画像を使い、結果は `.preflight.json` に残す。

## 集計と論文

```bash
python -m evals.ocr.score "$study/heldout.jsonl" "$study/heldout-summary.json" \
  --apple "$study/terminal-runs/apple-heldout.jsonl" \
  --google "$study/terminal-runs/google-heldout.jsonl"

"$paper/build.sh"
```

片側が完了した時点では、そのエンジンのオプションだけを渡して集計できる。完了した全ページを集計し、途中の出力はエラーとして止める。両者を渡すと同一ページの差と、書き手・文書グループを再抽出した95%信頼区間が出る。ページ別の調査には `--page-scores` を使う。

別の Mac で Apple を実行した場合は、生の認識結果を移さずに、集計とページ別スコアを使って対応比較できる。macOS 15 のワークフローは画像とマニフェストのハッシュを照合し、認識テキストを含まないスコアのみを出力する。

```bash
gh run download 46200813211 --repo bordumb/learnit-anki --name apple-vision-scores --dir "$study/apple-export"
for split in pilot heldout; do
  python -m evals.ocr.score "$study/$split.jsonl" "$study/paired-$split-summary.json" \
    --apple-export "$study/apple-export/apple-$split-summary.json" "$study/apple-export/apple-$split-pages.json" \
    --google "$study/terminal-runs/google-$split.jsonl"
done
```

論文のビルドには Pandoc と XeLaTeX、Libertinus を使う。日本語版には原ノ味明朝も使う。図は TikZ で描画し、両言語版で同じデータを参照する。Pandoc の変換後に XeLaTeX を2回実行する。`"$paper/build.sh"` は [日本語版 PDF](../../docs/papers/japanese-handwriting-ocr/japanese-handwriting-ocr.pdf)、`"$paper/build.sh" en` は [英語版 PDF](../../docs/papers/japanese-handwriting-ocr/japanese-handwriting-ocr-en.pdf) を更新する。データのハッシュ、参照順序、事前試験の集計は [evidence](../../docs/papers/japanese-handwriting-ocr/evidence) にある。データ本体、OCR の生出力、資格情報は Git の対象外に置く。

2026年11月28日の両エンジンの対応比較を収録している。 [パイロット100枚の集計](../../docs/papers/japanese-handwriting-ocr/evidence/paired-pilot-summary.json) · [最終評価789枚の集計](../../docs/papers/japanese-handwriting-ocr/evidence/paired-heldout-summary.json) · [Apple Vision の実行ログ](https://github.com/bordumb/learnit-anki/actions/runs/46200813211)

縦書き優勢の画像では、手動注釈の列を切り出した Apple Vision を加えて3条件で比較した。固定済みの入力、上記の Apple 全体入力スコア、Google の全体入力台帳を再利用する。列切り出しは公開画像で [macOS ワークフロー](../../.github/workflows/apple-ocr-manual-columns.yml) を実行すると再現できる。 [3条件の集計](../../docs/papers/japanese-handwriting-ocr/evidence/manual-column-comparison.json)

```bash
gh run download 46206562752 --repo bordumb/learnit-anki \
  --name apple-manual-column-scores --dir "$study/columns"
python -m evals.ocr.columns compare "$study" "$study/columns" \
  --apple-export "$study/apple-export" --google-ledgers "$study/terminal-runs" \
  --report "$study/manual-column-comparison.json"
```

### Tesseract のローカル比較

Tesseract 5.5.0 を使い、固定した JPEG を全体入力で処理する。監査済みの方向に応じて、縦書きには `jpn_vert --psm 5`、横書きには `jpn --psm 3` を用いる。縦横の印刷文字の確認画像を各1枚用意し、そのパスを引数に渡す。確認画像は本測定の対象外とする。モデルの SHA-256 はランナーが検証する。 [集計](../../docs/papers/japanese-handwriting-ocr/evidence/tesseract-comparison.json)

```bash
tessdata="$study/tessdata-best"
revision=e12c65a915945e4c28e237a9b52bc4a8f39a0cec
mkdir -p "$tessdata"
for lang in jpn jpn_vert; do
  curl -fL "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/$revision/$lang.traineddata" \
    -o "$tessdata/$lang.traineddata"
done
python -m evals.ocr.tesseract run "$study" "$study/tesseract" --tessdata "$tessdata" \
  --vertical-control "$vertical_control" --horizontal-control "$horizontal_control" --workers 6
python -m evals.ocr.tesseract compare "$study" "$study/tesseract" \
  --apple-export "$study/apple-export" --manual-export "$study/columns" \
  --google-ledgers "$study/terminal-runs" --report "$study/tesseract-comparison.json"
```
