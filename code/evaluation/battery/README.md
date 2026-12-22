# Battery Vector Encoding Runbook

Runbook for exporting distinct public item descriptions and precomputing document embeddings on a Colab L4 GPU with Mac verification and counterproof.

Each model produces roughly **30.5 GB** of vector chunks (`float32`, ~9.93M rows). Over `colab download`, transfers run at roughly **5 MB/s** (~1.7 hours per model).

## Model Battery

| Model | Revision | Document prefix | Query prefix | Extra | Stack |
|---|---|---|---|---|---|
| `intfloat/multilingual-e5-base` | `d13f1b27baf31030b7fd040960d60d909913633f` | `passage: ` | `query: ` | — | `sentence-transformers==6.3.0`, `transformers==5.23.0`, VM `torch` (e.g. `2.14.1+cu130`) |
| `Snowflake/snowflake-arctic-embed-m-v2.0` | `95c2741480856aa9666782eb4afe11959938017f` | empty | `query: ` | `--trust-remote-code --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}'` | `transformers==4.57.1`, `sentence-transformers==5.1.2`, `huggingface-hub==0.36.0`, `tokenizers==0.22.1`, VM `torch` |
| `google/embeddinggemma-300m` | `57c266a740f537b4dc058e1b0cda161fd15afa75` | `title: none \| text: ` | `task: search result \| query: ` | gated model, needs `HF_TOKEN` | `sentence-transformers==6.3.0`, `transformers==5.23.0`, VM `torch` (e.g. `2.14.1+cu130`) |
| `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` | `f27c45d197ea6541dd071b1d992ec91776ee76bd` | empty | empty | — | `sentence-transformers==6.3.0`, `transformers==5.23.0`, VM `torch` (e.g. `2.14.1+cu130`) |

Note: `vectors.py encode` embeds document descriptions only, so pass the **Document prefix** as `--prefix`. The **Query prefix** is applied later when embedding evaluation queries.

## Steps

### 1. Export descriptions on the Mac

Run inside `code/` against the local PostgreSQL database, writing outside the repository:

```bash
uv run --env-file .env python manage.py export_public_descriptions \
  --output ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz
```

This writes `descriptions.jsonl.gz` and `descriptions.jsonl.gz.manifest.json`.

### 2. Create an L4 Colab session

```bash
colab new -s battery --gpu L4
```

The first request can fail with HTTP `503`; retry once if it does. Confirm the runtime with `colab status -s battery`.

### 3. Upload `vectors.py`, the export, and the token file

Create a local file `token-file` containing only the Hugging Face token (needed for gated models such as `google/embeddinggemma-300m`) without printing it to the terminal. Upload the files to `/content/`:

```bash
colab upload -s battery evaluation/battery/vectors.py /content/vectors.py
colab upload -s battery ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz /content/descriptions.jsonl.gz
colab upload -s battery /path/to/token-file /content/token-file
```

Inside remote commands, read the token without echoing it:

```bash
export HF_TOKEN="$(cat /content/token-file)"
```

### 4. Compare uploaded `input_sha256` against the export manifest

Before starting any `encode` run, verify that the uploaded `/content/descriptions.jsonl.gz` matches `file_sha256` in the Mac export manifest (`descriptions.jsonl.gz.manifest.json`):

```bash
EXPECTED_SHA256="$(python3 -c 'import json, pathlib; print(json.loads(pathlib.Path("~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz.manifest.json").expanduser().read_text())["file_sha256"])')"
colab ssh -s battery -- python3 -c "
import hashlib
h = hashlib.sha256()
with open('/content/descriptions.jsonl.gz', 'rb') as fh:
    for block in iter(lambda: fh.read(1024 * 1024), b''):
        h.update(block)
actual = h.hexdigest()
assert actual == '$EXPECTED_SHA256', f'sha256 mismatch: {actual} != $EXPECTED_SHA256'
print('input_sha256 OK:', actual)
"
```

### 5. Install the pinned stacks on the VM

Pin the system stack (`E5`, `EmbeddingGemma`, and `Serafim`) explicitly on every VM so a fresh VM reproduces the benchmarked versions (`sentence-transformers 6.3.0`, `transformers 5.23.0`):

```bash
colab ssh -s battery -- pip install sentence-transformers==6.3.0 transformers==5.23.0
```

Do **not** pin `torch`; keep the VM's preinstalled `torch` build (e.g., `2.14.1+cu130` on L4). `vectors.py` records `python`, `numpy`, `torch`, `sentence_transformers`, and `transformers` in `run.json`. If a new VM refuses resume with a version mismatch, that refusal can come from **any** of those five fields (`python` or `numpy`, not only `torch`, `sentence_transformers`, or `transformers`). For Python packages (`numpy`, `torch`, `sentence_transformers`, `transformers`), either install the recorded build on the new VM or restart that model from zero in a fresh `--output-dir`. For `python`, "install the recorded build" via `pip` does not apply to the VM's system interpreter — match the recorded `python` minor/patch version with a separate interpreter/environment or restart that model from zero in a fresh `--output-dir`.

For `Snowflake/snowflake-arctic-embed-m-v2.0`, also install its separate pinned stack into `/content/t4lib` on top of the VM's `torch` and prepend it to `PYTHONPATH`:

```bash
colab ssh -s battery -- pip install --target /content/t4lib --no-deps \
  transformers==4.57.1 \
  sentence-transformers==5.1.2 \
  huggingface-hub==0.36.0 \
  tokenizers==0.22.1
```

When running Arctic on the VM, set `PYTHONPATH=/content/t4lib`.

### 6. Run `encode` detached over `colab ssh`

Always keep `--output-dir` on the VM's local disk under `/content` (for example `/content/out-gemma`). Never place `--output-dir` on a Google Drive mount (`/content/drive/...`) or any other network or FUSE mount, because `flock` is not guaranteed there.

Before launching or re-running `encode`, check with `pgrep` that no previous `vectors.py` process is still running on the VM:

```bash
colab ssh -s battery -- pgrep -af 'vectors\.py' || true
```

`vectors.py encode` also holds an `flock` lock on `.encode.lock` inside `--output-dir`, refusing a second concurrent run while the first is alive while automatically clearing stale locks left after a hard crash.

Always launch `encode` detached with `nohup ... &` over `colab ssh`, because `colab exec` hangs with no streaming output.

Example (`google/embeddinggemma-300m`):

```bash
colab ssh -s battery -- bash -lc '
  set -euo pipefail
  export HF_TOKEN="$(cat /content/token-file)"
  nohup python3 /content/vectors.py encode \
    --input /content/descriptions.jsonl.gz \
    --output-dir /content/out-gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "title: none | text: " \
    > /content/encode.log 2>&1 < /dev/null &
'
```

For `Snowflake/snowflake-arctic-embed-m-v2.0`, include `PYTHONPATH=/content/t4lib` and the model's extra flags:

```bash
colab ssh -s battery -- bash -lc '
  set -euo pipefail
  export HF_TOKEN="$(cat /content/token-file)"
  PYTHONPATH=/content/t4lib nohup python3 /content/vectors.py encode \
    --input /content/descriptions.jsonl.gz \
    --output-dir /content/out-arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --trust-remote-code \
    --config-kwargs '\''{"use_memory_efficient_attention": false, "unpad_inputs": false}'\'' \
    > /content/encode.log 2>&1 < /dev/null &
'
```

If a run stops mid-way, run the `pgrep` check first and then re-run the same command targeting the same `--output-dir`; completed `chunk-%05d.npy` files are skipped automatically.

### 7. Poll the log

Check progress and confirm completion (`manifest.json` appears only after all chunks succeed):

```bash
colab ssh -s battery -- tail -n 20 /content/encode.log
colab ls -s battery /content/out-gemma
```

### 8. Download chunks progressively and verify against `manifest.json`

Each model produces ~30.5 GB across `chunk-%05d.npy`, `run.json`, and `manifest.json`. At ~5 MB/s, downloading all files takes ~1.7 hours per model.

#### Progressive download while `encode` is still running

`manifest.json` is written only at the very end, after all chunks finish. Because each chunk is written to `chunk-%05d.npy.tmp` and atomically renamed to `chunk-%05d.npy` only when complete, you can safely download completed chunks while `encode` is still running by listing `OUTDIR` over SSH, filtering by `^chunk-[0-9]{5}\.npy$`, and skipping files already present locally with the matching byte size:

```bash
OUT_LOCAL="$HOME/.local/share/preparatory-phase-support/battery/vectors/gemma"
mkdir -p "$OUT_LOCAL"
for f in $(colab ssh -s battery -- ls /content/out-gemma | grep -E '^chunk-[0-9]{5}\.npy$'); do
  remote_size=$(colab ssh -s battery -- stat -c '%s' "/content/out-gemma/$f")
  local_size=$(stat -f '%z' "$OUT_LOCAL/$f" 2>/dev/null || echo 0)
  if [ "$local_size" = "$remote_size" ]; then
    echo "skip $f ($local_size bytes)"
    continue
  fi
  colab download -s battery "/content/out-gemma/$f" "$OUT_LOCAL/$f"
done
```

#### Final download from `manifest.json`

Once `encode` finishes (`manifest.json` exists), download `run.json` and `manifest.json`, then drive any remaining chunk downloads directly from `manifest.json` (never from `colab ls`) and verify integrity against the manifest:

```bash
OUT_LOCAL="$HOME/.local/share/preparatory-phase-support/battery/vectors/gemma"
mkdir -p "$OUT_LOCAL"
colab download -s battery /content/out-gemma/run.json "$OUT_LOCAL/run.json"
colab download -s battery /content/out-gemma/manifest.json "$OUT_LOCAL/manifest.json"
for f in $(python3 -c "import json; m = json.load(open('$OUT_LOCAL/manifest.json')); print('\n'.join(c['file'] for c in m['chunks']))"); do
  remote_size=$(colab ssh -s battery -- stat -c '%s' "/content/out-gemma/$f")
  local_size=$(stat -f '%z' "$OUT_LOCAL/$f" 2>/dev/null || echo 0)
  if [ "$local_size" = "$remote_size" ]; then
    continue
  fi
  colab download -s battery "/content/out-gemma/$f" "$OUT_LOCAL/$f"
done
```

### 9. Run `verify` on the Mac

```bash
uv run python evaluation/battery/vectors.py verify \
  ~/.local/share/preparatory-phase-support/battery/vectors/gemma
```

`verify` checks every chunk's SHA-256, `float32` dtype, shape, and total row count against `manifest.json`, exiting non-zero on any mismatch or missing file.

### 10. Run the Mac counterproof

Encode the first 1,000 rows locally in the matching library stack, then compare against the cloud output:

- For `system`-stack models (`e5`, `gemma`, `serafim`, pinned to `sentence-transformers==6.3.0`, `transformers==5.23.0`), run from `code/`:

  ```bash
  HF_TOKEN="$(cat /path/to/token-file)" uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/counterproof/gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "title: none | text: " \
    --limit 1000
  ```

- For `Snowflake/snowflake-arctic-embed-m-v2.0`, use a separate isolated environment with the pinned versions (`transformers==4.57.1`, `sentence-transformers==5.1.2`, `huggingface-hub==0.36.0`, `tokenizers==0.22.1`), never the project's system environment:

  ```bash
  /path/to/arctic-venv/bin/python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/counterproof/arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --trust-remote-code \
    --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}' \
    --limit 1000
  ```

Compare the first 1,000 rows of the cloud directory and the Mac counterproof directory:

```bash
uv run python evaluation/battery/vectors.py compare \
  ~/.local/share/preparatory-phase-support/battery/vectors/gemma \
  ~/.local/share/preparatory-phase-support/battery/counterproof/gemma \
  --rows 1000
```

`compare` exits `0` only if `min_cosine >= 0.9999` and `mean_top10_overlap >= 0.99`.

### 11. Stop the session

```bash
colab stop -s battery
```

## National R1 and R2

Run national-scale R1 and R2 across `<query-count>` queries and `<count>` candidate items per `<survey-date>` on the Mac once all candidate corpus vector directories are downloaded and verified. All commands below run from `code/`.

Query text is composed from each report item as `short_description` followed by a single space and `description` (both stripped) when `short_description` is non-empty and not already contained case-insensitively in `description`, and `description` unchanged otherwise.

Note: `run_national_r1` raises `ValueError` if any survey date has an empty candidate corpus `C(q)` (stricter than `BenchmarkOrchestrator`).

### Empty Descriptions Decision (Option 1)

`PublicItem` in `ALLOWED_MODALITIES` `(6, 7, 8)` contains `<empty-count>` items with `description = ""` and `0` NULL descriptions across the candidate corpora `C(q)` for each `<survey-date>` (exact per-date counts are written only to the local output JSON provenance).

To keep what is measured unchanged without dropping items from `C(q)`:

1. `items.npz` includes empty-description items with sentinel `description_index = -1` (any NULL description causes `export_public_items_index` to refuse).
2. `SparseBM25Corpus` counts empty-description items in `corpus_size` and `avgdl` with `doc_len = 0` and assigns score `0.0`, matching `rank_bm25.BM25Okapi`.
3. `ExactVectorScorer` scores empty-description items as `dot(query_vector, empty_passage_vector)`, where `empty_passage_vector` is produced by `vectors.py encode` over the one-row `empty_passage.jsonl.gz` (`{"i": 0, "t": ""}`) using each model's **Document prefix** and matching model/revision/stack (matching `semantic_index/indexing.py`, which embeds empty strings as-is). `ExactVectorScorer` requires `--empty-dir` whenever `items.npz` has `description_index == -1`.
4. Output JSON files record the per-`C(q)` empty-description counts (`provenance.empty_descriptions_in_c_q`) and the SHA-256 of each model's empty-passage vector file (`provenance.vectors.<name>.corpus.empty_passage.vector_file_sha256`).

### 1. Export the item index (`items.npz`)

```bash
uv run --env-file .env python manage.py export_public_items_index \
  --descriptions ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz \
  --output ~/.local/share/preparatory-phase-support/battery/items.npz
```

Pass `--overwrite` to regenerate. Format 2 exports `price` (`float64`, `NaN` when unpriced or `secret_budget`, matching `resolve_candidate_price(prefer_awarded=True)`) and `unit` (`int32` codes mapped via `unit_vocab`, matching `_normalized_candidate_unit`). `items.npz.manifest.json` verifies `format` (`2`), row count (`<item-count>`), distinct non-empty descriptions (`<distinct-description-count>`), `empty_description_count` (`<empty-count>`), `null_description_count` (`0`), `descriptions_content_sha256`, `unit_vocab`, and deterministic 1,000-row sample checks (`sample_mismatches == 0` and `price_unit_sample_mismatches == 0`) against `descriptions.jsonl.gz` and PostgreSQL.

### 2. Write `queries.jsonl.gz` and `empty_passage.jsonl.gz`

Point `--eval-dir` to the unversioned `dados-dominio/avaliacao` directory (in the main checkout):

```bash
uv run --env-file .env python manage.py run_national_benchmark \
  --split tuning \
  --eval-dir "/path/to/main-checkout/dados-dominio/avaliacao" \
  --pattern "*Cotacao*.json" \
  --allow-real-data \
  --dry-run
```

This verifies the split guard, loads active items, and writes:
- `~/.local/share/preparatory-phase-support/battery/queries.jsonl.gz` (`<query-count>` eligible queries sorted by `item_id`)
- `~/.local/share/preparatory-phase-support/battery/empty_passage.jsonl.gz` (`{"i": 0, "t": ""}`)

### 3. Encode query vectors (Query prefix) and empty-passage vector (Document prefix)

Encode both `queries.jsonl.gz` (**Query prefix**) and `empty_passage.jsonl.gz` (**Document prefix**) locally with `vectors.py encode`, matching each model's exact revision and library stack from the table above:

- **`e5` (`intfloat/multilingual-e5-base`, system stack):**

  ```bash
  uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/queries.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/queries/e5 \
    --model intfloat/multilingual-e5-base \
    --revision d13f1b27baf31030b7fd040960d60d909913633f \
    --prefix "query: "

  uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/empty_passage.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/empty/e5 \
    --model intfloat/multilingual-e5-base \
    --revision d13f1b27baf31030b7fd040960d60d909913633f \
    --prefix "passage: "
  ```

- **`arctic` (`Snowflake/snowflake-arctic-embed-m-v2.0`, isolated stack `/path/to/arctic-venv`):**

  ```bash
  /path/to/arctic-venv/bin/python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/queries.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/queries/arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --prefix "query: " \
    --trust-remote-code \
    --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}'

  /path/to/arctic-venv/bin/python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/empty_passage.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/empty/arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --prefix "" \
    --trust-remote-code \
    --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}'
  ```

- **`gemma` (`google/embeddinggemma-300m`, system stack, needs `HF_TOKEN`):**

  ```bash
  HF_TOKEN="$(cat /path/to/token-file)" uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/queries.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/queries/gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "task: search result | query: "

  HF_TOKEN="$(cat /path/to/token-file)" uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/empty_passage.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/empty/gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "title: none | text: "
  ```

- **`serafim` (`PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir`, system stack):**

  ```bash
  uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/queries.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/queries/serafim \
    --model PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir \
    --revision f27c45d197ea6541dd071b1d992ec91776ee76bd \
    --prefix ""

  uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/empty_passage.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/empty/serafim \
    --model PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir \
    --revision f27c45d197ea6541dd071b1d992ec91776ee76bd \
    --prefix ""
  ```

### 4. Check the BM25 replica against `rank_bm25`

Sample 1,000,000 `C(q)` items from one `<survey-date>` and compare aggregate differences across all eligible queries (prints only aggregate statistics and `queries_with_negative_idf_terms`, never descriptions). Note: `SparseBM25Corpus` computes `average_idf` using NumPy pairwise summation (`raw_idfs.sum()`), whereas `rank_bm25.BM25Okapi` sums sequentially in first-appearance order; this affects floating-point parity only at `<= 1e-15` when a query contains an epsilon-floored term (`nd > N / 2`):

```bash
uv run --env-file .env python manage.py check_bm25_replica \
  --eval-dir "/path/to/main-checkout/dados-dominio/avaliacao" \
  --pattern "*Cotacao*.json" \
  --sample 1000000 \
  --seed 42
```

### 5. Run National R1 and R2 (`tuning` then `measurement`)

Run the tuning split across BM25 baseline + all four candidate vector directories. Both `tuning` and `measurement` write R1 results together with national R2 outputs (`r2` with `g_sigma`, `gain_over_price_only_sigma`, `system_recall_at_10`, `system_no_anchor_recall_at_10`, `proximity_defined_fraction`, `definitions` with `r2_schema: 2`, `price_only_baseline`, and `easy_items_count`; `r2_acceptance` with `accepted`, `sigma_025_ci`, and `hard_gain_ci`; plus `constants.n_noise_draws` and `constants.r2_tie_break_seed`), using the shared R2 core with exact expected price-only Recall@10 over equal-distance groups (configurable via `--noise-draws`, default `200`). In `r2`, `proximity_defined_fraction` is the mean over items of the mean over draws of the fraction of top-`N` candidates with defined proximity; it excludes items with no candidates and is `null` when every item has none. Output JSONs also include `per_item` (`recall_at_10` per method and `length_stratum` per evaluation item) and `length_strata` (`short` vs `long` item counts and per-method mean `recall_at_10`, returning `null` when a stratum has zero items; configurable via `--length-model`, `--length-revision`, and `--length-threshold`, defaulting to `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` at `f27c45d197ea6541dd071b1d992ec91776ee76bd` with threshold `128`):

```bash
BATTERY="$HOME/.local/share/preparatory-phase-support/battery"
EVAL_DIR="/path/to/main-checkout/dados-dominio/avaliacao"

uv run --env-file .env python manage.py run_national_benchmark \
  --split tuning \
  --eval-dir "$EVAL_DIR" \
  --pattern "*Cotacao*.json" \
  --model-dir "e5=$BATTERY/vectors/e5" \
  --model-dir "arctic=$BATTERY/vectors/arctic" \
  --model-dir "gemma=$BATTERY/vectors/gemma" \
  --model-dir "serafim=$BATTERY/vectors/serafim" \
  --query-dir "e5=$BATTERY/queries/e5" \
  --query-dir "arctic=$BATTERY/queries/arctic" \
  --query-dir "gemma=$BATTERY/queries/gemma" \
  --query-dir "serafim=$BATTERY/queries/serafim" \
  --empty-dir "e5=$BATTERY/empty/e5" \
  --empty-dir "arctic=$BATTERY/empty/arctic" \
  --empty-dir "gemma=$BATTERY/empty/gemma" \
  --empty-dir "serafim=$BATTERY/empty/serafim" \
  --allow-real-data
```

Once the thresholds decision note in `TCC/decisões/` is updated with status `aceita`, the split SHA-256, and the tuning output SHA-256, run the measurement split passing `--thresholds-note`, `--tuning-output`, and the pinned `--finalist`:

```bash
uv run --env-file .env python manage.py run_national_benchmark \
  --split measurement \
  --eval-dir "$EVAL_DIR" \
  --pattern "*Cotacao*.json" \
  --thresholds-note "/path/to/TCC/decisões/<thresholds-note>.md" \
  --tuning-output "$EVAL_DIR/national_benchmark_tuning_results.json" \
  --finalist "<pinned-finalist-name>" \
  --model-dir "e5=$BATTERY/vectors/e5" \
  --model-dir "arctic=$BATTERY/vectors/arctic" \
  --model-dir "gemma=$BATTERY/vectors/gemma" \
  --model-dir "serafim=$BATTERY/vectors/serafim" \
  --query-dir "e5=$BATTERY/queries/e5" \
  --query-dir "arctic=$BATTERY/queries/arctic" \
  --query-dir "gemma=$BATTERY/queries/gemma" \
  --query-dir "serafim=$BATTERY/queries/serafim" \
  --empty-dir "e5=$BATTERY/empty/e5" \
  --empty-dir "arctic=$BATTERY/empty/arctic" \
  --empty-dir "gemma=$BATTERY/empty/gemma" \
  --empty-dir "serafim=$BATTERY/empty/serafim" \
  --allow-real-data
```

To run R1 only without computing R2 (no noise draws, no price-only baseline, no `G(sigma)`, and no `r2_acceptance`), pass `--skip-r2`. The output records `"r2": {"skipped": true}` and `"r2_acceptance": null` while keeping every R1 key identical (including `r1_top10_ties`, which stores compact top-10 `full_groups` and `boundary_group` metadata per method and item for blind pool export):

```bash
uv run --env-file .env python manage.py run_national_benchmark \
  --split measurement \
  --skip-r2 \
  ...
```

### 6. BM25 Grid Tuning (`tuning` only)

Run BM25 R1 over the fixed grid `BM25_GRID_K1 = (0.9, 1.2, 1.5, 2.0)` × `BM25_GRID_B = (0.4, 0.75, 0.9)` with `BM25_GRID_EPSILON = 0.25` via the single-source BM25 R1 path. Refuses `--split measurement`:

```bash
uv run --env-file .env python manage.py tune_national_bm25 \
  --eval-dir "$EVAL_DIR" \
  --pattern "*Cotacao*.json" \
  --allow-real-data
```

Output JSON (`national_bm25_tuning_results.json` by default): `split`, `items_count`, `top_n`, `split_hash`, `grid` (`k1`, `b`, `epsilon`), `combinations` (`k1`, `b`, `epsilon`, `metrics` with `recall_at_1`/`5`/`10`/`20`, `mrr_at_20`, `success_at_10`, `tie_sensitivity`, `elapsed_seconds`), `selected` (`k1`, `b`, `epsilon`, `metrics`, `tie_sensitivity`, `rule` picking highest mean `recall_at_10`, breaking ties by `mrr_at_20`, then smaller `|k1 - 1.5|`, then smaller `|b - 0.75|`), and `provenance` (`split_hash`, `descriptions_manifest_sha256`, `items_manifest_sha256`, `queries_manifest_sha256`, `epsilon`, `seed`, `timing`).

### 7. Blind Judgment Pool Export and Offline Judging Page

Export the blind top-10 judging pool for `finalist` and `bm25` from a measurement R1 run JSON (refuses `split != "measurement"` unless `--rehearsal`, and refuses `--rehearsal` when `split == "measurement"`; keeps `chave-nao-abrir.json` in a separate `--key-dir` and refuses if the key folder equals or lies inside the pairs/page folder):

```bash
uv run --env-file .env python manage.py export_judgment_pool \
  --run-output "$EVAL_DIR/national_benchmark_measurement_results.json" \
  --eval-dir "$EVAL_DIR" \
  --boundary-cap 20 \
  --sample-min-pairs 100
```

Writes judge-facing files under `<eval_dir>/julgamento/` (or `julgamento_rehearsal/` with `--rehearsal`) and the private key under `<eval_dir>/julgamento_chave/` (or `julgamento_rehearsal_chave/`):
- `<output_dir>/pares.json`: JSON array containing only `par` (opaque id), `item` (opaque item code), `consulta` (C22 query text), and `candidato` (non-empty description text), with item and per-item candidate order randomized using an independent RNG stream derived from `order_seed`.
- `<output_dir>/pares-amostra.json`: whole-item sample drawn using an independent RNG stream derived from `sample_seed` until at least `--sample-min-pairs` pairs, reusing the exact `par` and `item` identifiers from `pares.json`.
- `<key_dir>/chave-nao-abrir.json`: `rehearsal`, `split`, `split_hash`, `finalist`, `methods`, `provenance` (`run_output_sha256`, `split_hash`, `pares_sha256`, `pares_file_sha256`, `pares_amostra_sha256`, `pares_amostra_file_sha256`, `boundary_seed`, `order_seed`, `sample_seed`, `boundary_cap`), `empty_descriptions` (`total_excluded_records`, `by_item`), `items` (`full_groups` with `desc_index`/`count` and `boundary_group` with `slots`/`size`/`sampled_records`), `pairs` (`item_id`, `item_code`, `desc_index`, `labelled`, `methods`), `sample` (`min_pairs`, `seed`, `item_ids`, `item_codes`, `pairs_count`), and `aggregates`.

Build single-file offline HTML judging pages (`julgamento.html` next to `pares.json`, `julgamento-amostra.html` next to `pares-amostra.json`; refuses if `chave-nao-abrir.json` is present in or inside the pairs or page folder) with sticky item query card, `sim` / `nao` / `nao_sei` buttons, observation note, judge-name input, `localStorage` autosave wrapped in `try/catch`, JSON export (carrying `rehearsal` and canonical `pool_sha256`)/import, zero external requests, single-pass safe JSON script embedding, and an optional plain-text `--guide`:

```bash
uv run --env-file .env python manage.py build_judgment_page \
  --input "$EVAL_DIR/julgamento/pares-amostra.json" \
  --guide "/path/to/guide.txt"
```

### 8. Scoring Blind Judgments (`score_judged_pool`)

Score one or more exported judgment JSON files against `chave-nao-abrir.json` (never reads descriptions or prints candidate text; fails loudly on missing/invalid judgments, mismatched `rehearsal` origin flags, `REHEARSAL-` prefix mismatches, mismatched or missing `pool_sha256` when `pares_sha256` is in key provenance unless `--allow-missing-pool-hash` is explicitly passed for legacy files, or multiple full-pool judges without `--primary-judge NAME`).

Optional agreement flags (full-pool judges and decisive P@10 remain strict and unchanged):
- `--allow-incomplete-sample`: off by default; when enabled, allows `sample`-scope judgment exports to miss sample pairs while still refusing zero-pair sample exports, pairs outside the sample, and any missing pair in `full`-scope exports.
- `--exclude-agreement-pairs PAIR_ID [PAIR_ID ...]`: drops listed pair IDs (all must exist in `chave-nao-abrir.json`) from every inter-judge agreement computation (`three_category` and `binary_sim_vs_rest` confusion matrices, raw agreement, kappa, and bootstrap CIs) without affecting `decisive` P@10 or `overlap_p_at_10_by_judge`. Because `--exclude-agreement-pairs` takes `nargs="+"`, pass judgment files via `--judgments` (not positionally).

```bash
uv run --env-file .env python manage.py score_judged_pool \
  --key "$EVAL_DIR/julgamento_chave/chave-nao-abrir.json" \
  --judgments "$EVAL_DIR/julgamento/julgamentos-r1.json" "$EVAL_DIR/julgamento/julgamentos-amostra.json" \
  --bootstrap-resamples 10000 \
  --permutation-resamples 10000 \
  --seed 42
```

Example with both agreement flags enabled (passing judgments via `--judgments`):

```bash
uv run --env-file .env python manage.py score_judged_pool \
  --key "$EVAL_DIR/julgamento_chave/chave-nao-abrir.json" \
  --judgments "$EVAL_DIR/julgamento/julgamentos-r1.json" "$EVAL_DIR/julgamento/julgamentos-amostra.json" \
  --allow-incomplete-sample \
  --exclude-agreement-pairs P0001 P0002 \
  --bootstrap-resamples 10000 \
  --permutation-resamples 10000 \
  --seed 42
```

Writes `scored_judgments.json` (or `scored_judgments_rehearsal.json` when `rehearsal=true`, configurable via `--output`):
- `pool_provenance`: `rehearsal`, `split`, `split_hash`, `key_sha256`, `key_file`, `key_provenance` (including `run_output_sha256`, `pares_sha256`, `pares_amostra_sha256`), and per-judge `judgments_origin` (`judge`, `file`, `rehearsal`, `pool_sha256`, `pool_scope` [`full` or `sample`], `origin_source` [`pool_hash` or `key_provenance`], `exported_at`, `pairs_judged_count`, `items_judged_count`).
- `pool_diagnostics`: `items_count`, `pairs_count`, `corpus_lt_10_count`, `empty_descriptions_total_records`, `boundary_groups_sampled_by_method`, `items_with_any_boundary_sampling`, `answer_counts_primary`, and `control_labelled_primary`.
- `decisive`: primary full-pool P@10 by record position (C17 expected value; `nao_sei` counts as `nao`; `corpus_size < 10` still divides by 10), `mean_p_at_10`, `diff_mean` (`finalist - bm25`), `ci_95` and `ci_90` (bootstrap over items), `permutation_p_value`, `acceptance` (C11 `outcome`: `accepted` / `tie` / `inconclusive`, plus `direction`: `positive` when 95% CI lower > 0, `negative` when 95% CI upper < 0, else `indeterminate`), and `per_item` (`item_code`, `report_id`, `corpus_size`, `finalist`, `bm25`, `diff`).
- `sensitivity`:
  - `nao_sei_removed`: "decided only" sensitivity defined as a ratio of expectations per item (`E[sim] / E[decided]` across the boundary group), not the expectation of a ratio (`E[sim / decided]`); empty-description positions (`desc_index == -1`) count as decided and not relevant (`evaluated_items_by_method`, `paired_items_count`, `excluded_all_nao_sei_items`, `indecision_position_fraction`, `mean_p_at_10`, `diff_mean`, CIs, p-value, C11 `acceptance`).
  - `distinct_description`: precision over distinct judged candidate descriptions per item and method (`nao_sei_as_nao`, `nao_sei_removed`, and audit-style `audit_pooled` aggregates).
  - `by_report`: per quotation report `items_count`, `corpus_lt_10_count`, `mean_p_at_10`, `diff_mean`, plus macro summary across reports.
- `per_full_judge`: decisive contrast summary per complete full-pool judge.
- `sample_by_judge`: P@10 per method on `key["sample"]` under every judge, omitting per judge any sample item with a blank pair (`sample_items_count`, `sample_pairs_count`, `judges` with `items_count` and `omitted_items_count`).
- `constants`: includes `allow_incomplete_sample` and `exclude_agreement_pairs` flag states alongside `cutoff`, `n_bootstrap_resamples`, `n_permutation_resamples`, `seed`, and C11 bounds.
- `agreement`: pairwise inter-judge agreement on shared answered pairs minus `excluded_pairs` (`shared_pairs_count`, sorted `excluded_pairs`, per-sample-judge sorted `missing_sample_pairs`) for `three_category` (`sim`, `nao`, `nao_sei`) and `binary_sim_vs_rest` (`sim` vs rest), each with `confusion_matrix`, `raw_agreement`, `cohens_kappa`, and item-resampled 95% bootstrap CIs (`raw_agreement_ci_95`, `cohens_kappa_ci_95`), plus `overlap_p_at_10_by_judge`.

### 9. Keyword Search Effort Comparison (`measure_keyword_search_effort`)

Run the descriptive comparison between simulated exact word-substring search (`name` from `short_description` and `full` from `compose_query_text`) and full-list rankings for BM25 plus the dense embedding models over each eval item's `C(q)` (calendar year prior to `survey_date` via `survey_date_window`, mapping Feb 29 to Feb 28; no acceptance test; nothing in R1 changes):

- Refuses execution without `--allow-real-data`, verifies the split hash guard, and requires `--reference-output` when running on real data.
- BM25 parameters come from `resolve_bm25_params`: `--split tuning` requires `--bm25-grid-output`, and `--split measurement` derives parameters from `--tuning-output` (defaulting to `<eval_dir>/national_benchmark_tuning_results.json`). `--split measurement` requires no `--thresholds-note` and no `--finalist` (descriptive only; the judgment key is already open).
- Reusing an existing `queries.jsonl.gz` deterministically regenerates the queries file in a temporary directory and aborts without overwriting if the SHA-256 differs.
- Never prints descriptions or item IDs to stdout or error messages (only aggregate counts or item indices).
- `--reference-output` validates matching `split` and non-empty `split_hash`, enforces completeness across `bm25` and every requested model, verifies per-item full-list invariants (`sum(g) == |C(q)|`, `sum(rel) == relevant_in_cq`), and checks that full-list groups truncated at 10 via `compute_expected_recall_at_k_from_groups(..., R, k=10)` reproduce `per_item.<item_id>.recall_at_10.<method>` within `1e-12` before writing `--output`.
- `aggregates.*.positions_among_hits` reports both `mean` and `median` for `expected`, `best`, and `worst` on `first` and `last` relevant positions.

```bash
BATTERY="$HOME/.local/share/preparatory-phase-support/battery"
EVAL_DIR="/path/to/main-checkout/dados-dominio/avaliacao"

uv run --env-file .env python manage.py measure_keyword_search_effort \
  --split measurement \
  --eval-dir "$EVAL_DIR" \
  --pattern "*Cotacao*.json" \
  --tuning-output "$EVAL_DIR/national_benchmark_tuning_results.json" \
  --model-dir "e5=$BATTERY/vectors/e5" \
  --model-dir "arctic=$BATTERY/vectors/arctic" \
  --model-dir "gemma=$BATTERY/vectors/gemma" \
  --model-dir "serafim=$BATTERY/vectors/serafim" \
  --query-dir "e5=$BATTERY/queries/e5" \
  --query-dir "arctic=$BATTERY/queries/arctic" \
  --query-dir "gemma=$BATTERY/queries/gemma" \
  --query-dir "serafim=$BATTERY/queries/serafim" \
  --empty-dir "e5=$BATTERY/empty/e5" \
  --empty-dir "arctic=$BATTERY/empty/arctic" \
  --empty-dir "gemma=$BATTERY/empty/gemma" \
  --empty-dir "serafim=$BATTERY/empty/serafim" \
  --reference-output "$EVAL_DIR/national_benchmark_measurement_results.json" \
  --allow-real-data \
  --output "$EVAL_DIR/keyword_search_effort_measurement_results.json"
```

#### Matching approach and expected cost

- **Exact keyword matching:** streams `descriptions.jsonl.gz` once in blocks of `250,000` distinct descriptions. Each non-empty description is normalized once (`NFKD` -> strip combining marks -> `casefold()`, ASCII fast path), joined as `b"\x00"`-separated UTF-8 bytes with a cumulative byte-offset array `ends`, and scanned once per unique query token using `re.finditer` + `np.searchsorted(ends, positions, side="right")` to cache per-block boolean token masks (~250 KB per token per block). Queries intersect their token masks strictly without reading ground truth, then aggregate per-date `C(q)` item/distinct-description counts (`N`, `N_distinct_descriptions`, `r`, `r_distinct_descriptions`). On 9.93M distinct descriptions, synthetic benchmarks scale to ~5–15 min depending on token density with ~200 MB peak matching buffer.
- **Full-list BM25 and dense scoring:** BM25 runs first via `SparseBM25Corpus` over active `C(q)` counts (positive, zero-score complement block, and negative tie groups) and is freed before dense scoring. Each `ExactVectorScorer` scores queries in `<= 1 GiB` float32 score-buffer batches (including `empty_vector` on chunk 0 when `empty_count > 0`), sorts descending, groups equal float32 scores with `np.add.reduceat`, and compresses zero-relevance spans before computing `expected_rank_bounds` and `recall_at_equal_effort`. Expected runtime for one split on M4 (16 GiB) is ~25–45 min (well within the 2 h budget), with peak RSS ~2.5–3.5 GiB (well below 10 GB).

### 10. R3 Timing Session (`build_timing_session_page` and `analyze_timing_session`)

Generate the seeded plan JSON (`plano.json` or `plano-ensaio.json` under `--rehearsal`) and single-file offline HTML page (`sessao.html` or `sessao-ensaio.html`) from an unversioned JSON array of `{"procurement": str, "item": str, "description": str}` (non-empty strings, unique `(procurement, item)`, at least 2 items per procurement; `input_sha256` and `plan_sha256` are permutation-invariant across input item/procurement order; refuses `--output` and `--plan-output` paths inside a git repository outside `dados-dominio/`):

```bash
uv run --env-file .env python manage.py build_timing_session_page \
  --input "/path/to/timing_items.json" \
  --seed 42
```

`--pair-order {per-pair,per-session}` chooses how the condition order inside each pair is drawn. `per-pair` (default) flips one coin per pair, as described below. `per-session` flips one coin for the whole session, so every pair starts with the same condition. When every block has a pair (as with 23 and 17 items), no more than 3 items of one condition follow each other; with an unpaired block, a run can exceed 3. The option is recorded as `pair_order` in the plan, and the analysis does not read it.

Pass `--rehearsal` to stamp `rehearsal: true` inside the plan body (giving rehearsal and live sessions distinct `plan_sha256` hashes and `localStorage` keys), render the `ENSAIO` banner, and stamp `rehearsal: true` in exports (`--plan-output` and `--output` override the default paths). The planner assigns half of each procurement's items to `system` and half to `current_tool` (seeded coin on odd count), splits each `procurement × condition` into balanced blocks of at most 3 items (`MAX_BLOCK_ITEMS = 3`), pairs blocks within each procurement (leaving any extra block unpartnered) with a coin flip for condition order inside each pair, shuffles all pairs across procurements, and schedules breaks after every 2 pairs when another pair follows (at most every 12 items). The HTML page hides each item's description until `Iniciar` is clicked, records `Date.now()` and `performance.now()` on every event, writes a `last_alive_epoch_ms` heartbeat to `localStorage` every 5 s (plus `pagehide` and `visibilitychange`), supports `Candidato +1` / `Candidato −1`, `Pausar` / `Retomar`, `Pronto` (two-step confirmation with an initially empty integer field `prices_chosen >= 0`), `Sem preço` (two-step confirmation), and `Desfazer último evento` for the current item, converts reopening gaps > 60 s since `last_alive_epoch_ms` into a `closed_gap` pause event and same-boot wall-vs-monotonic clock divergence (`Δepoch − Δperf > 60 s`, avoiding false pauses on throttled background tabs) into a `suspended_gap` pause event of duration `Δepoch − Δperf` with a visible notice, locks stale tabs on concurrent `localStorage` version/storage changes (disabling export), refuses import while an item is in progress, warns before splitting an active pair, reminds to export at breaks/end, and exports timestamped JSON (`sessao-tempo-r3-YYYYMMDD-HHMM.json` or `sessao-tempo-ensaio-...`) without any network fetches. The timer assumes that `performance.now()` does not advance while the machine sleeps; if a browser advances `performance.now()` across sleep, that sleep interval counts as active time, which is why the session guide instructs the operator to pause before closing the lid and keep the machine awake.

Analyze one or more non-rehearsal exports against the recorded plan (`--exports` or positional arguments). Exports are cumulative, so passing the latest export alone suffices; when multiple exports are passed, identical duplicate items are deduplicated while conflicting records for the same `(procurement, item)` are refused. Refuses mismatched `plan_sha256`, tampered plans, `rehearsal: true`, mismatched item `condition`, items outside the plan, and `--output` paths inside the git repository outside `dados-dominio/`, and reports missing plan items (`complete: false`, `outcome: null`, stdout `incompleto: N itens faltam`, diagnostic `partial_*` fields), `long_items` (`active_seconds > 1800`), and `gap_items` (`closed_gap` / `suspended_gap`) by count/plan index only without printing descriptions or observations:

```bash
uv run --env-file .env python manage.py analyze_timing_session \
  --plan "/path/to/plano.json" \
  --exports "/path/to/sessao-tempo-r3-YYYYMMDD-HHMM.json" \
  --output "/path/to/timing_session_analysis.json"
```

Writes JSON with:
- `complete`, `outcome` (`null` when incomplete), `plan_items_count`, `done_items_count`, `missing_items_count`, `long_items` (plan indices with `active_seconds > 1800`), and `gap_items` (plan indices with `closed_gap` or `suspended_gap`, both warned on stdout without altering any calculation).
- `decisive`: `interval_method` (`"t_on_log_time"`), geometric mean of `active_seconds` per condition (retaining `no_price` items), `ratio`, deterministic Student's *t* confidence intervals on log-transformed active times within `(procurement, condition)` cells (`ci_95`, `ci_90`, `degrees_of_freedom`, `log_residual_variance`, `strata_sizes`; `df = n - non_empty_cells`, single-item cells contribute 0 sum of squares and 0 df, and `ci_95`, `ci_90`, `log_residual_variance`, and `outcome` are `null` when `df < 1`), R3 `outcome` (`accepted`, `refuted_tie`, `refuted_loss`, `inconclusive`, comparing rounded to 12 decimals), and `inconclusive_point_below_margin` (or `partial_geom_mean_seconds`, `partial_ratio`, `partial_ci_95`, `partial_ci_90`, and `outcome: null` when `complete` is `false`).
- `sensitivity`: `no_price_proportion` per condition and `without_no_price` (same log-time Student's *t* estimator and CIs computed over `outcome == "done"` items only, using `partial_*` and `outcome: null` when incomplete).
- `descriptives`: `examined_candidates` (count, zeros count, mean, median, `q1`, `q3`, min, max — never deciding and never geometric mean), `prices_chosen` (count, mean, median, total, `reached_three_count`, `reached_three_proportion`), and `per_item_points` (`procurement`, `item`, `condition`, `t`, `candidates`, `outcome`, `prices_chosen`, `reached_three`, `block`, `pair`).

### 11. R3 Price Guess Draw (`draw_price_guess_items`)

Draw the 20 stratified items for the post-session R3 price guess step (`palpites/` inside unversioned `dados-dominio/avaliacao/`):

```bash
uv run --env-file .env python manage.py draw_price_guess_items \
  --eval-dir "/path/to/main-checkout/dados-dominio/avaliacao"
```

Rules and invariants implemented in `evaluation/battery/price_guess_draw.py`:
- **Universe & exclusions:** union of `tuning_items` and `measurement_items` in `dataset_split.json` (verified against `sha256_hash`), excluding the exact 7 distinct source items from `julgamento/pares-amostra.json` matched 1-to-1 by `compose_query_text` (refuses any count other than `--expected-exclusions`, default `7`, or ambiguous matches).
- **Strata & Hamilton apportionment:** each item's stratum is its origin quotation report (`report_id`) parsed from `ground_truth_resolved.json` (`<report_id>_it<item_number>_p<idx>`). Eligible counts are apportioned to `--sample-size` (default `20`) using Hamilton's largest-remainder method; equal remainders are broken deterministically by **ascending `report_id`** (`ascending_report_id`).
- **Deterministic draw:** uses `numpy.random.default_rng(seed)` (default `263795206`) over `item_id`-sorted eligible pools within each `report_id`-sorted stratum, then permutes the drawn items with the same RNG so sheet order is independent of input file ordering and does not group items by report.
- **Outputs (refused inside git repo outside `dados-dominio/`):** `folha-sessao.json` (`order`, `description`, `unit`, `quantity`; no prices or IDs), `ancora-pontuacao.json` (`order`, `item_id`, `report_id`, `geometric_mean_anchor` via shared `compute_geometric_mean_anchor`), and `manifesto.json` (seed, `numpy_version`, `rng_bit_generator`, `rng_calls`, per-stratum counts, exclusions, input/output SHA-256 digests, and git `code_version`).

### 12. R3 Timing Session Item Draw and Registration (`draw_timing_session_items` and `register_timing_session_items`)

Draw the 40 stratified items for the R3 timing session (`sessao-tempo/` inside unversioned `dados-dominio/avaliacao/`) and register them atomically in Django:

```bash
uv run --env-file .env python manage.py draw_timing_session_items \
  --eval-dir "/path/to/main-checkout/dados-dominio/avaliacao"

uv run --env-file .env python manage.py register_timing_session_items --dry-run
uv run --env-file .env python manage.py register_timing_session_items
```

Run the `--dry-run` right after the draw: it validates the 40 items and writes nothing. Read its counts, then run the registration without the flag. The registration is a single transaction, and it refuses if a procurement title already exists.

Rules and invariants implemented in `evaluation/battery/timing_session_draw.py` (sharing split verification, report loading, sample exclusion matching, Hamilton apportionment, and manifest assembly in `evaluation/battery/draw_common.py`) and `procurement/management/commands/register_timing_session_items.py`:
- **Universe & exclusions (`draw_timing_session_items`):** reads only `measurement_items` from `dataset_split.json` (verified against `sha256_hash`), excluding the judged items matched from `julgamento/pares-amostra.json` (default `--expected-judged-exclusions 7`) and the price-guess items listed in `palpites/ancora-pontuacao.json` (default `--expected-price-guess-exclusions 11`), leaving `121` eligible items (`--expected-eligible 121`). Refuses execution if any exclusion or eligible count differs.
- **Strata & Hamilton apportionment:** groups eligible items by quotation report (`report_id`) and apportions to `--sample-size` (default `40`) using `apportion_hamilton` (equal remainders broken by ascending `report_id`), refusing any allocation equal to `1` because `build_timing_session_page` requires at least 2 items per procurement.
- **Deterministic draw:** draws without replacement using `numpy.random.default_rng(seed)` (default `TIMING_SESSION_DRAW_SEED = 999521271`) over `item_id`-sorted eligible pools in `report_id` order.
- **Outputs (refused inside git repo outside `dados-dominio/`, refuses overwrite unless `--force`):**
  - `itens.json`: input for `build_timing_session_page` using neutral procurement labels (`Processo 1`, `Processo 2`, ... in `report_id` order), string `item` values that are the position of the item within its procurement (`1`, `2`, ...; the report item number is not written here: it is in `cadastro.json` as `item` and, inside `drawn_item_ids`, in `manifesto.json`), `description` composed via `compose_query_text`, and the report's `unit` and `quantity` as they appear in the report (never leaking report names or IDs).
  - `cadastro.json`: verbatim `procurement` label, integer `item`, `short_description`, `description`, `quantity`, and `unit` from the quotation reports.
  - `manifesto.json`: seed, RNG metadata and calls, universe/exclusion/eligible counts, allocations, `label_to_report_id`, drawn `item_id`s, input/output SHA-256 digests, and git `code_version`.
- **System registration (`register_timing_session_items`):** reads `cadastro.json` (`--input` or positional path, defaulting to `<eval-dir>/sessao-tempo/cadastro.json`) parsing JSON floats as `Decimal`, resolves free-text report units strictly through `canonicalize_unit` (`ingestion/units.py`) checked against `UNIT_MANIFEST` (refusing unrecognized units with item number and spelling), converts numeric/dot-decimal quantities to Brazilian format without imprecise floats, validates every procurement (`ProcurementForm`) and all `40` items (`RequestedItemForm`), creates `"Sessão de tempo — Processo N"` (`is_demo=False`) rows and items ordered by report `item` number inside a single atomic transaction (refusing if any target title already exists), supports `--dry-run`, and prints only counts and item numbers (never descriptions).
